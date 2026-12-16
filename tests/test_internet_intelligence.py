import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from core.internet_intelligence import NovaRadar


class FakeProvider:
    def __init__(self):
        self.results = {
            "_web_search_sources": [],
            "_github_sources": [],
            "_arxiv_sources": [],
        }

    def _web_search_sources(self, topic, limit=3):
        return self.results["_web_search_sources"]

    def _github_sources(self, topic, limit=3):
        return self.results["_github_sources"]

    def _arxiv_sources(self, topic, limit=3):
        return self.results["_arxiv_sources"]


class NovaRadarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "nova_radar.json"
        self.provider = FakeProvider()
        self.event_patcher = patch("core.internet_intelligence.append_collaboration_event")
        self.mock_event_writer = self.event_patcher.start()
        self.addCleanup(self.event_patcher.stop)
        self.radar = NovaRadar(self.root, self.provider, self.config)

    def test_load_watchlists_ignores_disabled_entries(self):
        self.config.write_text(json.dumps({"watchlists": [
            {"category": "AI", "topic": "AI agents", "enabled": True},
            {"category": "Finance", "topic": "markets", "enabled": False},
        ]}), encoding="utf-8")
        self.assertEqual([x["topic"] for x in self.radar.load_watchlists()], ["AI agents"])

    def test_scan_saves_new_https_item(self):
        self.provider.results["_web_search_sources"] = [{
            "title": "AI agent release", "url": "https://example.org/release#top",
            "type": "general_web", "text": "A sufficiently long summary about a new AI agent release and its features."
        }]
        result = self.radar.scan(["AI agents"])
        self.assertEqual(len(result["new_items"]), 1)
        self.assertEqual(result["new_items"][0]["url"], "https://example.org/release")
        self.assertEqual(len(self.radar.get_recent_items()), 1)

    def test_scan_publishes_lifecycle_and_discovery_events_without_source_content(self):
        self.provider.results["_web_search_sources"] = [{
            "title": "AI agent release", "url": "https://example.org/release",
            "type": "general_web",
            "text": "A sufficiently long summary about a new AI agent release and its features."
        }]
        report = self.radar.scan(["AI agents"])
        events = [call.args[0] for call in self.mock_event_writer.call_args_list]
        names = [event["event"] for event in events]
        self.assertEqual(names, [
            "radar.scan.started",
            "radar.item.discovered",
            "radar.scan.completed",
        ])
        self.assertEqual(len({event["task_id"] for event in events}), 1)
        self.assertEqual(events[-1]["new_items"], len(report["new_items"]))
        self.assertNotIn("url", events[1])
        self.assertNotIn("summary", events[1])
        self.assertNotIn("text", events[1])

    def test_scan_deduplicates_unchanged_items(self):
        item = {"title": "AI agent release", "url": "https://example.org/release",
                "type": "general_web", "text": "A sufficiently long summary about a new AI agent release and its features."}
        self.provider.results["_web_search_sources"] = [item]
        self.assertEqual(len(self.radar.scan(["AI agents"])["new_items"]), 1)
        self.assertEqual(len(self.radar.scan(["AI agents"])["new_items"]), 0)
        self.assertEqual(len(self.radar.get_recent_items()), 1)

    def test_scan_tracks_changed_content(self):
        self.provider.results["_web_search_sources"] = [{
            "title": "AI agent release", "url": "https://example.org/release",
            "type": "general_web", "text": "A sufficiently long summary about a new AI agent release and its features."
        }]
        self.radar.scan(["AI agents"])
        self.provider.results["_web_search_sources"][0]["text"] += " New benchmark results are now available."
        result = self.radar.scan(["AI agents"])
        self.assertEqual(len(result["updated_items"]), 1)
        self.assertEqual(result["updated_items"][0]["change_count"], 1)

    def test_rejects_non_https_and_local_urls(self):
        self.assertEqual(self.radar._canonical_url("http://example.org"), "")
        self.assertEqual(self.radar._canonical_url("https://localhost/private"), "")
        self.assertEqual(self.radar._canonical_url("https://example.org/path#fragment"), "https://example.org/path")

    def test_rejects_invalid_max_results(self):
        with self.assertRaises(ValueError):
            self.radar.scan(["AI"], max_results=0)

    def test_mark_read(self):
        self.provider.results["_web_search_sources"] = [{
            "title": "AI agent release", "url": "https://example.org/release",
            "type": "general_web", "text": "A sufficiently long summary about a new AI agent release and its features."
        }]
        item_id = self.radar.scan(["AI"])["new_items"][0]["id"]
        self.assertTrue(self.radar.mark_read(item_id))
        self.assertEqual(self.radar.get_recent_items(unread_only=True), [])

    def test_ai_agent_watchlist_rejects_unrelated_results(self):
        item = {
            "title": "Public APIs list",
            "text": "A directory of public APIs for many different software categories.",
            "type": "github",
        }
        self.assertFalse(self.radar._is_relevant_result(
            "AI agents agentic AI frameworks orchestration tools memory", item
        ))

    def test_ai_agent_watchlist_accepts_multi_agent_research(self):
        item = {
            "title": "Multi-agent AI systems",
            "text": "Research about agent collaboration, LLM agents and orchestration.",
            "type": "research_paper",
        }
        self.assertTrue(self.radar._is_relevant_result(
            "AI agents agentic AI frameworks orchestration tools memory", item
        ))

    def test_rss_parser_extracts_atom_title_link_summary_and_date(self):
        xml = b"""<feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>New AI agent framework</title>
            <link href="https://example.org/agent-release" />
            <updated>2026-12-02T10:00:00Z</updated>
            <summary>A sufficiently long summary describing a new AI agent framework and its capabilities.</summary>
          </entry>
        </feed>"""
        response = Mock()
        response.content = xml
        response.raise_for_status.return_value = None
        with patch("core.internet_intelligence.requests.get", return_value=response):
            items = self.radar._rss_sources(
                {"url": "https://example.org/feed", "type": "official_rss"}, limit=2
            )
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "New AI agent framework")
        self.assertEqual(items[0]["published_at"], "2026-12-02T10:00:00Z")
        self.assertEqual(items[0]["type"], "official_rss")

    def test_rss_parser_rejects_non_https_feed(self):
        with self.assertRaises(ValueError):
            self.radar._rss_sources({"url": "http://example.org/feed"})

    def test_freshness_filter_rejects_old_items(self):
        self.assertFalse(self.radar._is_fresh(
            {"published_at": "2020-01-01T00:00:00Z"}, max_age_days=30
        ))

    def test_freshness_filter_keeps_items_without_a_date_as_unknown(self):
        self.assertTrue(self.radar._is_fresh({}, max_age_days=30))


if __name__ == "__main__":
    unittest.main()

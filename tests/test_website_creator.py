import json
import tempfile
import unittest
from pathlib import Path

from core.website_creator import (
    WebsiteCreationError,
    _extract_json_object,
    _built_in_starter_files,
    _validate_artifacts,
    is_website_creation_request,
    create_website_artifact,
)


GOOD_HTML = """<!doctype html><html><head><title>NOVA</title><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="style.css"></head><body><main><h1>NOVA</h1></main></body></html>"""
GOOD_CSS = "body { margin: 0; background: #10152b; }"


class FakeEngine:
    def __init__(self):
        self.calls = 0

    def chat(self, **kwargs):
        self.calls += 1
        return json.dumps({"index.html": GOOD_HTML, "style.css": GOOD_CSS})


class WebsiteCreatorTests(unittest.TestCase):
    def test_detects_explicit_lithuanian_website_creation_request(self):
        self.assertTrue(is_website_creation_request(
            'Sukurk darbalaukyje testas_01 aplanke HTML tinklapio UI/UX dizainą.'
        ))

    def test_does_not_trigger_without_explicit_target_or_creation(self):
        self.assertFalse(is_website_creation_request('Sukurk HTML tinklapį darbalaukyje.'))
        self.assertFalse(is_website_creation_request('Atidaryk testas_01 aplanką.'))

    def test_extracts_exact_two_files_from_json(self):
        data = _extract_json_object(json.dumps({"index.html": GOOD_HTML, "style.css": GOOD_CSS}))
        self.assertEqual(set(data), {"index.html", "style.css"})

    def test_rejects_extra_files(self):
        with self.assertRaises(WebsiteCreationError):
            _extract_json_object(json.dumps({"index.html": GOOD_HTML, "style.css": GOOD_CSS, "run.py": "x"}))

    def test_rejects_script_or_inline_handlers(self):
        for html in (
            GOOD_HTML.replace("</body>", "<script>alert(1)</script></body>"),
            GOOD_HTML.replace("<main>", '<main onclick="x()">'),
        ):
            with self.subTest(html=html), self.assertRaises(WebsiteCreationError):
                _validate_artifacts({"index.html": html, "style.css": GOOD_CSS})

    def test_rejects_external_html_resources(self):
        html = GOOD_HTML.replace("</head>", '<script src="https://example.com/a.js"></script></head>')
        with self.assertRaises(WebsiteCreationError):
            _validate_artifacts({"index.html": html, "style.css": GOOD_CSS})

    def test_rejects_external_css_resources(self):
        with self.assertRaises(WebsiteCreationError):
            _validate_artifacts({"index.html": GOOD_HTML, "style.css": '@import url("https://example.com/x.css");'})

    def test_requires_viewport_and_local_stylesheet(self):
        invalid = GOOD_HTML.replace('name="viewport"', 'name="description"')
        with self.assertRaises(WebsiteCreationError):
            _validate_artifacts({"index.html": invalid, "style.css": GOOD_CSS})

    def test_accepts_valid_static_website(self):
        html, css = _validate_artifacts({"index.html": GOOD_HTML, "style.css": GOOD_CSS})
        self.assertIn("NOVA", html)
        self.assertIn("background", css)

    def test_default_creation_uses_local_template_without_slow_model_call(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = FakeEngine()
            result = create_website_artifact(engine, "test", desktop_path=Path(temp))
            self.assertEqual(result["generation_mode"], "built_in_template")
            self.assertEqual(engine.calls, 0)

    def test_creates_only_two_verified_files_in_scoped_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            engine = FakeEngine()
            result = create_website_artifact(engine, "test", desktop_path=Path(temp), use_model_generation=True)
            target = Path(temp) / "testas_01"
            self.assertTrue(result["success"])
            self.assertEqual(set(result["files"]), {"index.html", "style.css"})
            self.assertEqual({p.name for p in target.iterdir()}, {"index.html", "style.css"})
            self.assertEqual(engine.calls, 1)

    def test_built_in_fallback_is_valid_and_local_only(self):
        files = _built_in_starter_files()
        html, css = _validate_artifacts(files)
        self.assertIn("NOVA", html)
        self.assertNotIn("@import", css)

    def test_invalid_model_output_uses_safe_fallback_and_writes_files(self):
        class InvalidEngine:
            def chat(self, **kwargs):
                return "not valid code or JSON"

        with tempfile.TemporaryDirectory() as temp:
            result = create_website_artifact(InvalidEngine(), "test", desktop_path=Path(temp), use_model_generation=True)
            self.assertEqual(result["generation_mode"], "built_in_fallback")
            self.assertTrue((Path(temp) / "testas_01" / "index.html").is_file())
            self.assertTrue((Path(temp) / "testas_01" / "style.css").is_file())

    def test_existing_files_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "testas_01"
            target.mkdir()
            existing = target / "index.html"
            existing.write_text("KEEP", encoding="utf-8")
            engine = FakeEngine()
            with self.assertRaises(WebsiteCreationError):
                create_website_artifact(engine, "test", desktop_path=Path(temp))
            self.assertEqual(existing.read_text(encoding="utf-8"), "KEEP")
            self.assertEqual(engine.calls, 0)


if __name__ == "__main__":
    unittest.main()

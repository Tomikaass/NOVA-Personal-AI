import unittest

from core.worker_manager import WORKER_CATALOG, WorkerRuntime, get_worker, list_workers


class WorkerManagerCatalogueTests(unittest.TestCase):
    def test_initial_catalogue_has_fourteen_named_specialists(self):
        workers = list_workers()
        self.assertEqual(len(workers), 14)
        self.assertEqual(len({item["id"] for item in workers}), 14)

    def test_integration_workers_are_registered(self):
        ids = {worker["id"] for worker in list_workers()}
        self.assertTrue({"voice_synthesis", "3d_modeler", "game_developer", "character_studio"}.issubset(ids))

    def test_each_worker_has_clear_responsibilities(self):
        for worker in list_workers():
            self.assertTrue(worker["name"])
            self.assertTrue(worker["description"])
            self.assertGreaterEqual(len(worker["responsibilities"]), 2)

    def test_catalogue_distinguishes_deterministic_and_llm_workers(self):
        self.assertTrue(any(worker.model_required for worker in WORKER_CATALOG))
        self.assertTrue(any(not worker.model_required for worker in WORKER_CATALOG))

    def test_get_worker_returns_none_for_unknown_id(self):
        self.assertIsNone(get_worker("not-a-worker"))
        self.assertEqual(get_worker("github_reader")["team"], "research")


    def test_runtime_emits_started_and_completed_events_and_returns_result(self):
        events = []
        runtime = WorkerRuntime(event_callback=events.append)
        result = runtime.run("source_quality", lambda value: value + 1, 4, task_id="task-1")
        self.assertEqual(result, 5)
        self.assertEqual([event["event"] for event in events], ["worker.started", "worker.completed"])
        self.assertTrue(all(event["worker_id"] == "source_quality" for event in events))
        self.assertTrue(all(event["task_id"] == "task-1" for event in events))

    def test_runtime_emits_failure_and_reraises(self):
        events = []
        runtime = WorkerRuntime(event_callback=events.append)
        def fail():
            raise RuntimeError("expected failure")
        with self.assertRaisesRegex(RuntimeError, "expected failure"):
            runtime.run("evidence_matcher", fail)
        self.assertEqual([event["event"] for event in events], ["worker.started", "worker.failed"])
        self.assertEqual(events[-1]["error_type"], "RuntimeError")

    def test_runtime_rejects_unknown_worker_and_non_callable(self):
        runtime = WorkerRuntime()
        with self.assertRaises(ValueError):
            runtime.run("unknown", lambda: None)
        with self.assertRaises(TypeError):
            runtime.run("source_quality", "not callable")


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController


class FinalVerificationStageGateTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.controller = ExecutionController(
            db_path=Path(self.temp_dir.name) / "tasks.sqlite3"
        )
        self.task = self.controller.create_task("sample-skill")
        with self.controller._lock:
            task = self.controller._get_task(self.task["task_id"])
            task["state"] = "verifying"
            task["execution_authorized"] = True
            task["stage_progress"] = [{
                "stage_id": "stage_001",
                "status": "queued",
                "result": None,
                "verification": None,
            }]
            self.controller._persist_task(task)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _report(self):
        return {"checks": [{"id": "output_exists", "passed": True}]}

    def test_final_verification_rejects_a_queued_stage(self):
        with self.assertRaises(PermissionError):
            self.controller.record_verification_result(
                self.task["task_id"], self._report()
            )

        task = self.controller.get_task(self.task["task_id"])
        self.assertNotIn("verification_result", task)

    def test_final_verification_rejects_a_failed_stage_verification(self):
        with self.controller._lock:
            task = self.controller._get_task(self.task["task_id"])
            task["stage_progress"][0].update({
                "status": "verification_failed",
                "result": {"ok": True},
                "verification": {"passed": False},
            })
            self.controller._persist_task(task)

        with self.assertRaises(PermissionError):
            self.controller.record_verification_result(
                self.task["task_id"], self._report()
            )

    def test_final_verification_accepts_all_stages_with_evidence(self):
        with self.controller._lock:
            task = self.controller._get_task(self.task["task_id"])
            task["stage_progress"][0].update({
                "status": "verified",
                "result": {"ok": True},
                "verification": {"passed": True},
            })
            self.controller._persist_task(task)

        result = self.controller.record_verification_result(
            self.task["task_id"], self._report()
        )
        self.assertTrue(result["verification_result"]["ok"])


if __name__ == "__main__":
    unittest.main()

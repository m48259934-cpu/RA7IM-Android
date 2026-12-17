import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime.execution_controller import ExecutionController
from tool.task_filesystem import read_task_file, revise_task_file


class TaskFileRevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        (self.root / "work").mkdir(parents=True)
        (self.root / "outputs").mkdir()
        self.db = Path(self.temp.name) / "tasks.sqlite3"
        self.controller = ExecutionController(self.db)
        self.task_id = self.controller.create_task("revision-skill")["task_id"]
        self.artifact = self.root / "outputs" / "draft.md"
        self.artifact.write_text("Draft version one.", encoding="utf-8")
        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task.update({
                "state": "running",
                "execution_authorized": True,
                "plan": {
                    "execution_preparation": {
                        "execution_manifest": [{
                            "order": 1, "stage_id": "stage-2",
                            "command": "python render.py",
                        }],
                    },
                    "stage_dependency_mapping": {
                        "cycles": [],
                        "stages": [
                            {"stage_id": "stage-1", "depends_on": []},
                            {"stage_id": "stage-2", "depends_on": ["stage-1"]},
                            {"stage_id": "stage-3", "depends_on": []},
                        ],
                    },
                },
                "stage_progress": [
                    {
                        "stage_id": "stage-1", "status": "verified",
                        "result": {"ok": True, "artifacts": ["outputs/draft.md"]},
                        "verification": {"passed": True},
                    },
                    {
                        "stage_id": "stage-2", "status": "verified",
                        "result": {"ok": True, "artifacts": ["outputs/rendered.mp4"]},
                        "verification": {"passed": True},
                    },
                    {
                        "stage_id": "stage-3", "status": "verified",
                        "result": {"ok": True, "artifacts": ["outputs/independent.txt"]},
                        "verification": {"passed": True},
                    },
                ],
                "execution_progress": [
                    {"order": 1, "stage_id": "stage-2", "status": "completed", "ok": True},
                ],
                "execution_result": None,
                "verification_result": None,
            })
            self.controller._persist_task(task)

    def tearDown(self):
        self.temp.cleanup()

    def _read(self):
        with patch("tool.task_filesystem.get_workspace", return_value=self.root):
            return read_task_file(self.task_id, "outputs/draft.md")

    def _revise(self, digest, content="Corrected draft version two."):
        with patch("tool.task_filesystem.get_workspace", return_value=self.root):
            return revise_task_file(
                self.task_id, "stage-1", "outputs/draft.md",
                digest, content, self.controller,
            )

    def test_revision_uses_sha_and_reopens_stage_and_dependents(self):
        read = self._read()
        self.assertEqual(read["content"], "Draft version one.")
        self.assertEqual(read["sha256"], hashlib.sha256(b"Draft version one.").hexdigest())

        result = self._revise(read["sha256"])
        self.assertTrue(result["ok"])
        self.assertEqual(result["invalidated_stages"], ["stage-1", "stage-2"])
        self.assertEqual(self.artifact.read_text(encoding="utf-8"), "Corrected draft version two.")

        task = self.controller.get_task(self.task_id)
        statuses = {item["stage_id"]: item["status"] for item in task["stage_progress"]}
        self.assertEqual(statuses, {
            "stage-1": "queued", "stage-2": "queued", "stage-3": "verified",
        })
        self.assertEqual(task["execution_progress"], [])


    def test_failed_agent_stage_verification_can_be_repaired_and_requeued(self):
        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["stage_progress"][0]["status"] = "verification_failed"
            task["stage_progress"][0]["verification"] = {
                "passed": False, "summary": "Workspace verification failed"
            }
            self.controller._persist_task(task)

        read = self._read()
        result = self._revise(read["sha256"], "Corrected after failed verification.")
        self.assertTrue(result["ok"])
        self.assertEqual(result["invalidated_stages"], ["stage-1", "stage-2"])
        self.assertEqual(
            self.artifact.read_text(encoding="utf-8"),
            "Corrected after failed verification.",
        )
        task = self.controller.get_task(self.task_id)
        self.assertEqual(
            [item["status"] for item in task["stage_progress"]],
            ["queued", "queued", "verified"],
        )
        self.assertIsNone(task["execution_result"])
        self.assertIsNone(task["verification_result"])

    def test_stale_hash_rejects_revision_without_changing_task_or_file(self):
        with self.assertRaisesRegex(PermissionError, "تغير الملف"):
            self._revise("0" * 64)
        self.assertEqual(self.artifact.read_text(encoding="utf-8"), "Draft version one.")
        task = self.controller.get_task(self.task_id)
        self.assertEqual(task["stage_progress"][0]["status"], "verified")


    def test_revision_blocks_finalization_until_affected_stages_are_reverified(self):
        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["plan"]["execution_preparation"]["execution_manifest"] = []
            task["execution_progress"] = []
            self.controller._persist_task(task)
        read = self._read()
        self._revise(read["sha256"])
        self.controller.transition(self.task_id, "verifying")
        with self.assertRaisesRegex(PermissionError, "every agent stage"):
            self.controller.record_execution_result(self.task_id, {
                "ok": True,
                "commands_total": 0,
                "commands_run": 0,
                "commands_executed": False,
                "results": [],
                "agent_stages_completed": 3,
            })
        task = self.controller.get_task(self.task_id)
        self.assertIsNone(task.get("execution_result"))
        self.assertEqual(
            [item["status"] for item in task["stage_progress"]],
            ["queued", "queued", "verified"],
        )

    def test_only_artifacts_recorded_by_the_stage_can_be_revised(self):
        digest = self._read()["sha256"]
        with patch("tool.task_filesystem.get_workspace", return_value=self.root):
            with self.assertRaisesRegex(PermissionError, "مخرجات لهذه المرحلة"):
                revise_task_file(
                    self.task_id, "stage-3", "outputs/draft.md",
                    digest, "Attempted unauthorized edit.", self.controller,
                )
        self.assertEqual(self.artifact.read_text(encoding="utf-8"), "Draft version one.")


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController


class AgentOnlyTaskCompletionTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.controller = ExecutionController(Path(self.temp_dir.name) / "tasks.sqlite3")
        self.task = self.controller.create_task("agent-only-skill")
        with self.controller._lock:
            task = self.controller._get_task(self.task["task_id"])
            task.update({
                "state": "verifying",
                "execution_authorized": True,
                "plan": {"execution_preparation": {"execution_manifest": []}},
                "stage_progress": [{
                    "stage_id": "stage_1",
                    "status": "verified",
                    "result": {"ok": True, "summary": "Created required document"},
                    "verification": {"passed": True, "summary": "Workspace verified"},
                }],
                "execution_progress": [],
            })
            self.controller._persist_task(task)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _result(self):
        return {
            "ok": True,
            "commands_total": 0,
            "commands_run": 0,
            "commands_executed": False,
            "agent_stages_completed": 1,
            "results": [],
        }

    def test_agent_only_task_records_completion_without_claiming_code_execution(self):
        task_id = self.task["task_id"]
        result = self.controller.record_execution_result(task_id, self._result())
        self.assertFalse(result["executed_skill_code"])
        self.controller.record_verification_result(task_id, {
            "checks": [{"id": "outputs_verified", "passed": True}],
        })
        completed = self.controller.transition(task_id, "completed")
        self.assertEqual(completed["state"], "completed")
        self.assertFalse(completed["execution_result"]["commands_executed"])

    def test_agent_only_task_rejects_unverified_stage(self):
        task_id = self.task["task_id"]
        with self.controller._lock:
            task = self.controller._get_task(task_id)
            task["stage_progress"][0]["status"] = "completed"
            task["stage_progress"][0]["verification"]["passed"] = False
            self.controller._persist_task(task)
        with self.assertRaises(PermissionError):
            self.controller.record_execution_result(task_id, self._result())

    def test_agent_only_task_rejects_fake_command_execution(self):
        task_id = self.task["task_id"]
        result = self._result()
        result["commands_executed"] = True
        with self.assertRaises(PermissionError):
            self.controller.record_execution_result(task_id, result)


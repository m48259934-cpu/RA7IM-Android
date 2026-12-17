import tempfile
import unittest
from pathlib import Path

from engine.runtime.stage_execution import complete_agent_stage


class FakeController:
    def __init__(self, stage_id="stage_001", commands=None, authorized=True, state="approved"):
        self.task = {
            "task_id": "a" * 32,
            "state": state,
            "execution_authorized": authorized,
            "stage_progress": [{"stage_id": stage_id, "status": "queued"}],
        }
        self.commands = commands or []

    def get_task(self, task_id):
        if task_id != self.task["task_id"]:
            raise KeyError(task_id)
        return self.task

    def transition(self, task_id, state):
        self.task["state"] = state

    def record_stage_started(self, task_id, stage_id):
        self.task["stage_progress"][0]["status"] = "running"

    def record_stage_result(self, task_id, stage_id, result):
        self.task["stage_progress"][0]["status"] = "completed"
        self.task["stage_progress"][0]["result"] = result

    def record_stage_verification(self, task_id, stage_id, report):
        self.task["stage_progress"][0]["status"] = (
            "verified" if report["passed"] else "verification_failed"
        )
        self.task["stage_progress"][0]["verification"] = report


class CompleteAgentStageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "work").mkdir()
        (self.root / "outputs").mkdir()
        self.plan = {
            "execution_preparation": {
                "stages": [{
                    "stage_id": "stage_001",
                    "source": "SKILL.md",
                }],
                "execution_manifest": [],
            }
        }

    def tearDown(self):
        self.temp.cleanup()

    def run_stage(self, controller, artifacts=None, summary="Collected requirements"):
        return complete_agent_stage(
            task_id="a" * 32,
            plan=self.plan,
            stage_id="stage_001",
            summary=summary,
            artifacts=artifacts,
            controller=controller,
            workspace=self.root,
            snapshotter=lambda _: {"ok": True, "files": []},
        )

    def test_approved_non_command_stage_is_recorded_and_verified(self):
        artifact = self.root / "work" / "script.txt"
        artifact.write_text("A valid script draft.", encoding="utf-8")
        controller = FakeController()

        result = self.run_stage(controller, ["work/script.txt"])

        self.assertTrue(result["ok"])
        self.assertFalse(result["commands_executed"])
        self.assertEqual(result["artifacts"], ["work/script.txt"])
        self.assertEqual(controller.task["state"], "running")
        self.assertEqual(controller.task["stage_progress"][0]["status"], "verified")

    def test_agent_stage_cannot_bypass_approved_commands(self):
        controller = FakeController(commands=[{
            "order": 1, "stage_id": "stage_001", "command": "python render.py"
        }])
        self.plan["execution_preparation"]["execution_manifest"] = controller.commands

        with self.assertRaisesRegex(PermissionError, "use execute_skill_stage"):
            self.run_stage(controller)

        self.assertEqual(controller.task["stage_progress"][0]["status"], "queued")

    def test_agent_stage_requires_explicit_user_approval(self):
        controller = FakeController(authorized=False)

        with self.assertRaisesRegex(PermissionError, "approval"):
            self.run_stage(controller)

        self.assertEqual(controller.task["state"], "approved")
        self.assertEqual(controller.task["stage_progress"][0]["status"], "queued")

    def test_agent_stage_rejects_missing_or_outside_artifacts(self):
        controller = FakeController()
        with self.assertRaisesRegex(ValueError, "does not exist"):
            self.run_stage(controller, ["work/missing.txt"])

        artifact = self.root / "work" / "draft.txt"
        artifact.write_text("draft", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "inside work"):
            self.run_stage(controller, ["../outside.txt"])

        self.assertEqual(controller.task["stage_progress"][0]["status"], "queued")


if __name__ == "__main__":
    unittest.main()

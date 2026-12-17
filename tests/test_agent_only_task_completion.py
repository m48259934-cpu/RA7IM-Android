import tempfile
import unittest
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController
from engine.runtime.execution_engine import prepare_execution
from engine.runtime.stage_execution import complete_agent_stage
from engine.runtime.verification_engine import (
    snapshot_workspace, verify_workspace, verify_declared_outputs,
)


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


    def test_full_agent_only_lifecycle_approves_executes_and_verifies_without_shell(self):
        task_id = self.controller.create_task("agent-only-full-lifecycle")["task_id"]
        workspace = Path(self.temp_dir.name) / "workspace"
        (workspace / "skill").mkdir(parents=True)
        (workspace / "inputs").mkdir()
        (workspace / "outputs").mkdir()
        baseline = snapshot_workspace(workspace)

        preparation = prepare_execution({
            "ok": True,
            "status": "ready_for_review",
            "stages": [{"title": "Create final document", "source": "stages/01.md"}],
            "commands": [],
        })
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "outputs": [{"value": "final.txt"}],
            "execution_preparation": preparation,
            "stage_dependency_mapping": {
                "human_review_required": True,
                "execution_authorized": False,
                "cycles": [],
                "stages": [{"stage_id": "stage_001", "depends_on": []}],
            },
            "verification_baseline": baseline,
        }
        for state in ("analyzing", "checking", "planning"):
            self.controller.transition(task_id, state)
        self.controller.set_plan(task_id, plan)
        self.assertEqual(self.controller.get_task(task_id)["state"], "awaiting_approval")
        self.controller.approve_task(task_id, True)
        self.controller.transition(task_id, "running")

        output = workspace / "outputs" / "final.txt"
        output.write_text("A verified agent-created deliverable.", encoding="utf-8")
        stage_result = complete_agent_stage(
            task_id=task_id,
            plan=plan,
            stage_id="stage_001",
            summary="Created the final document using approved agent tools.",
            artifacts=["outputs/final.txt"],
            controller=self.controller,
            workspace=workspace,
            snapshotter=snapshot_workspace,
        )
        self.assertTrue(stage_result["ok"], stage_result)
        self.assertFalse(self.controller.get_task(task_id)["executed_skill_code"])

        self.controller.transition(task_id, "verifying")
        execution_result = {
            "ok": True, "commands_total": 0, "commands_run": 0,
            "commands_executed": False, "agent_stages_completed": 1,
            "results": [],
        }
        self.controller.record_execution_result(task_id, execution_result)
        workspace_report = verify_workspace(workspace, baseline)
        output_check = verify_declared_outputs(
            workspace, plan["outputs"],
            workspace_report["evidence"]["changed_files"],
        )
        self.assertTrue(output_check["passed"], output_check)
        self.controller.record_verification_result(task_id, {
            "checks": [
                {"id": "workspace_integrity", "passed": workspace_report["ok"]},
                {"id": "agent_stages_verified", "passed": True},
                {"id": "declared_outputs_match", "passed": output_check["passed"]},
            ],
            "artifacts": output_check["matched_files"],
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


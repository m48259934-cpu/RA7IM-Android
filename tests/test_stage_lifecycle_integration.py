import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController
from engine.runtime.stage_execution import execute_single_stage
from engine.runtime.verification_engine import (
    snapshot_workspace,
    verify_workspace,
    verify_execution_result,
    verify_declared_outputs,
)


class StageLifecycleIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.controller = ExecutionController(root / "tasks.sqlite3")
        task = self.controller.create_task("integration-test-skill")
        self.task_id = task["task_id"]
        self.workspace = root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "skill").mkdir()
        (self.workspace / "inputs").mkdir()
        self.baseline = snapshot_workspace(self.workspace)

        self.stages = [
            {"stage_id": "stage-1", "title": "Generate output"},
            {"stage_id": "stage-2", "title": "Validate output"},
        ]
        self.manifest = [
            {
                "order": 1, "stage_id": "stage-1",
                "command": "generate", "argv": ["fake-generate"], "cwd": "skill",
                "stdout_path": "work/generated.log",
            },
            {
                "order": 2, "stage_id": "stage-2",
                "command": "validate", "argv": ["fake-validate"], "cwd": "skill",
            },
        ]
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stage_dependency_mapping": {
                "human_review_required": True,
                "execution_authorized": False,
                "cycles": [],
                "stages": [
                    {"stage_id": "stage-1", "depends_on": []},
                    {"stage_id": "stage-2", "depends_on": ["stage-1"]},
                ],
            },
            "execution_preparation": {
                "execution_ready": True,
                "commands_executable": True,
                "stages": self.stages,
                "execution_manifest": self.manifest,
            },
            "verification_baseline": self.baseline,
            "outputs": ["video.mp4"],
        }
        self.controller.transition(self.task_id, "analyzing")
        self.controller.transition(self.task_id, "checking")
        self.controller.transition(self.task_id, "planning")
        plan["workspace"] = {
            "workspace": str(self.workspace),
            "skill_id": "integration-test-skill",
            "attachments": [
                {"path": "inputs/reference.png", "name": "reference.png", "kind": "image"}
            ],
            "skill_attachment_id": "a" * 32,
        }
        plan["assessment"] = {
            "reader": {"file_count": 7, "text_bytes": 12345, "truncated": False, "errors": []},
            "analysis": {"inputs": ["voice.mp3"], "outputs": ["video.mp4"],
                         "dependencies": ["ffmpeg"], "stages": self.stages},
            "environment": {"available": ["ffmpeg"]},
            "compatibility": {"compatible": True},
            "attachments": [{"name": "reference.png", "kind": "image"}],
        }
        self.controller.set_plan(self.task_id, plan)
        self.controller.approve_task(self.task_id, True)
        self.controller.transition(self.task_id, "running")
        self.plan = plan

    def tearDown(self):
        self.temp.cleanup()

    def runner(self, task_id, argv, cwd="skill", timeout=300, stdout_path=None):
        if argv[0] == "fake-generate":
            output = self.workspace / "outputs" / "video.mp4"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(b"test-video-output")
        return {
            "ok": True, "returncode": 0,
            "stdout": "ok", "stderr": "",
        }

    def test_approved_stages_and_final_verification_complete_task(self):
        with self.assertRaises(PermissionError):
            self.controller.record_stage_started(self.task_id, "stage-2")

        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])
        self.assertEqual(
            self.controller.get_task(self.task_id)["stage_progress"][0]["status"],
            "verified",
        )

        second = execute_single_stage(
            self.task_id, self.plan, "stage-2", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(second["ok"])

        task = self.controller.get_task(self.task_id)
        self.assertEqual(
            [item["status"] for item in task["stage_progress"]],
            ["verified", "verified"],
        )
        successful = [
            item for item in task["execution_progress"]
            if item.get("status") == "completed" and item.get("ok") is True
        ]
        execution_result = {
            "ok": True,
            "commands_total": len(self.manifest),
            "commands_run": len(successful),
            "commands_executed": bool(successful),
            "results": successful,
        }

        self.controller.transition(self.task_id, "verifying")
        self.controller.record_execution_result(self.task_id, execution_result)
        with patch(
            "engine.runtime.verification_engine._validate_media_file",
            return_value=(True, "Synthetic video stream verified for lifecycle test"),
        ):
            report = verify_workspace(self.workspace, self.baseline)
        report["checks"].append(verify_execution_result(execution_result))
        report["checks"].append(
            verify_declared_outputs(
                self.workspace,
                self.plan["outputs"],
                report["evidence"]["changed_files"],
            )
        )
        report["ok"] = bool(report["checks"]) and all(
            item.get("passed") is True for item in report["checks"]
        )
        self.controller.record_verification_result(self.task_id, report)
        self.controller.transition(
            self.task_id, "completed" if report["ok"] else "failed"
        )

        final_task = self.controller.get_task(self.task_id)
        self.assertTrue(report["ok"])
        self.assertEqual(final_task["state"], "completed")



    def test_stage_start_claim_is_atomic_across_controller_instances(self):
        # Simulate two server workers that loaded the same queued task before
        # either worker attempted to start the stage.
        second_controller = ExecutionController(self.controller._db_path)
        self.assertEqual(
            second_controller.get_task(self.task_id)["stage_progress"][0]["status"],
            "queued",
        )

        first_claim = self.controller.record_stage_started(
            self.task_id, "stage-1"
        )
        self.assertEqual(first_claim["status"], "running")

        with self.assertRaisesRegex(ValueError, "Only a queued stage can start"):
            second_controller.record_stage_started(self.task_id, "stage-1")

        persisted = ExecutionController(self.controller._db_path)
        task = persisted.get_task(self.task_id)
        self.assertEqual(task["stage_progress"][0]["status"], "running")
        self.assertFalse(task["execution_authorized"])

    def test_stage_start_refreshes_payload_cache_for_same_worker(self):
        self.controller.record_stage_started(self.task_id, "stage-1")

        # The next mutation uses _persist_task and must compare against the
        # payload written by record_stage_started in this same controller.
        result = self.controller.record_stage_result(
            self.task_id, "stage-1", {"ok": True, "summary": "stage finished"}
        )
        self.assertEqual(result["status"], "completed")

        persisted = ExecutionController(self.controller._db_path)
        stage = persisted.get_task(self.task_id)["stage_progress"][0]
        self.assertEqual(stage["status"], "completed")
        self.assertEqual(stage["result"]["summary"], "stage finished")

    def test_command_start_rejects_manifest_tampering(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        forged = dict(self.manifest[0])
        forged["command"] = "different-command"
        with self.assertRaises(PermissionError):
            self.controller.record_command_started(self.task_id, forged)

        recorded = self.controller.record_command_started(
            self.task_id, self.manifest[0]
        )
        self.assertEqual(recorded["command"], "generate")
        self.assertEqual(recorded["stage_id"], "stage-1")
        self.assertEqual(recorded["stdout_path"], "work/generated.log")

    def test_command_result_requires_strict_boolean_and_running_task(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        self.controller.record_command_started(self.task_id, self.manifest[0])
        with self.assertRaises(ValueError):
            self.controller.record_command_result(
                self.task_id, 1, {"ok": "true", "returncode": 0}
            )

    def test_execution_result_cannot_be_recorded_before_verification(self):
        result = {
            "ok": True,
            "commands_total": 2,
            "commands_run": 2,
            "commands_executed": True,
            "results": [{}, {}],
        }
        with self.assertRaises(PermissionError):
            self.controller.record_execution_result(self.task_id, result)



    def test_restart_preserves_skill_analysis_workspace_and_attachment_context(self):
        before = self.controller.get_task(self.task_id)
        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        after = restored.get_task(self.task_id)

        self.assertEqual(after["plan"]["assessment"], before["plan"]["assessment"])
        self.assertEqual(after["plan"]["workspace"], before["plan"]["workspace"])
        self.assertEqual(after["plan"]["execution_preparation"],
                         before["plan"]["execution_preparation"])
        self.assertEqual(after["stage_progress"], before["stage_progress"])
        self.assertEqual(after["skill_id"], "integration-test-skill")
        # A task interrupted while running is marked failed until its recovery path is reviewed.
        self.assertEqual(after["state"], "failed")
        self.assertIsNone(after["approval"])
        self.assertFalse(after["execution_authorized"])
        self.assertTrue(any(
            event.get("event") == "interrupted_after_restart"
            for event in after["events"]
        ))

    def test_restart_recovery_preserves_verified_stages_and_requires_approval(self):
        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])

        # A fresh controller simulates a server restart using the same SQLite DB.
        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        interrupted = restored.get_task(self.task_id)
        self.assertEqual(interrupted["state"], "failed")
        self.assertEqual(interrupted["stage_progress"][0]["status"], "verified")

        recovered = restored.prepare_task_recovery(self.task_id)
        self.assertEqual(recovered["state"], "awaiting_approval")
        self.assertFalse(recovered["execution_authorized"])
        self.assertIsNone(recovered["approval"])
        self.assertEqual(
            [item["status"] for item in recovered["stage_progress"]],
            ["verified", "queued"],
        )
        self.assertTrue(
            recovered["events"][-1]["details"]["fresh_user_approval_required"]
        )

        # Only a fresh approval can authorize execution after recovery.
        restored.approve_task(self.task_id, True)
        restored.transition(self.task_id, "running")
        second = execute_single_stage(
            self.task_id, self.plan, "stage-2", restored,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(second["ok"])
        self.assertEqual(
            [item["status"] for item in restored.get_task(self.task_id)["stage_progress"]],
            ["verified", "verified"],
        )

    def test_restart_recovery_rejects_command_history_manifest_mismatch(self):
        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])

        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["execution_progress"][0]["command"] = "tampered-command"
            self.controller._persist_task(task)

        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        with self.assertRaisesRegex(PermissionError, "manifest mismatches"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")

    def test_restart_recovery_rejects_missing_command_for_verified_stage(self):
        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])

        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["execution_progress"].clear()
            self.controller._persist_task(task)

        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        with self.assertRaisesRegex(PermissionError, "missing a completed"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")

    def test_restart_recovery_refuses_unknown_inflight_command(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        self.controller.record_command_started(self.task_id, self.manifest[0])
        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        task = restored.get_task(self.task_id)
        self.assertEqual(task["state"], "failed")
        self.assertEqual(task["execution_progress"][0]["status"], "unknown")
        with self.assertRaisesRegex(PermissionError, "manual review"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")

    def test_restart_recovery_rejects_verified_stage_with_unverified_dependency(self):
        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["stage_progress"][0]["status"] = "queued"
            task["stage_progress"][1]["status"] = "verified"
            task["execution_progress"] = [{
                "order": 2,
                "stage_id": "stage-2",
                "command": "validate",
                "status": "completed",
                "ok": True,
                "returncode": 0,
            }]
            self.controller._persist_task(task)

        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")
        with self.assertRaisesRegex(PermissionError, "unverified dependency"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")


    def test_restart_recovery_rejects_stdout_target_history_mismatch(self):
        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])
        with self.controller._lock:
            task = self.controller._get_task(self.task_id)
            task["execution_progress"][0]["stdout_path"] = "outputs/forged.log"
            self.controller._persist_task(task)
        restored = ExecutionController(self.controller._db_path, recover_interrupted=True)
        with self.assertRaisesRegex(PermissionError, "manifest mismatches"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")


    def test_stale_worker_cannot_overwrite_command_result(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        self.controller.record_command_started(self.task_id, self.manifest[0])
        stale_controller = ExecutionController(self.controller._db_path)

        first = self.controller.record_command_result(
            self.task_id, 1,
            {"ok": True, "returncode": 0, "stdout": "first worker"},
        )
        self.assertEqual(first["status"], "completed")

        with self.assertRaisesRegex(RuntimeError, "changed in another worker"):
            stale_controller.record_command_result(
                self.task_id, 1,
                {"ok": False, "returncode": 1, "stderr": "stale overwrite"},
            )

        persisted = ExecutionController(self.controller._db_path)
        command = persisted.get_task(self.task_id)["execution_progress"][0]
        self.assertTrue(command["ok"])
        self.assertEqual(command["stdout"], "first worker")
        self.assertNotIn("stale overwrite", command.get("stderr", ""))
        self.assertEqual(
            stale_controller.get_task(self.task_id)["execution_progress"][0]["stdout"],
            "first worker",
        )


    def test_stale_worker_cannot_overwrite_stage_verification(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        self.controller.record_stage_result(
            self.task_id, "stage-1", {"ok": True, "summary": "first result"}
        )
        stale_controller = ExecutionController(self.controller._db_path)

        first = self.controller.record_stage_verification(
            self.task_id, "stage-1", {"passed": True, "summary": "verified"}
        )
        self.assertEqual(first["status"], "verified")

        with self.assertRaisesRegex(RuntimeError, "changed in another worker"):
            stale_controller.record_stage_verification(
                self.task_id, "stage-1", {"passed": False, "summary": "stale failure"}
            )

        persisted = ExecutionController(self.controller._db_path)
        stage = persisted.get_task(self.task_id)["stage_progress"][0]
        self.assertEqual(stage["status"], "verified")
        self.assertTrue(stage["verification"]["passed"])
        self.assertEqual(stage["verification"]["summary"], "verified")


if __name__ == "__main__":
    unittest.main()

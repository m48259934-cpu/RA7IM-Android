import tempfile
import unittest
from copy import deepcopy
from threading import Event, Thread, RLock
from unittest.mock import patch
from pathlib import Path

from engine.runtime.execution_controller import ExecutionController
from engine.runtime.stage_execution import execute_manifest_by_stage, execute_single_stage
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

    def runner(self, task_id, argv, cwd="skill", timeout=300):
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


    def test_batch_stage_verification_exception_is_recorded_as_failure(self):
        calls = []

        def runner(task_id, argv, cwd="skill", timeout=300):
            calls.append(argv[0])
            return {"ok": True, "returncode": 0, "stdout": "ok", "stderr": ""}

        def broken_snapshotter(workspace):
            raise OSError("verification storage unavailable")

        result = execute_manifest_by_stage(
            self.task_id, self.plan, self.controller,
            runner, self.workspace, broken_snapshotter,
        )

        self.assertFalse(result["ok"])
        self.assertEqual(result["commands_run"], 1)
        self.assertEqual(calls, ["fake-generate"])
        task = self.controller.get_task(self.task_id)
        self.assertEqual(task["stage_progress"][0]["status"], "failed")
        self.assertIn(
            "OSError: verification storage unavailable",
            task["stage_progress"][0]["verification"]["summary"],
        )
        self.assertEqual(task["stage_progress"][1]["status"], "queued")

    def test_concurrent_stage_requests_execute_approved_command_only_once(self):
        entered_runner = Event()
        release_runner = Event()
        runner_calls = []
        outcomes = []

        def blocking_runner(*args, **kwargs):
            runner_calls.append(args[1][0])
            entered_runner.set()
            self.assertTrue(release_runner.wait(timeout=5))
            return {"ok": True, "returncode": 0, "stdout": "ok", "stderr": ""}

        def execute():
            try:
                outcomes.append(execute_single_stage(
                    self.task_id, self.plan, "stage-1", self.controller,
                    blocking_runner, self.workspace, snapshot_workspace,
                ))
            except Exception as exc:
                outcomes.append(exc)

        first = Thread(target=execute)
        first.start()
        self.assertTrue(entered_runner.wait(timeout=5))

        second = Thread(target=execute)
        second.start()
        second.join(timeout=5)
        release_runner.set()
        first.join(timeout=5)

        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(runner_calls, ["fake-generate"])
        self.assertEqual(len(outcomes), 2)
        self.assertEqual(sum(isinstance(item, dict) and item.get("ok") is True
                             for item in outcomes), 1)
        self.assertEqual(sum(isinstance(item, ValueError) for item in outcomes), 1)
        self.assertEqual(
            self.controller.get_task(self.task_id)["stage_progress"][0]["status"],
            "verified",
        )

    def test_verified_stage_cannot_be_replayed_after_lost_agent_response(self):
        first = execute_single_stage(
            self.task_id, self.plan, "stage-1", self.controller,
            self.runner, self.workspace, snapshot_workspace,
        )
        self.assertTrue(first["ok"])

        replay_calls = []

        def replay_runner(*args, **kwargs):
            replay_calls.append((args, kwargs))
            return {"ok": True, "returncode": 0}

        with self.assertRaisesRegex(ValueError, "Only a queued stage can start"):
            execute_single_stage(
                self.task_id, self.plan, "stage-1", self.controller,
                replay_runner, self.workspace, snapshot_workspace,
            )

        self.assertEqual(replay_calls, [])
        self.assertEqual(
            self.controller.get_task(self.task_id)["stage_progress"][0]["status"],
            "verified",
        )

    def test_separate_controllers_cannot_claim_same_stage(self):
        # Simulate two server processes that loaded the same task before either
        # process attempted to start the stage.
        second_controller = ExecutionController.__new__(ExecutionController)
        second_controller._tasks = deepcopy(self.controller._tasks)
        second_controller._lock = RLock()
        second_controller._db_path = self.controller._db_path
        self.assertEqual(
            second_controller.get_task(self.task_id)["stage_progress"][0]["status"],
            "queued",
        )

        self.controller.record_stage_started(self.task_id, "stage-1")
        with self.assertRaisesRegex(ValueError, "already claimed"):
            second_controller.record_stage_started(self.task_id, "stage-1")

        with self.controller._connect() as db:
            claims = db.execute(
                "SELECT COUNT(*) FROM execution_stage_claims WHERE task_id = ? AND stage_id = ?",
                (self.task_id, "stage-1"),
            ).fetchone()[0]
        self.assertEqual(claims, 1)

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
        restored = ExecutionController(self.controller._db_path)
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
        restored = ExecutionController(self.controller._db_path)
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

        restored = ExecutionController(self.controller._db_path)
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

        restored = ExecutionController(self.controller._db_path)
        with self.assertRaisesRegex(PermissionError, "missing a completed"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")

    def test_restart_recovery_refuses_unknown_inflight_command(self):
        self.controller.record_stage_started(self.task_id, "stage-1")
        self.controller.record_command_started(self.task_id, self.manifest[0])
        restored = ExecutionController(self.controller._db_path)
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

        restored = ExecutionController(self.controller._db_path)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")
        with self.assertRaisesRegex(PermissionError, "unverified dependency"):
            restored.prepare_task_recovery(self.task_id)
        self.assertEqual(restored.get_task(self.task_id)["state"], "failed")


if __name__ == "__main__":
    unittest.main()

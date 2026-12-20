import unittest
from engine.runtime.stage_execution import execute_manifest_by_stage, execute_single_stage


class FakeController:
    def __init__(self):
        self.events = []

    def record_stage_started(self, task_id, stage_id):
        self.events.append(("stage_started", stage_id))

    def record_command_started(self, task_id, item):
        self.events.append(("command_started", item["order"]))

    def record_command_result(self, task_id, order, result):
        self.events.append(("command_result", order, bool(result.get("ok"))))

    def record_stage_result(self, task_id, stage_id, result):
        self.events.append(("stage_result", stage_id, result["ok"]))

    def record_stage_verification(self, task_id, stage_id, report):
        self.events.append(("stage_verified", stage_id, report["passed"]))


def make_plan():
    return {"execution_preparation": {
        "stages": [
            {"stage_id": "stage_001"},
            {"stage_id": "stage_002"},
            {"stage_id": "stage_003"},
        ],
        "execution_manifest": [
            {"order": 1, "stage_id": "stage_001", "command": "python a.py", "argv": ["python", "a.py"]},
            {"order": 2, "stage_id": "stage_002", "command": "python b.py", "argv": ["python", "b.py"]},
            {"order": 3, "stage_id": "stage_002", "command": "python c.py", "argv": ["python", "c.py"]},
        ],
    }}


class StageExecutionTests(unittest.TestCase):
    def test_commands_are_recorded_under_their_documented_stage(self):
        controller = FakeController()
        result = execute_manifest_by_stage(
            "task", make_plan(), controller,
            lambda *a, **k: {"ok": True, "returncode": 0},
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["commands_run"], 3)
        self.assertIn(("stage_verified", "stage_001", True), controller.events)
        self.assertIn(("stage_verified", "stage_002", True), controller.events)
        self.assertNotIn(("stage_started", "stage_003"), controller.events)

    def test_failed_stage_stops_later_stages(self):
        controller = FakeController()
        def runner(task_id, argv, **kwargs):
            return {"ok": argv[-1] != "b.py", "returncode": 1}
        result = execute_manifest_by_stage(
            "task", make_plan(), controller, runner,
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["commands_run"], 2)
        self.assertNotIn(("stage_started", "stage_003"), controller.events)
        self.assertNotIn(("stage_verified", "stage_002", True), controller.events)

    def test_unknown_stage_is_rejected_before_runner(self):
        plan = make_plan()
        plan["execution_preparation"]["execution_manifest"][0]["stage_id"] = "missing"
        controller = FakeController()
        called = []
        with self.assertRaises(ValueError):
            execute_manifest_by_stage(
                "task", plan, controller,
                lambda *a, **k: called.append(True) or {"ok": True},
                "/synthetic/workspace", lambda _: {"ok": True},
            )
        self.assertEqual(called, [])

    def test_out_of_order_stages_are_rejected_before_runner(self):
        plan = make_plan()
        manifest = plan["execution_preparation"]["execution_manifest"]
        manifest[0]["stage_id"] = "stage_002"
        manifest[1]["stage_id"] = "stage_001"
        controller = FakeController()
        called = []
        with self.assertRaises(ValueError):
            execute_manifest_by_stage(
                "task", plan, controller,
                lambda *a, **k: called.append(True) or {"ok": True},
                "/synthetic/workspace", lambda _: {"ok": True},
            )
        self.assertEqual(called, [])

    def test_runner_exception_is_recorded_as_stage_failure(self):
        controller = FakeController()
        def runner(*args, **kwargs):
            raise OSError("simulated process launch failure")
        result = execute_manifest_by_stage(
            "task", make_plan(), controller, runner,
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["commands_run"], 1)
        self.assertTrue(any(
            event[0] == "command_result" and event[2] is False
            for event in controller.events
        ))
        self.assertIn(("stage_result", "stage_001", False), controller.events)
        self.assertNotIn(("stage_started", "stage_002"), controller.events)

    def test_failed_single_stage_does_not_attempt_verification_of_failed_stage(self):
        controller = FakeController()
        result = execute_single_stage(
            "task", make_plan(), "stage_001", controller,
            lambda *a, **k: {"ok": False, "returncode": 1},
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertFalse(result["ok"])
        self.assertFalse(result["verification"]["passed"])
        self.assertEqual(result["verification"]["summary"],
                         "Stage execution failed; verification was not run")
        self.assertIn(("stage_result", "stage_001", False), controller.events)
        self.assertNotIn(("stage_verified", "stage_001", False), controller.events)

    def test_empty_single_stage_is_not_marked_verified(self):
        controller = FakeController()
        plan = make_plan()
        plan["execution_preparation"]["execution_manifest"] = [
            {"order": 1, "stage_id": "stage_002", "command": "python b.py", "argv": ["python", "b.py"]},
            {"order": 2, "stage_id": "stage_002", "command": "python c.py", "argv": ["python", "c.py"]},
        ]
        result = execute_single_stage(
            "task", plan, "stage_001", controller,
            lambda *a, **k: {"ok": True, "returncode": 0},
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "requires_agent_action")
        self.assertEqual(result["commands_run"], 0)
        self.assertFalse(result["verification"]["passed"])
        self.assertNotIn(("stage_started", "stage_001"), controller.events)
        self.assertNotIn(("stage_verified", "stage_001", True), controller.events)

    def test_single_stage_verification_exception_fails_closed(self):
        controller = FakeController()
        result = execute_single_stage(
            "task", make_plan(), "stage_001", controller,
            lambda *a, **k: {"ok": True, "returncode": 0},
            "/synthetic/workspace",
            lambda _: (_ for _ in ()).throw(OSError("snapshot failed")),
        )
        self.assertFalse(result["ok"])
        self.assertFalse(result["verification"]["passed"])
        self.assertIn(("stage_verified", "stage_001", False), controller.events)

    def test_workspace_scan_failure_blocks_stage_verification(self):
        controller = FakeController()
        result = execute_manifest_by_stage(
            "task", make_plan(), controller,
            lambda *a, **k: {"ok": True, "returncode": 0},
            "/synthetic/workspace", lambda _: {"ok": False},
        )
        self.assertFalse(result["ok"])
        self.assertIn(("stage_verified", "stage_001", False), controller.events)
        self.assertNotIn(("stage_started", "stage_002"), controller.events)

    def test_stdout_target_is_forwarded_only_when_approved(self):
        controller = FakeController()
        plan = {"execution_preparation": {
            "stages": [{"stage_id": "stage_001"}],
            "execution_manifest": [{
                "order": 1, "stage_id": "stage_001",
                "command": "python task.py > ../work/result.json",
                "argv": ["python", "task.py"],
                "stdout_path": "work/result.json",
            }],
        }}
        observed = {}
        def runner(task_id, argv, **kwargs):
            observed.update(kwargs)
            return {"ok": True, "returncode": 0}
        result = execute_manifest_by_stage(
            "task", plan, controller, runner,
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(observed.get("stdout_path"), "work/result.json")


    def test_transcription_output_is_created_and_stage_is_verified(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from engine.runtime.verification_engine import snapshot_workspace

        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "skill").mkdir()
            (workspace / "work").mkdir()
            plan = {"execution_preparation": {
                "stages": [{"stage_id": "stage_001"}],
                "execution_manifest": [{
                    "order": 1,
                    "stage_id": "stage_001",
                    "command": (
                        "python scripts/transcribe.py ../inputs/voice.mp3 "
                        "../work/script.txt > ../work/words.json"
                    ),
                    "argv": [
                        "python", "scripts/transcribe.py",
                        "../inputs/voice.mp3", "../work/script.txt",
                    ],
                    "stdout_path": "work/words.json",
                }],
            }}
            controller = FakeController()
            observed = {}

            def runner(task_id, argv, **kwargs):
                observed.update(kwargs)
                target = workspace / kwargs["stdout_path"]
                target.write_text(
                    '{"words":[{"word":"hello","start":0.0,"end":0.3}]}',
                    encoding="utf-8",
                )
                return {"ok": True, "returncode": 0}

            result = execute_single_stage(
                "task", plan, "stage_001", controller, runner,
                workspace, snapshot_workspace,
            )

            self.assertTrue(result["ok"], result)
            self.assertEqual(observed["stdout_path"], "work/words.json")
            self.assertTrue((workspace / "work/words.json").is_file())
            self.assertIn(
                ("stage_verified", "stage_001", True),
                controller.events,
            )

    def test_no_stdout_target_does_not_add_runner_keyword(self):
        controller = FakeController()
        observed = {}
        def runner(task_id, argv, **kwargs):
            observed.update(kwargs)
            return {"ok": True, "returncode": 0}
        execute_manifest_by_stage(
            "task", make_plan(), controller, runner,
            "/synthetic/workspace", lambda _: {"ok": True},
        )
        self.assertNotIn("stdout_path", observed)


if __name__ == "__main__":
    unittest.main()

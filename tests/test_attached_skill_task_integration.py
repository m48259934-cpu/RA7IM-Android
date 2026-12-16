import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from assistant.server import Handler
from engine.runtime import skill_workspace


class FakeController:
    def __init__(self):
        self.tasks = {}
        self.transitions = []
        self.create_calls = 0

    def create_task(self, skill_id):
        self.create_calls += 1
        task_id = uuid.uuid4().hex
        task = {
            "task_id": task_id,
            "skill_id": skill_id,
            "state": "created",
            "plan": None,
            "execution_authorized": False,
            "executed_skill_code": False,
            "installed_anything": False,
        }
        self.tasks[task_id] = task
        return dict(task)

    def get_task(self, task_id):
        if task_id not in self.tasks:
            raise KeyError("Task not found")
        return dict(self.tasks[task_id])

    def transition(self, task_id, state):
        self.tasks[task_id]["state"] = state
        self.transitions.append(state)

    def set_plan(self, task_id, plan):
        task = self.tasks[task_id]
        task["plan"] = dict(plan)
        task["state"] = {
            "partially_ready": "review_required",
            "ready_for_review": "awaiting_approval",
            "not_ready": "blocked",
        }[plan["status"]]
        return dict(task)


class AttachedSkillTaskIntegrationTests(unittest.TestCase):
    def test_attached_skill_is_copied_and_task_uses_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pending = root / "pending_skills"
            workspaces = root / "workspaces"

            attachment_id = uuid.uuid4().hex
            skill_id = "synthetic-skill"
            source = pending / attachment_id / skill_id
            source.mkdir(parents=True)

            skill_text = (
                "# Synthetic Skill\n\n"
                "This is inert test documentation.\n"
            )
            (source / "SKILL.md").write_text(
                skill_text, encoding="utf-8"
            )

            fake_controller = FakeController()
            handler = Handler.__new__(Handler)

            payload = {
                "skill_id": skill_id,
                "skill_attachment_id": attachment_id,
                "available_inputs": [],
                "attachments": [],
            }
            body = json.dumps(payload).encode("utf-8")
            handler.rfile = io.BytesIO(body)
            handler.get_content_length = lambda: len(body)

            response = {}
            handler.send_json = (
                lambda status, data:
                response.update(status=status, data=data)
            )

            fake_skill_data = {
                "ok": True,
                "file_count": 1,
                "text_bytes": len(skill_text.encode("utf-8")),
                "truncated": False,
                "errors": [],
            }
            fake_analysis = {
                "ok": True,
                "metadata": {},
                "description": "Synthetic test skill",
                "inputs": [],
                "outputs": [],
                "dependencies": [],
                "stages": [],
            }

            with (
                patch.object(skill_workspace, "ROOT", root),
                patch.object(skill_workspace, "PENDING_SKILLS", pending),
                patch.object(skill_workspace, "WORKSPACES", workspaces),
                patch("assistant.server.ROOT", root),
                patch("assistant.server.controller", fake_controller),
                patch("assistant.server.read_skill", return_value=fake_skill_data),
                patch("assistant.server.analyze_skill_data", return_value=fake_analysis),
                patch("assistant.server.check_skill_environment", return_value={}),
                patch("assistant.server.evaluate_compatibility", return_value={}),
                patch(
                    "assistant.server.build_execution_plan",
                    return_value={
                        "ok": True,
                        "status": "not_ready",
                        "reasons": ["Synthetic test: execution unavailable"],
                        "execution_authorized": False,
                        "executed_skill_code": False,
                        "installed_anything": False,
                    },
                ),
                patch(
                    "assistant.server.prepare_execution",
                    return_value={
                        "execution_ready": False,
                        "commands_executable": False,
                        "stages": [],
                    },
                ),
                patch(
                    "engine.runtime.verification_engine.snapshot_workspace",
                    return_value={"ok": True, "files": []},
                ),
            ):
                handler.create_execution_task()

                self.assertEqual(response["status"], 201)
                self.assertTrue(response["data"]["ok"])

                task = response["data"]["task"]
                plan = response["data"]["plan"]
                task_id = task["task_id"]

                self.assertEqual(task["state"], "blocked")
                self.assertEqual(plan["workspace"]["skill_source"], "attached")
                self.assertEqual(plan["workspace"]["skill_attachment_id"], attachment_id)
                self.assertFalse(task["execution_authorized"])
                self.assertFalse(task["executed_skill_code"])
                self.assertFalse(task["installed_anything"])

                workspace_path = root / plan["workspace"]["workspace"]
                skill_directory = plan["workspace"]["skill_directory"]
                copied_skill = workspace_path / skill_directory / "SKILL.md"
                self.assertTrue(
                    copied_skill.is_file(),
                    f"Copied skill document not found: {copied_skill}",
                )

                self.assertEqual(
                    copied_skill.read_text(encoding="utf-8"),
                    skill_text,
                )

                with patch.object(
                    skill_workspace,
                    "get_workspace",
                    return_value=workspace_path,
                ):
                    read_result = handler.agent_read_task_skill_file(
                        task_id,
                        "SKILL.md",
                        0,
                        8000,
                    )

                self.assertTrue(read_result.get("ok"), read_result)
                self.assertEqual(read_result.get("content"), skill_text)

                self.assertEqual(
                    fake_controller.transitions,
                    ["analyzing", "checking", "planning"],
                )


    def test_followup_answer_reassesses_the_same_partial_task(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pending = root / "pending_skills"
            workspaces = root / "workspaces"
            attachment_id = uuid.uuid4().hex
            skill_id = "synthetic-skill"
            source = pending / attachment_id / skill_id
            source.mkdir(parents=True)
            skill_text = "# Synthetic Skill\\n\\nInert instructions.\\n"
            (source / "SKILL.md").write_text(skill_text, encoding="utf-8")

            fake_controller = FakeController()
            existing = fake_controller.create_task(skill_id)
            task_id = existing["task_id"]
            workspace = workspaces / task_id
            (workspace / "skill").mkdir(parents=True)
            (workspace / "inputs").mkdir()
            (workspace / "skill" / "SKILL.md").write_text(skill_text, encoding="utf-8")
            existing_task = fake_controller.tasks[task_id]
            existing_task["state"] = "review_required"
            existing_task["plan"] = {
                "status": "partially_ready",
                "workspace": {
                    "workspace": str(workspace.relative_to(root)),
                    "skill_source": "attached",
                    "skill_attachment_id": attachment_id,
                    "skill_directory": "skill",
                    "input_directory": "inputs",
                    "output_directory": "outputs",
                    "attachments": [],
                },
            }
            fake_controller.create_calls = 0

            handler = Handler.__new__(Handler)
            payload = {
                "skill_id": skill_id,
                # The follow-up message does not re-upload the skill ZIP.
                # The server must recover its attachment identity from task state.
                "task_id": task_id,
                "available_inputs": ["Narration audio file supplied after clarification"],
                "attachments": [],
            }
            body = json.dumps(payload).encode("utf-8")
            handler.rfile = io.BytesIO(body)
            handler.get_content_length = lambda: len(body)
            response = {}
            handler.send_json = lambda status, data: response.update(status=status, data=data)

            fake_skill_data = {
                "ok": True, "file_count": 1, "text_bytes": len(skill_text),
                "truncated": False, "errors": [],
            }
            fake_analysis = {
                "ok": True, "metadata": {}, "description": "Synthetic",
                "inputs": [{"value": "Narration audio file"}],
                "outputs": [], "dependencies": [], "stages": [],
            }
            captured = {}

            def build_plan(analysis, environment, available_inputs=None, compatibility=None):
                captured["available_inputs"] = list(available_inputs or [])
                return {
                    "ok": True, "status": "partially_ready",
                    "reasons": ["Another requirement remains"],
                    "execution_authorized": False,
                    "executed_skill_code": False,
                    "installed_anything": False,
                }

            with (
                patch.object(skill_workspace, "ROOT", root),
                patch.object(skill_workspace, "PENDING_SKILLS", pending),
                patch.object(skill_workspace, "WORKSPACES", workspaces),
                patch("assistant.server.ROOT", root),
                patch("assistant.server.controller", fake_controller),
                patch("assistant.server.read_skill", return_value=fake_skill_data),
                patch("assistant.server.analyze_skill_data", return_value=fake_analysis),
                patch("assistant.server.check_skill_environment", return_value={}),
                patch("assistant.server.evaluate_compatibility", return_value={}),
                patch("assistant.server.build_execution_plan", side_effect=build_plan),
                patch("assistant.server.prepare_execution", return_value={
                    "execution_ready": False, "commands_executable": False, "stages": [],
                }),
                patch("engine.runtime.verification_engine.snapshot_workspace", return_value={
                    "ok": True, "files": [],
                }),
            ):
                handler.create_execution_task()

            self.assertEqual(response["status"], 201)
            self.assertTrue(response["data"]["ok"])
            self.assertEqual(response["data"]["task"]["task_id"], task_id)
            self.assertEqual(response["data"]["task"]["state"], "review_required")
            self.assertEqual(fake_controller.create_calls, 0)
            self.assertEqual(fake_controller.transitions, [])
            self.assertEqual(
                captured["available_inputs"],
                ["Narration audio file supplied after clarification"],
            )
            self.assertTrue(response["data"]["plan"]["workspace"]["resumed"])

    def test_resume_rejects_a_different_skill_for_existing_task(self):
        fake_controller = FakeController()
        task = fake_controller.create_task("original-skill")
        task_id = task["task_id"]
        fake_controller.tasks[task_id]["state"] = "review_required"
        fake_controller.tasks[task_id]["plan"] = {"status": "partially_ready"}
        handler = Handler.__new__(Handler)
        payload = {
            "skill_id": "different-skill",
            "task_id": task_id,
            "available_inputs": [],
            "attachments": [],
        }
        body = json.dumps(payload).encode("utf-8")
        handler.rfile = io.BytesIO(body)
        handler.get_content_length = lambda: len(body)
        response = {}
        handler.send_json = lambda status, data: response.update(status=status, data=data)
        with patch("assistant.server.controller", fake_controller):
            handler.create_execution_task()
        self.assertEqual(response["status"], 409)
        self.assertEqual(fake_controller.create_calls, 1)

    def test_mismatched_attached_skill_is_rejected_before_task_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pending = root / "pending_skills"
            attachment_id = uuid.uuid4().hex

            wrong_skill = pending / attachment_id / "different-skill"
            wrong_skill.mkdir(parents=True)
            (wrong_skill / "SKILL.md").write_text(
                "# Inert test document\\n",
                encoding="utf-8",
            )

            fake_controller = FakeController()
            handler = Handler.__new__(Handler)

            payload = {
                "skill_id": "synthetic-skill",
                "skill_attachment_id": attachment_id,
                "available_inputs": [],
                "attachments": [],
            }
            body = json.dumps(payload).encode("utf-8")
            handler.rfile = io.BytesIO(body)
            handler.get_content_length = lambda: len(body)

            response = {}
            handler.send_json = (
                lambda status, data:
                response.update(status=status, data=data)
            )

            with (
                patch.object(skill_workspace, "ROOT", root),
                patch.object(skill_workspace, "PENDING_SKILLS", pending),
                patch.object(
                    skill_workspace, "WORKSPACES", root / "workspaces"
                ),
                patch("assistant.server.ROOT", root),
                patch("assistant.server.controller", fake_controller),
            ):
                handler.create_execution_task()

            self.assertEqual(response["status"], 400)
            self.assertFalse(response["data"]["ok"])
            self.assertEqual(fake_controller.tasks, {})


    def test_symlinked_attached_skill_is_rejected_before_task_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pending = root / "pending_skills"
            attachment_id = uuid.uuid4().hex

            external = root / "external-skill"
            external.mkdir()
            (external / "SKILL.md").write_text(
                "# Inert external test document",
                encoding="utf-8",
            )

            pending_dir = pending / attachment_id
            pending_dir.mkdir(parents=True)
            (pending_dir / "synthetic-skill").symlink_to(external)

            fake_controller = FakeController()
            handler = Handler.__new__(Handler)

            payload = {
                "skill_id": "synthetic-skill",
                "skill_attachment_id": attachment_id,
                "available_inputs": [],
                "attachments": [],
            }
            body = json.dumps(payload).encode("utf-8")
            handler.rfile = io.BytesIO(body)
            handler.get_content_length = lambda: len(body)

            response = {}
            handler.send_json = (
                lambda status, data:
                response.update(status=status, data=data)
            )

            with (
                patch.object(skill_workspace, "ROOT", root),
                patch.object(skill_workspace, "PENDING_SKILLS", pending),
                patch.object(
                    skill_workspace, "WORKSPACES", root / "workspaces"
                ),
                patch("assistant.server.ROOT", root),
                patch("assistant.server.controller", fake_controller),
            ):
                handler.create_execution_task()

            self.assertEqual(response["status"], 400)
            self.assertFalse(response["data"]["ok"])
            self.assertEqual(fake_controller.tasks, {})


    def test_symlinked_pending_root_is_rejected_before_task_creation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            external = root / "external-pending"
            external.mkdir()
            pending_link = root / "pending-link"
            pending_link.symlink_to(external, target_is_directory=True)

            attachment_id = uuid.uuid4().hex
            fake_controller = FakeController()
            handler = Handler.__new__(Handler)

            payload = {
                "skill_id": "synthetic-skill",
                "skill_attachment_id": attachment_id,
                "available_inputs": [],
                "attachments": [],
            }
            body = json.dumps(payload).encode("utf-8")
            handler.rfile = io.BytesIO(body)
            handler.get_content_length = lambda: len(body)

            response = {}
            handler.send_json = (
                lambda status, data:
                response.update(status=status, data=data)
            )

            with (
                patch.object(skill_workspace, "ROOT", root),
                patch.object(
                    skill_workspace, "PENDING_SKILLS", pending_link
                ),
                patch.object(
                    skill_workspace, "WORKSPACES", root / "workspaces"
                ),
                patch("assistant.server.ROOT", root),
                patch("assistant.server.controller", fake_controller),
            ):
                handler.create_execution_task()

            self.assertEqual(response["status"], 400)
            self.assertFalse(response["data"]["ok"])
            self.assertEqual(fake_controller.tasks, {})


if __name__ == "__main__":
    unittest.main()

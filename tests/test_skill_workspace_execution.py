import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime import task_workspace
from engine.runtime.execution_engine import resolve_skill_command_templates
from engine.runtime.command_mapper import classify_and_map_commands


class FakeController:
    def __init__(self, state="approved", authorized=True):
        self.task = {
            "state": state,
            "execution_authorized": authorized,
        }

    def get_task(self, task_id):
        return self.task


class TaskWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "skill" / "work").mkdir(parents=True)
        (self.root / "outputs").mkdir()
        (self.root / "inputs").mkdir()
        self.controller = FakeController()

    def tearDown(self):
        self.temp.cleanup()

    def test_write_requires_explicit_approval(self):
        self.controller.task["execution_authorized"] = False
        with patch.object(task_workspace, "controller", self.controller), \
             patch.object(task_workspace, "get_workspace", return_value=self.root):
            with self.assertRaises(PermissionError):
                task_workspace.write_task_workspace_file(
                    "task", "skill/work/scenes.json", "{}"
                )

    def test_write_and_chunked_read_inside_work_area(self):
        with patch.object(task_workspace, "controller", self.controller), \
             patch.object(task_workspace, "get_workspace", return_value=self.root):
            result = task_workspace.write_task_workspace_file(
                "task", "skill/work/scenes.json", '{"scene": 1}'
            )
            self.assertTrue(result["ok"])
            first = task_workspace.read_task_workspace_file(
                "task", "skill/work/scenes.json", offset=0, limit=5
            )
            self.assertEqual(first["content"], '{"sce')
            self.assertFalse(first["eof"])

    def test_write_outside_allowed_directories_is_rejected(self):
        with patch.object(task_workspace, "controller", self.controller), \
             patch.object(task_workspace, "get_workspace", return_value=self.root):
            with self.assertRaises(PermissionError):
                task_workspace.write_task_workspace_file(
                    "task", "skill/SKILL.md", "tampered"
                )

    def test_path_traversal_is_rejected(self):
        with patch.object(task_workspace, "controller", self.controller), \
             patch.object(task_workspace, "get_workspace", return_value=self.root):
            with self.assertRaises(ValueError):
                task_workspace.write_task_workspace_file(
                    "task", "skill/work/../../outside.txt", "bad"
                )


class SkillCommandResolutionTests(unittest.TestCase):
    def test_attached_audio_placeholders_are_resolved(self):
        plan = {"commands": [
            {"command": "python scripts/transcribe.py <audio> --out work/transcript.json"},
            {"command": "python scripts/render.py work/scenes.json --audio <audio> --preview"},
            {"command": "python scripts/render.py work/scenes.json --audio <audio> --out <name>.mp4"},
        ]}
        result = resolve_skill_command_templates(plan, {
            "attachments": [{"path": "inputs/narration.mp3"}]
        })
        self.assertTrue(result["ok"])
        self.assertIn("../inputs/narration.mp3", plan["commands"][0]["command"])
        self.assertIn("../inputs/narration.mp3", plan["commands"][1]["command"])
        self.assertIn("../outputs/video.mp4", plan["commands"][2]["command"])
        self.assertNotIn("<", " ".join(x["command"] for x in plan["commands"]))

    def test_audio_placeholder_requires_exactly_one_audio(self):
        with self.assertRaises(ValueError):
            resolve_skill_command_templates({"commands": []}, {"attachments": []})


class PreviewCommandClassificationTests(unittest.TestCase):
    def test_documented_render_preview_is_executable_production_step(self):
        analysis = {
            "commands": [{
                "command": "python scripts/render.py work/scenes.json --audio ../inputs/narration.mp3 --preview",
                "source": "SKILL.md",
                "line": 42,
            }],
            "stage_documentation": [{
                "source": "SKILL.md",
                "line": 35,
                "end_line": 50,
                "title": "5. Preview, then fix",
                "text": "Render the preview before full render.",
            }],
            "stages": [{"title": "5. Preview, then fix"}],
        }
        result = classify_and_map_commands(analysis)
        self.assertEqual(result[0]["category"], "production_candidate")
        self.assertTrue(result[0]["eligible_for_execution"])


if __name__ == "__main__":
    unittest.main()

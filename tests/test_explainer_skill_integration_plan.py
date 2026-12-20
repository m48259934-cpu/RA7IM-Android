import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.command_mapper import classify_and_map_commands
from engine.runtime.execution_engine import map_workspace_command_paths, prepare_execution
from engine.runtime.skill_analyzer import analyze_skill_data


SKILL_PATH = (
    Path(__file__).resolve().parents[1]
    / "engine" / "skill" / "arabic-explainer-video" / "SKILL.md"
)


class ExplainerSkillIntegrationPlanTests(unittest.TestCase):
    def test_checked_in_skill_docs_produce_executable_transcribe_preview_render_plan(self):
        skill_text = SKILL_PATH.read_text(encoding="utf-8")
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "arabic-explainer-video",
            "skill_md": skill_text,
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": skill_text,
            }],
            "file_count": 1,
            "truncated": False,
            "errors": [],
        })
        self.assertTrue(analysis["ok"])
        commands = classify_and_map_commands(analysis)

        transcription = next(
            item for item in commands if "scripts/transcribe.py" in item["command"]
        )
        preview = next(
            item for item in commands
            if "scripts/render.py" in item["command"] and "--preview" in item["command"]
        )
        render = next(
            item for item in commands
            if "scripts/render.py" in item["command"] and "--out video.mp4" in item["command"]
        )
        self.assertEqual(transcription["category"], "production_candidate")
        self.assertEqual(preview["category"], "production_candidate")
        self.assertEqual(render["category"], "production_candidate")
        self.assertLess(commands.index(preview), commands.index(render))

        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "skill" / "scripts").mkdir(parents=True)
            (root / "inputs").mkdir()
            (root / "work").mkdir()
            (root / "outputs").mkdir()
            plan = {
                "workspace": {"attachments": [{
                    "type": "audio",
                    "name": "narration.mp3",
                    "path": "inputs/narration.mp3",
                }]},
                "commands": commands,
            }
            mapping = map_workspace_command_paths(plan, root)
            self.assertGreaterEqual(mapping["mapped_commands"], 3)

            mapped_transcription = next(
                item["command"] for item in commands
                if "scripts/transcribe.py" in item["command"]
            )
            mapped_preview = next(
                item["command"] for item in commands
                if "scripts/render.py" in item["command"] and "--preview" in item["command"]
            )
            mapped_render = next(
                item["command"] for item in commands
                if "scripts/render.py" in item["command"] and "--out ../outputs/video.mp4" in item["command"]
            )
            self.assertIn("../inputs/narration.mp3", mapped_transcription)
            self.assertIn("--out ../work/transcript.json", mapped_transcription)
            self.assertIn("../work/scenes.json", mapped_preview)
            self.assertIn("../inputs/narration.mp3", mapped_preview)
            self.assertIn("../work/scenes.json", mapped_render)
            self.assertIn("../outputs/video.mp4", mapped_render)

            prepared = prepare_execution({
                "ok": True,
                "status": "ready_for_review",
                "stages": analysis["stages"],
                "commands": commands,
            })
            self.assertTrue(prepared["execution_ready"], prepared)
            manifest_commands = [item["command"] for item in prepared["execution_manifest"]]
            self.assertTrue(any("--preview" in item for item in manifest_commands))
            self.assertTrue(any("--out ../outputs/video.mp4" in item for item in manifest_commands))


if __name__ == "__main__":
    unittest.main()

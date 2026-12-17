import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.execution_engine import (
    map_workspace_command_paths,
    prepare_execution,
)


class WorkspaceCommandPathMappingTests(unittest.TestCase):
    def test_animator_commands_map_inputs_intermediates_and_outputs(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "skill" / "scripts").mkdir(parents=True)
            (root / "inputs").mkdir()
            (root / "work").mkdir()
            (root / "outputs").mkdir()
            (root / "skill" / "scripts" / "transcribe.py").write_text(
                "pass", encoding="utf-8"
            )

            plan = {
                "ok": True,
                "status": "ready_for_review",
                "workspace": {
                    "attachments": [{
                        "type": "audio",
                        "name": "narration final.mp3",
                        "path": "inputs/narration final.mp3",
                    }]
                },
                "stages": [{"title": f"Stage {index}"} for index in range(1, 10)],
                "commands": [
                    {
                        "command": (
                            "python scripts/transcribe.py voice.mp3 script.txt "
                            "> words.json"
                        ),
                        "category": "production_candidate",
                        "stage_id": "stage_005",
                        "source": "SKILL.md",
                        "line": 20,
                    },
                    {
                        "command": (
                            "python scripts/render.py story.json --stills sheet.jpg"
                        ),
                        "category": "production_candidate",
                        "stage_id": "stage_007",
                        "source": "SKILL.md",
                        "line": 22,
                    },
                    {
                        "command": (
                            "python scripts/render.py story.json --audio voice.mp3 "
                            "--words words.json --out video.mp4"
                        ),
                        "category": "production_candidate",
                        "stage_id": "stage_008",
                        "source": "SKILL.md",
                        "line": 23,
                    },
                ],
            }

            report = map_workspace_command_paths(plan, root)

            self.assertEqual(report["mapped_commands"], 3)
            self.assertEqual(
                plan["commands"][0]["command"],
                "python scripts/transcribe.py "
                "'../inputs/narration final.mp3' ../work/script.txt "
                "> ../work/words.json",
            )
            self.assertEqual(
                plan["commands"][1]["command"],
                "python scripts/render.py ../work/story.json "
                "--stills ../work/sheet.jpg",
            )
            self.assertEqual(
                plan["commands"][2]["command"],
                "python scripts/render.py ../work/story.json "
                "--audio '../inputs/narration final.mp3' "
                "--words ../work/words.json --out ../outputs/video.mp4",
            )

            prepared = prepare_execution(plan)
            self.assertTrue(prepared["execution_ready"], prepared)
            self.assertEqual(
                prepared["execution_manifest"][0]["stdout_path"],
                "work/words.json",
            )
            self.assertEqual(
                prepared["execution_manifest"][2]["argv"],
                [
                    "python", "scripts/render.py", "../work/story.json",
                    "--audio", "../inputs/narration final.mp3",
                    "--words", "../work/words.json",
                    "--out", "../outputs/video.mp4",
                ],
            )

    def test_skill_relative_existing_file_is_not_moved_to_task_work(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "skill"
            skill.mkdir()
            (skill / "config.json").write_text("{}", encoding="utf-8")
            plan = {
                "workspace": {"attachments": []},
                "commands": [{
                    "command": "python scripts/run.py config.json",
                    "category": "production_candidate",
                    "stage_id": "stage_001",
                }],
            }

            report = map_workspace_command_paths(plan, root)

            self.assertEqual(report["mapped_commands"], 0)
            self.assertEqual(
                plan["commands"][0]["command"],
                "python scripts/run.py config.json",
            )

    def test_already_mapped_paths_are_left_unchanged(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "skill").mkdir()
            plan = {
                "workspace": {"attachments": []},
                "commands": [{
                    "command": (
                        "python scripts/render.py ../work/story.json "
                        "--out ../outputs/video.mp4"
                    ),
                    "category": "production_candidate",
                    "stage_id": "stage_001",
                }],
            }

            report = map_workspace_command_paths(plan, root)

            self.assertEqual(report["mapped_commands"], 0)
            self.assertEqual(
                plan["commands"][0]["command"],
                "python scripts/render.py ../work/story.json "
                "--out ../outputs/video.mp4",
            )


if __name__ == "__main__":
    unittest.main()

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine.runtime.execution_engine import (
    _parse_command, prepare_execution, validate_execution_manifest,
)
from engine.runtime.execution_runner import run_skill_command
from tool.task_filesystem import read_task_file


class StdoutRedirectionParsingTests(unittest.TestCase):
    def test_accepts_single_workspace_stdout_target(self):
        argv, target = _parse_command(
            "python scripts/transcribe.py ../inputs/voice.mp3 ../work/script.txt > ../work/words.json"
        )
        self.assertEqual(argv, [
            "python", "scripts/transcribe.py",
            "../inputs/voice.mp3", "../work/script.txt",
        ])
        self.assertEqual(target, "work/words.json")

    def test_accepts_outputs_target(self):
        argv, target = _parse_command("python scripts/render.py story.json > ../outputs/log.txt")
        self.assertEqual(argv[0], "python")
        self.assertEqual(target, "outputs/log.txt")

    def test_rejects_append_and_multiple_redirections(self):
        for command in (
            "python task.py >> ../work/out.txt",
            "python task.py > ../work/a.txt > ../work/b.txt",
            "python task.py 2> ../work/error.txt",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                _parse_command(command)

    def test_rejects_shell_operators_and_unsafe_targets(self):
        for command in (
            "python task.py | cat",
            "python task.py < ../inputs/source.txt",
            "python task.py; echo x",
            "python task.py > ../../outside.txt",
            "python task.py > ../skill/out.txt",
            "python task.py > ../work/.hidden",
            "python task.py > /tmp/out.txt",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                _parse_command(command)

    def test_manifest_stores_and_revalidates_stdout_target(self):
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stages": [{"title": "Transcribe"}],
            "commands": [{
                "command": "python scripts/transcribe.py > ../work/words.json",
                "category": "production_candidate",
                "stage_id": "stage_001",
            }],
        }
        preparation = prepare_execution(plan)
        self.assertTrue(preparation["execution_ready"])
        self.assertEqual(
            preparation["execution_manifest"][0]["stdout_path"],
            "work/words.json",
        )
        plan["execution_preparation"] = preparation
        self.assertTrue(validate_execution_manifest(plan)["ok"])
        plan["execution_preparation"]["execution_manifest"][0]["stdout_path"] = "outputs/forged.json"
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)

    def test_runner_writes_utf8_stdout_to_new_task_file(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "skill").mkdir()
            (workspace / "work").mkdir()
            with patch("engine.runtime.execution_runner.get_workspace", return_value=workspace):
                result = run_skill_command(
                    "a" * 32, ["python", "-c", "print('مرحبا')"],
                    cwd="skill", stdout_path="work/result.txt",
                )
            self.assertTrue(result["ok"])
            self.assertEqual((workspace / "work" / "result.txt").read_text(encoding="utf-8"), "مرحبا\n")

    def test_runner_refuses_existing_target_before_command_execution(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "skill").mkdir()
            (workspace / "work").mkdir()
            target = workspace / "work" / "existing.txt"
            target.write_text("keep", encoding="utf-8")
            marker = workspace / "work" / "should-not-exist.txt"
            with patch("engine.runtime.execution_runner.get_workspace", return_value=workspace):
                with self.assertRaises(ValueError):
                    run_skill_command(
                        "a" * 32,
                        ["python", "-c", f"open({str(marker)!r}, 'w').write('ran')"],
                        cwd="skill", stdout_path="work/existing.txt",
                    )
            self.assertEqual(target.read_text(encoding="utf-8"), "keep")
            self.assertFalse(marker.exists())

    def test_runner_stdout_file_is_readable_by_task_filesystem(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            (workspace / "skill").mkdir()
            (workspace / "work").mkdir()
            task_id = "b" * 32
            with (
                patch("engine.runtime.execution_runner.get_workspace", return_value=workspace),
                patch("tool.task_filesystem.get_workspace", return_value=workspace),
            ):
                result = run_skill_command(
                    task_id, ["python", "-c", "print('{\"words\":[\"hello\"]}')"],
                    cwd="skill", stdout_path="work/words.json",
                )
                self.assertTrue(result["ok"])
                saved = read_task_file(task_id, "work/words.json")
            self.assertEqual(saved["content"], "{\"words\":[\"hello\"]}\\n")
            self.assertTrue(saved["eof"])


if __name__ == "__main__":
    unittest.main()

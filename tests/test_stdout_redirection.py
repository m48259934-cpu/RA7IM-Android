import unittest

from engine.runtime.execution_engine import _parse_command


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
            "python task.py; echo x",
            "python task.py > ../../outside.txt",
            "python task.py > ../skill/out.txt",
            "python task.py > ../work/.hidden",
            "python task.py > /tmp/out.txt",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                _parse_command(command)


if __name__ == "__main__":
    unittest.main()

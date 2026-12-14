import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from assistant.server import Handler
from tool.registry import dispatch_tool


class TaskSkillFileReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.task_id = uuid.uuid4().hex
        (self.root / "skill").mkdir()

        self.handler = Handler.__new__(Handler)

        self.workspace_patch = patch(
            "engine.runtime.skill_workspace.get_workspace",
            return_value=str(self.root),
        )
        self.workspace_patch.start()
        self.addCleanup(self.workspace_patch.stop)
        self.addCleanup(self.temp.cleanup)

    def write(self, name, content):
        path = self.root / "skill" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def read(self, **kwargs):
        return self.handler.agent_read_task_skill_file(
            task_id=self.task_id, **kwargs
        )

    def test_reads_unicode_in_consecutive_chunks(self):
        content = "بداية المهارة 🌟\n" + ("تعليمات عربية مهمة\n" * 900)
        self.write("SKILL.md", content)

        first = self.read(path="SKILL.md", offset=0, limit=8000)
        self.assertEqual(first["content"], content[:8000])
        self.assertEqual(first["offset"], 0)
        self.assertEqual(first["next_offset"], 8000)
        self.assertEqual(first["total_chars"], len(content))
        self.assertFalse(first["eof"])

        second = self.read(
            path="SKILL.md",
            offset=first["next_offset"],
            limit=8000,
        )
        self.assertEqual(second["content"], content[8000:16000])
        self.assertEqual(second["offset"], 8000)

        final = self.read(
            path="SKILL.md",
            offset=second["next_offset"],
            limit=8000,
        )
        self.assertTrue(final["eof"])
        self.assertEqual(
            first["content"] + second["content"] + final["content"],
            content,
        )

    def test_exact_end_returns_eof(self):
        self.write("SKILL.md", "مرحبا")
        result = self.read(path="SKILL.md", offset=5, limit=10)
        self.assertEqual(result["content"], "")
        self.assertTrue(result["eof"])
        self.assertEqual(result["next_offset"], 5)

    def test_rejects_invalid_offsets_and_limits(self):
        self.write("SKILL.md", "content")

        for offset in (-1, True, 1.5, "1"):
            with self.subTest(offset=offset):
                with self.assertRaises(ValueError):
                    self.read(path="SKILL.md", offset=offset)

        for limit in (0, -1, 8001, True, 1.5, "10"):
            with self.subTest(limit=limit):
                with self.assertRaises(ValueError):
                    self.read(path="SKILL.md", limit=limit)

    def test_rejects_path_traversal_and_hidden_paths(self):
        self.write("SKILL.md", "safe")
        self.write("../outside.txt", "outside") if False else None

        for path in (
            "../outside.txt",
            "/etc/passwd",
            ".hidden",
            "folder/.secret",
            "folder/../SKILL.md",
        ):
            with self.subTest(path=path):
                with self.assertRaises((ValueError, OSError)):
                    self.read(path=path)

    def test_rejects_sensitive_files(self):
        for name in (
            ".env",
            ".env.local",
            "credentials.json",
            "secrets.json",
            "private.pem",
            "private.key",
            "private.p12",
        ):
            self.write(name, "sensitive")
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.read(path=name)

    def test_rejects_symlink_escape(self):
        outside = self.root / "outside.txt"
        outside.write_text("outside", encoding="utf-8")
        link = self.root / "skill" / "linked.txt"

        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks are unavailable in this environment")

        with self.assertRaises((ValueError, OSError)):
            self.read(path="linked.txt")

    def test_tool_dispatch_accepts_pagination_arguments(self):
        captured = {}

        def fake_reader(**kwargs):
            captured.update(kwargs)
            return {"ok": True}

        result = dispatch_tool(
            "read_task_skill_file",
            {"path": "SKILL.md", "offset": 8000, "limit": 4000},
            {"read_task_skill_file": fake_reader},
        )

        self.assertTrue(result["ok"])
        self.assertEqual(
            captured,
            {"path": "SKILL.md", "offset": 8000, "limit": 4000},
        )

    def test_tool_dispatch_rejects_unknown_arguments(self):
        with self.assertRaises(ValueError):
            dispatch_tool(
                "read_task_skill_file",
                {"path": "SKILL.md", "unknown": 1},
                {"read_task_skill_file": lambda **kwargs: {"ok": True}},
            )


if __name__ == "__main__":
    unittest.main()

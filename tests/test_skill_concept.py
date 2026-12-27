"""Regression tests for the on-demand skill concept (requirement 5.1)."""

import tempfile
import unittest
from pathlib import Path

from engine.runtime.skill_reader import read_skill


class SkillConceptTests(unittest.TestCase):
    def test_reader_opens_only_the_explicitly_requested_skill_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            requested = root / "requested-skill"
            unrelated = root / "unrelated-skill"
            requested.mkdir()
            unrelated.mkdir()
            (requested / "SKILL.md").write_text(
                "---\nname: requested-skill\ndescription: Requested only.\n---\n"
                "# Requested instructions\n",
                encoding="utf-8",
            )
            (unrelated / "SKILL.md").write_text(
                "# Must not enter the requested skill result\n",
                encoding="utf-8",
            )
            (unrelated / "private-reference.md").write_text(
                "Unrelated reference content",
                encoding="utf-8",
            )

            result = read_skill("requested-skill", root)

            self.assertTrue(result["ok"])
            self.assertEqual(result["skill_id"], "requested-skill")
            returned_paths = {item["path"] for item in result["files"]}
            self.assertEqual(returned_paths, {"SKILL.md"})
            self.assertNotIn("unrelated-skill", result["skill_md"])
            self.assertNotIn(
                "Unrelated reference content",
                "\n".join(item.get("content", "") for item in result["files"]),
            )

    def test_skill_files_are_read_as_data_and_never_executed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            skill = root / "safe-skill"
            skill.mkdir()
            sentinel = root / "must-not-exist"
            (skill / "SKILL.md").write_text(
                "---\nname: safe-skill\ndescription: Safe test.\n---\n",
                encoding="utf-8",
            )
            (skill / "scripts").mkdir()
            (skill / "scripts" / "probe.py").write_text(
                "from pathlib import Path\n"
                f"Path({str(sentinel)!r}).write_text('executed')\n",
                encoding="utf-8",
            )

            result = read_skill("safe-skill", root)

            self.assertTrue(result["ok"])
            self.assertFalse(result["executed_code"])
            self.assertFalse(sentinel.exists())
            # Progressive disclosure: reading instructions must not open scripts.
            self.assertEqual(
                [item["path"] for item in result["files"]],
                ["SKILL.md"],
            )
            self.assertNotIn("write_text", str(result["files"]))

    def test_reader_requires_an_explicit_valid_skill_identifier(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.assertFalse(read_skill("../outside", root)["ok"])
            self.assertFalse(read_skill("not-installed", root)["ok"])


if __name__ == "__main__":
    unittest.main()

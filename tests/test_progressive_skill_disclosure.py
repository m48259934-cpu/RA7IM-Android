"""Tests for progressive skill disclosure (requirement 5.3)."""
import tempfile
import unittest
from pathlib import Path

from engine.runtime.skill_reader import (
    list_skill_metadata, read_skill, read_skill_reference,
)


class ProgressiveDisclosureTests(unittest.TestCase):
    def make_skill(self, root):
        skill = root / "demo"
        (skill / "references").mkdir(parents=True)
        (skill / "scripts").mkdir()
        (skill / "assets").mkdir()
        (skill / "SKILL.md").write_text(
            "---\nname: demo\ndescription: Demonstration skill.\n---\n"
            "Read references/guide.md when needed.\n", encoding="utf-8"
        )
        (skill / "references" / "guide.md").write_text(
            "Reference details.", encoding="utf-8"
        )
        (skill / "scripts" / "run.py").write_text(
            "raise RuntimeError('must not be opened or executed')", encoding="utf-8"
        )
        (skill / "assets" / "template.txt").write_text(
            "static asset", encoding="utf-8"
        )
        return skill

    def test_discovery_returns_only_name_and_description(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_skill(root)
            result = list_skill_metadata(root)
            self.assertTrue(result["ok"])
            self.assertEqual(result["skills"], [{
                "skill_id": "demo", "name": "demo",
                "description": "Demonstration skill."
            }])
            self.assertTrue(result["metadata_only"])
            self.assertNotIn("SKILL.md", str(result))

    def test_discovery_reads_only_frontmatter_not_large_instruction_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "demo"
            skill.mkdir()
            (skill / "SKILL.md").write_text(
                "---\\nname: demo\\ndescription: Metadata only.\\n---\\n"
                + ("body " * 70000),
                encoding="utf-8",
            )
            result = list_skill_metadata(root)
            self.assertTrue(result["ok"])
            self.assertEqual(result["skills"][0]["description"], "Metadata only.")
            # Full instructions remain bounded and are loaded only after selection.
            self.assertFalse(read_skill("demo", root)["ok"])

    def test_instruction_read_does_not_load_references_scripts_or_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_skill(root)
            result = read_skill("demo", root)
            self.assertTrue(result["ok"])
            self.assertEqual([f["path"] for f in result["files"]], ["SKILL.md"])
            self.assertIn("Read references/guide.md", result["skill_md"])
            self.assertNotIn("Reference details.", str(result))
            self.assertNotIn("must not be opened", str(result))
            self.assertFalse(result["executed_code"])

    def test_reference_is_read_only_when_explicitly_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_skill(root)
            result = read_skill_reference("demo", "references/guide.md", root)
            self.assertTrue(result["ok"])
            self.assertEqual(result["content"], "Reference details.")
            self.assertEqual(result["disclosure_level"], "reference")

    def test_reference_rejects_traversal_and_non_reference_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_skill(root)
            for path in ("../SKILL.md", "references/../../outside",
                         "scripts/run.py", "/references/guide.md"):
                self.assertFalse(read_skill_reference("demo", path, root)["ok"])

    def test_reference_rejects_symlinks_binary_and_oversize_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = self.make_skill(root)
            outside = root / "outside.md"
            outside.write_text("outside", encoding="utf-8")
            (skill / "references" / "escape.md").symlink_to(outside)
            (skill / "references" / "binary.md").write_bytes(b"abc\x00def")
            (skill / "references" / "large.md").write_text(
                "x" * (256 * 1024 + 1), encoding="utf-8"
            )
            for path in ("references/escape.md", "references/binary.md",
                         "references/large.md"):
                self.assertFalse(read_skill_reference("demo", path, root)["ok"])


if __name__ == "__main__":
    unittest.main()

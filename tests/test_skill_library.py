"""Tests for the installed skill library and its activation warning."""
import tempfile
import unittest
from pathlib import Path

from assistant.skill_library import (
    approve_pending_skill, list_installed_skills, set_skill_enabled, stage_enabled_skill,
)


class SkillLibraryTests(unittest.TestCase):
    def make_pending(self, root, with_script=False):
        scan = "a" * 32
        folder = root / "pending" / scan / "sample-skill"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            "---\nname: sample-skill\ndescription: Sample skill for testing.\n---\n"
            "# Instructions\n", encoding="utf-8"
        )
        if with_script:
            (folder / "scripts").mkdir()
            (folder / "scripts" / "run").write_text("print('never run')", encoding="utf-8")
        return scan

    def test_approval_installs_safe_skill_and_enables_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root)
            installed = approve_pending_skill(scan, root / "pending", root / "skills")
            self.assertTrue(installed["enabled"])
            result = list_installed_skills(root / "skills")
            self.assertEqual(len(result["skills"]), 1)
            self.assertEqual(result["skills"][0]["source"], "رفع ZIP")

    def test_script_skill_stays_disabled_until_explicit_warning_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root, with_script=True)
            installed = approve_pending_skill(scan, root / "pending", root / "skills")
            self.assertTrue(installed["contains_scripts"])
            self.assertFalse(installed["enabled"])
            with self.assertRaises(PermissionError):
                set_skill_enabled("sample-skill", True, False, root / "skills")
            result = set_skill_enabled("sample-skill", True, True, root / "skills")
            self.assertTrue(result["enabled"])

    def test_enabled_skill_is_staged_as_a_request_scoped_read_only_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root)
            approve_pending_skill(scan, root / "pending", root / "skills")
            staged = stage_enabled_skill(
                "sample-skill", root / "pending-requests", root / "skills"
            )
            self.assertEqual(staged["skill_id"], "sample-skill")
            self.assertTrue((Path(staged["skill_root"]) / "SKILL.md").is_file())
            self.assertTrue(staged["data"]["ok"])
            self.assertFalse(staged["data"]["executed_code"])

    def test_disabled_script_skill_cannot_be_staged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root, with_script=True)
            approve_pending_skill(scan, root / "pending", root / "skills")
            with self.assertRaises(PermissionError):
                stage_enabled_skill(
                    "sample-skill", root / "pending-requests", root / "skills"
                )

    def test_disable_does_not_need_script_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root, with_script=True)
            approve_pending_skill(scan, root / "pending", root / "skills")
            result = set_skill_enabled("sample-skill", False, False, root / "skills")
            self.assertFalse(result["enabled"])


    def test_staging_rejects_nested_symlinks_in_an_already_enabled_skill(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scan = self.make_pending(root)
            approve_pending_skill(scan, root / "pending", root / "skills")
            skill_root = root / "skills" / "sample-skill"
            references = skill_root / "references"
            references.mkdir()
            external = root / "outside-secret.md"
            external.write_text("synthetic secret", encoding="utf-8")
            (references / "leak.md").symlink_to(external)

            with self.assertRaisesRegex(ValueError, "رابط رمزي"):
                stage_enabled_skill(
                    "sample-skill", root / "pending-requests", root / "skills"
                )

            pending_requests = root / "pending-requests"
            self.assertFalse(pending_requests.exists())
            self.assertEqual(external.read_text(encoding="utf-8"), "synthetic secret")


if __name__ == "__main__":
    unittest.main()

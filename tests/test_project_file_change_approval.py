import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tool import development


class ProjectFileChangeApprovalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.projects = self.root / "storage" / "projects"
        self.projects.mkdir(parents=True)
        self.file = self.projects / "notes.md"
        self.file.write_text("old content", encoding="utf-8")
        self.root_patch = patch.object(development, "ROOT", self.root)
        self.root_patch.start()

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_proposal_does_not_change_file_until_applied(self):
        proposal = development.propose_project_file_change(
            "notes.md", "new content", "Update the project notes"
        )
        self.assertEqual(proposal["status"], "awaiting_explicit_approval")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "old content")

        result = development.apply_engine_change(proposal["draft_id"])

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "applied")
        self.assertEqual(self.file.read_text(encoding="utf-8"), "new content")
        backup = (
            self.root / "storage" / "development_backups"
            / proposal["draft_id"] / "storage" / "projects" / "notes.md"
        )
        self.assertEqual(backup.read_text(encoding="utf-8"), "old content")

    def test_draft_preview_returns_exact_proposed_content(self):
        proposal = development.propose_project_file_change(
            "notes.md", "new\ncontent", "Update notes"
        )
        preview = development.read_engine_change_draft(proposal["draft_id"])
        self.assertTrue(preview["content_available"])
        self.assertEqual(preview["content"], "new\ncontent")
        self.assertEqual(preview["path"], "storage/projects/notes.md")

    def test_applied_draft_no_longer_exposes_proposed_content(self):
        proposal = development.propose_project_file_change(
            "notes.md", "new content", "Update notes"
        )
        development.apply_engine_change(proposal["draft_id"])
        preview = development.read_engine_change_draft(proposal["draft_id"])
        self.assertFalse(preview["content_available"])
        self.assertIsNone(preview["content"])

    def test_stale_file_is_not_overwritten(self):
        proposal = development.propose_project_file_change(
            "notes.md", "proposed content", "Change notes"
        )
        self.file.write_text("changed by user", encoding="utf-8")

        with self.assertRaisesRegex(RuntimeError, "تغير الملف"):
            development.apply_engine_change(proposal["draft_id"])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "changed by user")

    def test_path_traversal_and_sensitive_paths_are_rejected(self):
        for path in ("../outside.md", ".hidden.md", "credentials.json", "secret.pem"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    development.propose_project_file_change(path, "x", "reason")

    def test_symlinked_project_file_is_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text("outside", encoding="utf-8")
        link = self.projects / "linked.md"
        link.symlink_to(outside)
        with self.assertRaises(ValueError):
            development.propose_project_file_change("linked.md", "changed", "reason")

    def test_symlinked_projects_root_is_rejected(self):
        real = self.root / "storage" / "real-projects"
        self.projects.rename(real)
        self.projects.symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "رابط رمزي"):
            development.propose_project_file_change("notes.md", "changed", "reason")

    def test_concurrent_approvals_apply_a_draft_only_once(self):
        from concurrent.futures import ThreadPoolExecutor

        proposal = development.propose_project_file_change(
            "notes.md", "new content", "Update notes"
        )

        def apply():
            try:
                return development.apply_engine_change(proposal["draft_id"])["status"]
            except ValueError:
                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: apply(), range(2)))

        self.assertCountEqual(results, ["applied", "rejected"])
        self.assertEqual(self.file.read_text(encoding="utf-8"), "new content")

    def test_applied_proposal_cannot_be_applied_twice(self):
        proposal = development.propose_project_file_change(
            "notes.md", "new content", "Update notes"
        )
        development.apply_engine_change(proposal["draft_id"])
        with self.assertRaisesRegex(ValueError, "عولج سابقًا"):
            development.apply_engine_change(proposal["draft_id"])

    def test_proposal_can_only_target_an_existing_project_file(self):
        with self.assertRaises(FileNotFoundError):
            development.propose_project_file_change("new.md", "content", "reason")


if __name__ == "__main__":
    unittest.main()

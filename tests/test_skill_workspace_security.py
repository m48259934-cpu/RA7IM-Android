import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engine.runtime.skill_workspace import _copy_skill


class SkillWorkspaceSecurityTests(unittest.TestCase):

    def test_sensitive_and_hidden_files_are_not_copied(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            destination = root / "destination"
            source.mkdir()

            (source / "SKILL.md").write_text(
                "# Synthetic skill", encoding="utf-8"
            )
            (source / ".env").write_text(
                "SECRET=synthetic", encoding="utf-8"
            )
            (source / "credentials.json").write_text(
                '{"secret": "synthetic"}', encoding="utf-8"
            )
            (source / "private.pem").write_text(
                "synthetic-key", encoding="utf-8"
            )
            (source / ".hidden.txt").write_text(
                "hidden", encoding="utf-8"
            )
            (source / "asset.png").write_bytes(b"synthetic-image")

            result = _copy_skill(source, destination)

            self.assertTrue((destination / "SKILL.md").is_file())
            self.assertTrue((destination / "asset.png").is_file())
            self.assertFalse((destination / ".env").exists())
            self.assertFalse((destination / "credentials.json").exists())
            self.assertFalse((destination / "private.pem").exists())
            self.assertFalse((destination / ".hidden.txt").exists())
            self.assertEqual(result["files"], 2)

    def test_symlink_inside_skill_is_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            destination = root / "destination"
            source.mkdir()

            (source / "SKILL.md").write_text(
                "# Synthetic skill", encoding="utf-8"
            )
            external = root / "external.txt"
            external.write_text("synthetic", encoding="utf-8")
            (source / "linked.txt").symlink_to(external)

            with self.assertRaises(ValueError):
                _copy_skill(source, destination)


    def test_hidden_directory_is_not_copied(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            destination = root / "destination"
            source.mkdir()

            (source / "SKILL.md").write_text(
                "# Synthetic skill", encoding="utf-8"
            )
            hidden = source / ".private"
            hidden.mkdir()
            (hidden / "data.txt").write_text(
                "synthetic", encoding="utf-8"
            )

            _copy_skill(source, destination)

            self.assertFalse((destination / ".private").exists())
            self.assertTrue((destination / "SKILL.md").is_file())



    def test_skill_directory_symlink_is_rejected(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            pending = root / "pending"
            attachment_id = uuid.uuid4().hex
            pending_dir = pending / attachment_id
            pending_dir.mkdir(parents=True)
            external = root / "external"
            external.mkdir()
            (external / "SKILL.md").write_text("# Synthetic", encoding="utf-8")
            (pending_dir / "linked").symlink_to(external)

            with patch.object(sw, "PENDING_SKILLS", pending), \
                 patch.object(sw, "WORKSPACES", root / "workspaces"):
                with self.assertRaises(ValueError):
                    sw.prepare_workspace(
                        "linked", uuid.uuid4().hex,
                        skill_attachment_id=attachment_id,
                    )

    def test_installed_skill_source_is_rejected(self):
        from engine.runtime import skill_workspace as sw

        with self.assertRaises(ValueError):
            sw._resolve_skill_source("bundled-skill", None)


    def test_attached_skill_is_copied_without_installation(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            attachment_id = uuid.uuid4().hex
            skill_id = "synthetic-skill"
            source = root / "pending" / attachment_id / skill_id
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("# Synthetic", encoding="utf-8")

            with patch.object(sw, "ROOT", root):
                with patch.object(sw, "PENDING_SKILLS", root / "pending"):
                    with patch.object(sw, "WORKSPACES", root / "workspaces"):
                        result = sw.prepare_workspace(
                            skill_id,
                            uuid.uuid4().hex,
                            skill_attachment_id=attachment_id,
                        )
    
            copied = root / result["workspace"] / "skill" / "SKILL.md"
            self.assertTrue(copied.is_file())
            self.assertEqual(result["skill_source"], "attached")

    def test_resumed_workspace_receives_new_audio_attachments(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            attachment_id = uuid.uuid4().hex
            task_id = uuid.uuid4().hex
            skill_id = "synthetic-skill"
            pending = root / "pending"
            source = pending / attachment_id / skill_id
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("# Synthetic", encoding="utf-8")

            workspaces = root / "workspaces"
            workspace = workspaces / task_id
            (workspace / "skill").mkdir(parents=True)
            (workspace / "inputs").mkdir()
            (workspace / "skill" / "SKILL.md").write_text("# Synthetic", encoding="utf-8")

            audio_id = uuid.uuid4().hex
            audio_dir = root / "audio"
            audio_dir.mkdir()
            audio_file = audio_dir / (audio_id + ".mp3")
            audio_file.write_bytes(b"new-audio-input")

            with (
                patch.object(sw, "ROOT", root),
                patch.object(sw, "PENDING_SKILLS", pending),
                patch.object(sw, "WORKSPACES", workspaces),
                patch.object(sw, "AUDIO", audio_dir),
            ):
                result = sw.prepare_workspace(
                    skill_id,
                    task_id,
                    attachments=[{"type": "audio", "attachment_id": audio_id}],
                    skill_attachment_id=attachment_id,
                )

            copied = workspace / "inputs" / audio_file.name
            self.assertFalse(result["created"])
            self.assertTrue(copied.is_file())
            self.assertEqual(copied.read_bytes(), b"new-audio-input")
            self.assertEqual(result["attachments"][0]["path"], "inputs/" + audio_file.name)

    def test_attached_skill_rejects_mismatched_skill_id(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            attachment_id = uuid.uuid4().hex
            source = root / attachment_id / "actual-skill"
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("# Synthetic", encoding="utf-8")

            with patch.object(sw, "PENDING_SKILLS", root):
                with self.assertRaises(ValueError):
                    sw._resolve_skill_source("different-skill", attachment_id)

    def test_attached_skill_rejects_symlinked_skill_directory(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            pending = root / "pending"
            external = root / "external"
            external.mkdir()
            (external / "SKILL.md").write_text("# Synthetic", encoding="utf-8")

            attachment_id = uuid.uuid4().hex
            pending_dir = pending / attachment_id
            pending_dir.mkdir(parents=True)
            (pending_dir / "linked-skill").symlink_to(external)

            with patch.object(sw, "PENDING_SKILLS", pending):
                with self.assertRaises(ValueError):
                    sw._resolve_skill_source("linked-skill", attachment_id)

    def test_attached_skill_rejects_invalid_attachment_id(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw

        with TemporaryDirectory() as directory:
            with patch.object(sw, "PENDING_SKILLS", Path(directory) / "pending"):
                with self.assertRaises(ValueError):
                    sw._resolve_skill_source("synthetic", "not-a-uuid")

    def test_workspace_accepts_audio_image_and_document_inputs(self):
        from unittest.mock import patch
        from engine.runtime import skill_workspace as sw
        import uuid

        with TemporaryDirectory() as directory:
            root = Path(directory)
            skill_attachment_id = uuid.uuid4().hex
            task_id = uuid.uuid4().hex
            skill_id = "multi-input-skill"
            pending = root / "pending"
            source = pending / skill_attachment_id / skill_id
            source.mkdir(parents=True)
            (source / "SKILL.md").write_text("# Multi input", encoding="utf-8")

            audio_dir = root / "audio"
            image_dir = root / "images"
            files_dir = root / "files"
            for folder in (audio_dir, image_dir, files_dir):
                folder.mkdir()

            inputs = [
                ("audio", audio_dir, ".wav", b"audio-input"),
                ("image", image_dir, ".png", b"image-input"),
                ("file", files_dir, ".pdf", b"document-input"),
            ]
            attachments = []
            for kind, folder, extension, data in inputs:
                attachment_id = uuid.uuid4().hex
                (folder / (attachment_id + extension)).write_bytes(data)
                attachments.append({"type": kind, "attachment_id": attachment_id})

            workspaces = root / "workspaces"
            with (
                patch.object(sw, "ROOT", root),
                patch.object(sw, "PENDING_SKILLS", pending),
                patch.object(sw, "WORKSPACES", workspaces),
                patch.object(sw, "AUDIO", audio_dir),
                patch.object(sw, "IMAGES", image_dir),
                patch.object(sw, "FILES", files_dir),
            ):
                result = sw.prepare_workspace(
                    skill_id,
                    task_id,
                    attachments=attachments,
                    skill_attachment_id=skill_attachment_id,
                )

            workspace = root / result["workspace"]
            copied = result["attachments"]
            self.assertEqual({item["type"] for item in copied}, {"audio", "image", "file"})
            self.assertEqual(len(copied), 3)
            for item in copied:
                self.assertTrue((workspace / item["path"]).is_file())
                self.assertGreater(item["size"], 0)



if __name__ == "__main__":
    unittest.main()

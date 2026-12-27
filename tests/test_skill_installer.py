"""Tests for the ZIP layout and SKILL.md metadata contract (requirement 5.2)."""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from assistant.skill_installer import inspect_skill_zip, install_skill


def make_skill_zip(files, wrapper=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            archive_name = f"{wrapper}/{name}" if wrapper else name
            archive.writestr(archive_name, value)
    return buffer.getvalue()


VALID_SKILL = (
    "---\n"
    "name: document-helper\n"
    "description: Create and format Word documents when the user asks for a DOCX file.\n"
    "---\n"
    "# Document helper\n"
    "Follow the user's requested document format.\n"
)


class SkillInstallerStructureTests(unittest.TestCase):
    def test_accepts_root_skill_file_and_optional_directories(self):
        data = make_skill_zip({
            "SKILL.md": VALID_SKILL,
            "scripts/build.py": "print('not executed')\n",
            "references/guide.md": "# Reference\n",
            "assets/template.txt": "Template data\n",
        })

        inspected = inspect_skill_zip(data)

        self.assertEqual(inspected["skill_file"], "SKILL.md")
        self.assertEqual(inspected["metadata"]["name"], "document-helper")
        self.assertIn("scripts/build.py", inspected["files"])
        self.assertIn("references/guide.md", inspected["files"])
        self.assertIn("assets/template.txt", inspected["files"])

    def test_accepts_a_single_wrapper_directory(self):
        data = make_skill_zip({
            "SKILL.md": VALID_SKILL,
            "references/guide.md": "Reference text",
        }, wrapper="document-helper")

        with tempfile.TemporaryDirectory() as temporary:
            result = install_skill(data, temporary)
            installed = Path(temporary) / "document-helper"
            self.assertEqual(result["name"], "document-helper")
            self.assertTrue((installed / "SKILL.md").is_file())
            self.assertTrue((installed / "references" / "guide.md").is_file())
            self.assertFalse((installed / "document-helper").exists())

    def test_rejects_missing_description(self):
        data = make_skill_zip({
            "SKILL.md": "---\nname: document-helper\n---\n# Instructions\n"
        })
        with self.assertRaisesRegex(ValueError, "description"):
            inspect_skill_zip(data)

    def test_rejects_missing_name(self):
        data = make_skill_zip({
            "SKILL.md": "---\ndescription: A useful skill.\n---\n"
        })
        with self.assertRaisesRegex(ValueError, "name"):
            inspect_skill_zip(data)

    def test_rejects_invalid_skill_name(self):
        for name in ("Document-Helper", "-helper", "helper-", "two--words", "bad_name"):
            with self.subTest(name=name):
                data = make_skill_zip({
                    "SKILL.md": (
                        "---\n"
                        f"name: {name}\n"
                        "description: A valid description.\n"
                        "---\n"
                    )
                })
                with self.assertRaises(ValueError):
                    inspect_skill_zip(data)

    def test_rejects_description_over_limit(self):
        data = make_skill_zip({
            "SKILL.md": (
                "---\nname: document-helper\n"
                "description: " + ("x" * 1025) + "\n---\n"
            )
        })
        with self.assertRaisesRegex(ValueError, "1024"):
            inspect_skill_zip(data)

    def test_rejects_skill_file_nested_below_the_skill_root(self):
        data = make_skill_zip({
            "docs/SKILL.md": VALID_SKILL,
            "references/guide.md": "Reference",
        })
        with self.assertRaisesRegex(ValueError, "جذر"):
            inspect_skill_zip(data)

    def test_rejects_malformed_yaml_and_duplicate_metadata_keys(self):
        malformed = make_skill_zip({
            "SKILL.md": "---\nname: [unterminated\ndescription: broken\n---\n"
        })
        duplicate = make_skill_zip({
            "SKILL.md": (
                "---\nname: document-helper\nname: another-helper\n"
                "description: Duplicate key.\n---\n"
            )
        })
        for data in (malformed, duplicate):
            with self.subTest(data=data[:12]):
                with self.assertRaises(ValueError):
                    inspect_skill_zip(data)

    def test_rejects_path_traversal(self):
        data = make_skill_zip({
            "SKILL.md": VALID_SKILL,
            "../outside.txt": "escape",
        })
        with self.assertRaises(ValueError):
            inspect_skill_zip(data)

    def test_rejects_symbolic_link_entries(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            info = zipfile.ZipInfo("SKILL.md")
            info.create_system = 3
            info.external_attr = (0o120777 << 16)
            archive.writestr(info, VALID_SKILL)
        with self.assertRaisesRegex(ValueError, "رابط رمزي"):
            inspect_skill_zip(buffer.getvalue())

    def test_rejects_duplicate_file_paths(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("SKILL.md", VALID_SKILL)
            archive.writestr("SKILL.md", VALID_SKILL)
        with self.assertRaisesRegex(ValueError, "مكررة"):
            inspect_skill_zip(buffer.getvalue())

    def test_installer_never_executes_script_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            sentinel = Path(temporary) / "script-was-run"
            script = (
                "from pathlib import Path\n"
                f"Path({str(sentinel)!r}).write_text('executed')\n"
            )
            data = make_skill_zip({
                "SKILL.md": VALID_SKILL,
                "scripts/probe.py": script,
            })
            install_skill(data, temporary)
            self.assertFalse(sentinel.exists())


if __name__ == "__main__":
    unittest.main()

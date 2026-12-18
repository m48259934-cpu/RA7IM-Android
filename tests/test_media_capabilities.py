import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime import media_tools
from tool.registry import TOOL_SCHEMAS, dispatch_tool
from engine.runtime.capability_registry import (
    list_capabilities, get_capability, register_capability,
)


class MediaCapabilityTests(unittest.TestCase):
    def test_capability_catalog_exposes_general_media_operations(self):
        result = list_capabilities()
        ids = {item["id"] for item in result["capabilities"]}
        self.assertIn("media.discover", ids)
        self.assertIn("media.inspect", ids)
        self.assertIn("media.render", ids)
        self.assertFalse(result["skill_registration_allowed"])
        self.assertTrue(get_capability("media.render")["requires_approval"])
        self.assertEqual(get_capability("media.render")["tool"], "execute_skill_stage")

    def test_media_tools_are_registered_and_capability_tool_dispatches(self):
        names = {
            item["function"]["name"] for item in TOOL_SCHEMAS
        }
        self.assertTrue({
            "list_capabilities",
            "discover_media_capabilities",
            "inspect_media",
        }.issubset(names))
        result = dispatch_tool(
            "list_capabilities", {},
            extra_handlers={"list_capabilities": list_capabilities},
        )
        self.assertTrue(result["count"] >= 10)

    def test_skills_cannot_register_capabilities(self):
        with self.assertRaises(PermissionError):
            register_capability("untrusted.skill", {})

    def test_media_name_parser_extracts_encoder_and_filter_names(self):
        encoders = " V..... = Video\n V....D libx264 H.264 encoder\n A..... aac AAC encoder"
        filters = " ... = Generic\n T.C hflip V->V Flip horizontally"
        self.assertEqual(
            media_tools._parse_names(encoders, "encoder"),
            ["aac", "libx264"],
        )
        self.assertEqual(
            media_tools._parse_names(filters, "filter"),
            ["hflip"],
        )

    def test_discovery_is_read_only_when_media_tools_are_missing(self):
        with patch.object(media_tools.shutil, "which", return_value=None):
            result = media_tools.discover_media_capabilities()
        self.assertTrue(result["ok"])
        self.assertFalse(result["rendering_ready"])
        self.assertFalse(result["inspection_ready"])
        self.assertTrue(result["read_only"])
        self.assertFalse(result["installed_anything"])

    def test_workspace_media_path_is_resolved_inside_task(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "inputs").mkdir()
            media_file = root / "inputs" / "sample.mp4"
            media_file.write_bytes(b"media")
            with patch.object(media_tools, "get_workspace", return_value=root):
                resolved, size = media_tools._resolve_media_file(
                    "task", "inputs/sample.mp4"
                )
            self.assertEqual(resolved, media_file)
            self.assertEqual(size, 5)

    def test_workspace_media_path_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(media_tools, "get_workspace", return_value=root):
                with self.assertRaises(ValueError):
                    media_tools._resolve_media_file("task", "../outside.mp4")

    def test_workspace_media_path_rejects_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root.parent / (root.name + "-outside.mp4")
            outside.write_bytes(b"media")
            try:
                link = root / "linked.mp4"
                link.symlink_to(outside)
                with patch.object(media_tools, "get_workspace", return_value=root):
                    with self.assertRaises(ValueError):
                        media_tools._resolve_media_file("task", "linked.mp4")
            finally:
                outside.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()

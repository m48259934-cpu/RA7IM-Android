import unittest

from tool.agent import (
    _extract_skill_document_references,
    _read_skill_document_bundle,
)


class ReferencedSkillDocumentationTests(unittest.TestCase):

    def test_extracts_local_markdown_links_and_document_paths(self):
        content = (
            "[Guide](references/guide.md) "
            "[External](https://example.com/guide.md) "
            "![Image](assets/diagram.png) "
            "`references/extra.txt` "
            "[Anchor](#section)"
        )
        self.assertEqual(
            _extract_skill_document_references(content, "SKILL.md"),
            ["references/guide.md", "references/extra.txt"],
        )

    def test_extracts_referenced_structured_configuration_documents(self):
        content = (
            "[Config](references/config.yaml) "
            "[Manifest](docs/manifest.json) "
            "`docs/settings.toml`"
        )
        self.assertEqual(
            _extract_skill_document_references(content, "SKILL.md"),
            [
                "references/config.yaml",
                "docs/manifest.json",
                "docs/settings.toml",
            ],
        )

    def test_extracts_markdown_reference_style_links(self):
        content = (
            "[Workflow][workflow]\n"
            "[workflow]: <references/workflow.md> \"Workflow details\"\n"
        )
        self.assertEqual(
            _extract_skill_document_references(content, "SKILL.md"),
            ["references/workflow.md"],
        )

    def test_extracts_reference_definitions_with_plain_targets_and_indentation(self):
        content = (
            "   [setup]: references/setup.yaml \"Setup details\"\n"
            "[workflow]: docs/workflow.md\n"
        )
        self.assertEqual(
            _extract_skill_document_references(content, "SKILL.md"),
            ["references/setup.yaml", "docs/workflow.md"],
        )

    def test_resolves_nested_links_without_escaping_skill_root(self):
        content = "[Details](details.md) [Root](../overview.md) [Escape](../../outside.md)"
        self.assertEqual(
            _extract_skill_document_references(content, "references/guide.md"),
            ["references/details.md", "overview.md"],
        )

    def test_reads_referenced_documents_recursively_once(self):
        documents = {
            "SKILL.md": "# Skill\n[Guide](references/guide.md)\n",
            "references/guide.md": "# Guide\n[Details](details.md)\n",
            "references/details.md": "# Details\n[Back](../SKILL.md)\n",
        }
        calls = []

        def reader(skill_id, path, offset, limit):
            calls.append((skill_id, path, offset))
            content = documents.get(path)
            if content is None:
                return {"ok": False, "error": "missing"}
            chunk = content[offset:offset + limit]
            next_offset = offset + len(chunk)
            return {
                "ok": True,
                "path": path,
                "content": chunk,
                "offset": offset,
                "next_offset": next_offset,
                "total_chars": len(content),
                "eof": next_offset == len(content),
            }

        result = _read_skill_document_bundle(reader, "sample-skill")

        self.assertEqual(
            [item["path"] for item in result],
            ["SKILL.md", "references/guide.md", "references/details.md"],
        )
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(item["eof"] for item in result))

    def test_fails_closed_when_a_referenced_document_is_missing(self):
        def reader(skill_id, path, offset, limit):
            if path != "SKILL.md":
                return {"ok": False, "error": "missing"}
            content = "[Missing](references/missing.md)"
            return {
                "ok": True,
                "path": path,
                "content": content,
                "offset": 0,
                "next_offset": len(content),
                "total_chars": len(content),
                "eof": True,
            }

        with self.assertRaises(RuntimeError):
            _read_skill_document_bundle(reader, "sample-skill")


    def test_resolves_bare_example_json_relative_to_referencing_guide(self):
        self.assertEqual(
            _extract_skill_document_references(
                "Start from `example.json` before creating a new storyboard.",
                "references/how-it-was-built.md",
            ),
            ["references/example.json"],
        )


if __name__ == "__main__":
    unittest.main()

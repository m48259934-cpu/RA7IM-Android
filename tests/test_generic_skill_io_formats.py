import unittest

from engine.runtime.skill_analyzer import (
    INPUT_KEYS,
    _structured_document,
    _walk_named_values,
    analyze_skill_data,
)


def _analyze(files):
    return analyze_skill_data({
        "ok": True,
        "skill_id": "synthetic-multidomain-skill",
        "skill_md": "# Generic skill\nRead the attached documentation.",
        "files": [
            {
                "path": "SKILL.md",
                "kind": "text",
                "content": "# Generic skill\nRead the attached documentation.",
            },
            *files,
        ],
    })


class GenericSkillIOFormatTests(unittest.TestCase):
    def test_structured_json_document_and_key_walk(self):
        file = {
            "path": "automation.json",
            "kind": "text",
            "content": '{"task":{"inputs":[{"name":"repository URL","required":true}]}}',
        }
        document = _structured_document(file)
        self.assertIsInstance(document, dict)
        matches = list(_walk_named_values(document, INPUT_KEYS))
        self.assertTrue(matches, repr(document))
    def test_yaml_project_management_skill_extracts_io_and_workflow(self):
        result = _analyze([{
            "path": "workflow.yaml",
            "kind": "text",
            "content": (
                "inputs:\n"
                "  - name: project brief\n"
                "    description: Client goals and constraints\n"
                "    required: true\n"
                "  - name: stakeholder list\n"
                "    optional: true\n"
                "outputs:\n"
                "  - name: delivery plan\n"
                "    description: Milestones and owners\n"
                "stages:\n"
                "  - title: Analyze project scope\n"
                "  - title: Build delivery schedule\n"
            ),
        }])

        self.assertTrue(result["ok"])
        self.assertTrue(any("project brief" in item["value"] for item in result["inputs"]), repr(result))
        self.assertTrue(any(item.get("requirement") == "required" for item in result["inputs"]))
        self.assertTrue(any(item.get("requirement") == "optional" for item in result["inputs"]))
        self.assertTrue(any("delivery plan" in item["value"] for item in result["outputs"]))
        titles = [item["title"] for item in result["stages"]]
        self.assertIn("Analyze project scope", titles)
        self.assertIn("Build delivery schedule", titles)

    def test_toml_data_processing_skill_extracts_input_output_and_steps(self):
        result = _analyze([{
            "path": "skill.toml",
            "kind": "text",
            "content": (
                'inputs = ["raw_dataset.csv", "schema.json"]\n'
                'outputs = ["clean_dataset.parquet", "quality_report.html"]\n'
                '\n[[steps]]\n'
                'name = "Validate dataset schema"\n'
                'description = "Check columns and types"\n'
                '\n[[steps]]\n'
                'name = "Transform records"\n'
            ),
        }])

        self.assertTrue(any("raw_dataset.csv" in item["value"] for item in result["inputs"]), repr(result))
        self.assertTrue(any("clean_dataset.parquet" in item["value"] for item in result["outputs"]))
        titles = [item["title"] for item in result["stages"]]
        self.assertTrue(any("Validate dataset schema" in title for title in titles))
        self.assertTrue(any("Transform records" in title for title in titles))

    def test_json_software_automation_skill_extracts_structured_contract(self):
        result = _analyze([{
            "path": "automation.json",
            "kind": "text",
            "content": (
                '{'
                '"task": {'
                '  "inputs": [{"name":"repository URL","required":true}],'
                '  "outputs": [{"name":"release package","format":"zip"}],'
                '  "workflow": {'
                '    "steps": ['
                '      {"name":"Inspect repository"},'
                '      {"name":"Run validation suite"}'
                '    ]'
                '  }'
                '}'
                '}'
            ),
        }])

        self.assertTrue(any("repository URL" in item["value"] for item in result["inputs"]), repr(result))
        self.assertTrue(any("release package" in item["value"] for item in result["outputs"]))
        titles = [item["title"] for item in result["stages"]]
        self.assertTrue(any("Inspect repository" in title for title in titles))
        self.assertTrue(any("Run validation suite" in title for title in titles))

    def test_spanish_plain_text_sections_and_steps_are_recognized(self):
        result = _analyze([{
            "path": "instrucciones.txt",
            "kind": "text",
            "content": (
                "Entradas:\n"
                "- Brief del cliente\n"
                "Salidas:\n"
                "- Informe final\n"
                "Flujo de trabajo:\n"
                "1. Analizar requisitos\n"
                "2. Preparar informe\n"
            ),
        }])

        self.assertTrue(any("Brief del cliente" in item["value"] for item in result["inputs"]))
        self.assertTrue(any("Informe final" in item["value"] for item in result["outputs"]))
        self.assertTrue(any("Analizar requisitos" in item["title"] for item in result["stages"]))
        self.assertTrue(any("Preparar informe" in item["title"] for item in result["stages"]))

    def test_required_and_optional_input_headings_keep_requirement_status(self):
        result = _analyze([{
            "path": "requirements.md",
            "kind": "text",
            "content": (
                "# Required input\n"
                "- Repository URL\n"
                "# Optional inputs\n"
                "- Brand guidelines\n"
            ),
        }])

        requirements = {
            item["value"]: item.get("requirement")
            for item in result["inputs"]
        }
        self.assertEqual(requirements.get("Repository URL"), "required")
        self.assertEqual(requirements.get("Brand guidelines"), "optional")

    def test_french_rst_sections_and_numbered_steps_are_recognized(self):
        result = _analyze([{
            "path": "references/guide.rst",
            "kind": "text",
            "content": (
                "Entrées\n"
                "=======\n"
                "- brief du client\n"
                "Sorties\n"
                "=======\n"
                "- livrable final\n"
                "Flux de travail\n"
                "===============\n"
                "Étape 1: Analyser le brief\n"
                "Étape 2: Créer le livrable\n"
            ),
        }])

        self.assertTrue(any("brief du client" in item["value"] for item in result["inputs"]))
        self.assertTrue(any("livrable final" in item["value"] for item in result["outputs"]))
        self.assertTrue(any("Étape 1" in item["title"] for item in result["stages"]))
        self.assertTrue(any("Étape 2" in item["title"] for item in result["stages"]))

    def test_arabic_markdown_sections_and_steps_are_recognized(self):
        result = _analyze([{
            "path": "references/guide.md",
            "kind": "text",
            "content": (
                "المدخلات:\n"
                "- ملف البيانات\n"
                "المخرجات:\n"
                "- تقرير التحليل\n"
                "سير العمل:\n"
                "1. فحص البيانات\n"
                "2. إنشاء التقرير\n"
            ),
        }])

        self.assertTrue(any("ملف البيانات" in item["value"] for item in result["inputs"]))
        self.assertTrue(any("تقرير التحليل" in item["value"] for item in result["outputs"]))
        self.assertTrue(any("فحص البيانات" in item["title"] for item in result["stages"]))
        self.assertTrue(any("إنشاء التقرير" in item["title"] for item in result["stages"]))

    def test_invalid_structured_document_is_ignored_without_execution(self):
        result = _analyze([{
            "path": "workflow.yaml",
            "kind": "text",
            "content": "inputs: [unterminated\noutputs: !!python/object/apply:os.system ['id']",
        }])

        self.assertTrue(result["ok"])
        self.assertEqual(result["inputs"], [])
        self.assertEqual(result["outputs"], [])
        self.assertFalse(result["safety"]["code_executed"])


if __name__ == "__main__":
    unittest.main()

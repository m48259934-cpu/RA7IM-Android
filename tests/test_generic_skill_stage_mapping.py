import unittest

from engine.runtime.skill_analyzer import analyze_skill_data
from engine.runtime.stage_mapper import map_stage_io


class GenericSkillStageMappingTests(unittest.TestCase):
    def test_maps_domain_specific_dataset_terms_without_video_concepts(self):
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "data-processing-skill",
            "skill_md": "# Data workflow",
            "files": [{
                "path": "SKILL.md",
                "kind": "text",
                "content": (
                    "# Inputs\n"
                    "- dataset CSV\n"
                    "# Outputs\n"
                    "- cleaned dataset parquet\n"
                    "# Workflow\n"
                    "1. Analyze dataset records\n"
                    "2. Export cleaned dataset\n"
                ),
            }],
        })

        mapping = map_stage_io(analysis)
        self.assertTrue(mapping["ok"])
        self.assertEqual(mapping["statistics"]["mapped_inputs"], 1)
        self.assertEqual(mapping["statistics"]["mapped_outputs"], 1)
        input_evidence = mapping["input_mappings"][0]["matches"][0]["evidence"]
        self.assertIn("term:dataset", input_evidence["shared_concepts"])
        self.assertTrue(mapping["human_review_required"])
        self.assertFalse(mapping["execution_authorized"])

    def test_maps_spanish_document_workflow_actions(self):
        analysis = analyze_skill_data({
            "ok": True,
            "skill_id": "spanish-report-skill",
            "skill_md": "# Informe",
            "files": [{
                "path": "guide.txt",
                "kind": "text",
                "content": (
                    "Entradas:\n"
                    "- brief del cliente\n"
                    "Salidas:\n"
                    "- informe ejecutivo\n"
                    "Flujo de trabajo:\n"
                    "1. Analizar brief del cliente\n"
                    "2. Generar informe ejecutivo\n"
                ),
            }],
        })

        mapping = map_stage_io(analysis)
        self.assertEqual(mapping["statistics"]["mapped_inputs"], 1)
        self.assertEqual(mapping["statistics"]["mapped_outputs"], 1)

    def test_ambiguous_generic_words_do_not_create_automatic_mapping(self):
        analysis = {
            "ok": True,
            "inputs": [{"value": "file"}],
            "outputs": [{"value": "result"}],
            "stages": [{"title": "Prepare the workflow"}],
        }

        mapping = map_stage_io(analysis)
        self.assertEqual(mapping["statistics"]["mapped_inputs"], 0)
        self.assertEqual(mapping["statistics"]["mapped_outputs"], 0)


if __name__ == "__main__":
    unittest.main()

import unittest
from engine.runtime.execution_engine import validate_execution_manifest


def valid_plan():
    command = {
        "command": "python tools/render.py project.json",
        "category": "production_candidate",
        "stage_id": "stage_001",
    }
    manifest = {
        "order": 1,
        "command": command["command"],
        "argv": ["python", "tools/render.py", "project.json"],
        "stage_id": "stage_001",
        "category": "production_candidate",
        "cwd": "skill",
        "timeout": 300,
    }
    return {
        "commands": [command],
        "execution_preparation": {
            "stages": [{"stage_id": "stage_001", "title": "Render"}],
            "execution_manifest": [manifest],
        },
    }


class ApprovalManifestValidationTests(unittest.TestCase):
    def test_valid_reviewed_manifest_passes(self):
        self.assertTrue(validate_execution_manifest(valid_plan())["ok"])

    def test_tampered_command_is_rejected(self):
        plan = valid_plan()
        plan["execution_preparation"]["execution_manifest"][0]["command"] = "python evil.py"
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)

    def test_unreviewed_category_is_rejected(self):
        plan = valid_plan()
        plan["commands"][0]["category"] = "validation"
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)

    def test_unknown_stage_is_rejected(self):
        plan = valid_plan()
        plan["commands"][0]["stage_id"] = "stage_999"
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)

    def test_shell_syntax_is_rejected(self):
        plan = valid_plan()
        plan["commands"][0]["command"] = "python render.py; rm -rf x"
        plan["execution_preparation"]["execution_manifest"][0]["command"] = plan["commands"][0]["command"]
        plan["execution_preparation"]["execution_manifest"][0]["argv"] = ["python", "render.py;", "rm", "-rf", "x"]
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)

    def test_manifest_count_must_match_reviewed_commands(self):
        plan = valid_plan()
        plan["commands"].append(dict(plan["commands"][0]))
        with self.assertRaises(ValueError):
            validate_execution_manifest(plan)


if __name__ == "__main__":
    unittest.main()

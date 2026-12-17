import unittest

from engine.runtime.execution_engine import (
    prepare_execution,
    validate_execution_manifest,
)


class AgentOnlyPlanPreparationTests(unittest.TestCase):
    def test_empty_command_list_prepares_agent_actions_without_shell_execution(self):
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stages": [
                {"title": "Draft the requested document", "source": "stages/01.md"},
                {"title": "Review and finalize the document", "source": "stages/02.md"},
            ],
            "commands": [],
        }

        preparation = prepare_execution(plan)

        self.assertTrue(preparation["execution_ready"])
        self.assertFalse(preparation["commands_executable"])
        self.assertTrue(preparation["agent_actions_supported"])
        self.assertEqual(preparation["execution_manifest"], [])
        self.assertEqual(preparation["stage_count"], 2)

        plan["execution_preparation"] = preparation
        validation = validate_execution_manifest(plan)
        self.assertTrue(validation["ok"])
        self.assertEqual(validation["commands"], 0)
        self.assertTrue(validation["agent_actions_supported"])

    def test_nonempty_ineligible_command_list_is_not_misclassified_as_agent_only(self):
        plan = {
            "ok": True,
            "status": "ready_for_review",
            "stages": [{"title": "Install dependencies", "source": "stages/01.md"}],
            "commands": [{
                "command": "pip install example",
                "category": "setup",
                "stage_id": "stage_001",
            }],
        }

        preparation = prepare_execution(plan)

        self.assertFalse(preparation["execution_ready"])
        self.assertFalse(preparation["agent_actions_supported"])


if __name__ == "__main__":
    unittest.main()

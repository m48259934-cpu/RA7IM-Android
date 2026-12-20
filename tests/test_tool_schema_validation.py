import unittest

from tool.registry import validate_tool_arguments


class ToolSchemaValidationTests(unittest.TestCase):
    def test_rejects_wrong_top_level_type(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments("read_project_file", {"path": 42})

    def test_rejects_unknown_arguments_for_question_tool(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "ask_user_question",
                {"question": "ما اللغة؟", "unexpected": True},
            )

    def test_rejects_nested_wrong_type_and_oversized_options(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "ask_user_question",
                {"question": "اختر", "options": ["عربي", 12]},
            )
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "ask_user_question",
                {"question": "اختر", "options": [str(i) for i in range(9)]},
            )

    def test_rejects_invalid_enum_inside_attachment(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "assess_skill_for_task",
                {
                    "skill_id": "demo",
                    "attachments": [{"type": "video", "attachment_id": "abc"}],
                },
            )

    def test_accepts_audio_image_and_document_input_attachments(self):
        import uuid

        for attachment_type in ("audio", "image", "file"):
            result = validate_tool_arguments(
                "assess_skill_for_task",
                {
                    "skill_id": "demo",
                    "attachments": [{
                        "type": attachment_type,
                        "attachment_id": uuid.uuid4().hex,
                    }],
                },
            )
            self.assertEqual(result["attachments"][0]["type"], attachment_type)

    def test_enforces_numeric_minimum_and_maximum(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "read_task_skill_file",
                {"path": "SKILL.md", "offset": -1},
            )
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "read_task_skill_file",
                {"path": "SKILL.md", "limit": 8001},
            )
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "read_task_skill_file",
                {"path": "SKILL.md", "offset": True},
            )

    def test_task_skill_file_can_be_read_by_saved_task_id(self):
        result = validate_tool_arguments(
            "read_task_skill_file",
            {"task_id": "a" * 32, "path": "references/guide.md", "offset": 0},
        )
        self.assertEqual(result["task_id"], "a" * 32)
        self.assertEqual(result["path"], "references/guide.md")

    def test_execution_task_inspection_requires_a_full_task_id(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "get_execution_task",
                {"task_id": "short-id"},
            )
        result = validate_tool_arguments(
            "get_execution_task",
            {"task_id": "a" * 32},
        )
        self.assertEqual(result["task_id"], "a" * 32)

    def test_accepts_valid_nullable_and_nested_arguments(self):
        result = validate_tool_arguments(
            "assess_skill_for_task",
            {
                "skill_id": "demo",
                "available_inputs": ["voice.mp3"],
                "attachments": [{"type": "audio", "attachment_id": "a" * 32}],
            },
        )
        self.assertEqual(result["skill_id"], "demo")


    def test_accepts_verified_agent_stage_completion_arguments(self):
        result = validate_tool_arguments(
            "complete_agent_stage",
            {
                "task_id": "a" * 32,
                "stage_id": "stage_001",
                "summary": "Collected the user's required video settings.",
                "artifacts": ["work/script.txt"],
            },
        )
        self.assertEqual(result["stage_id"], "stage_001")
        self.assertEqual(result["artifacts"], ["work/script.txt"])

    def test_agent_stage_completion_rejects_unknown_arguments(self):
        with self.assertRaises(ValueError):
            validate_tool_arguments(
                "complete_agent_stage",
                {
                    "task_id": "a" * 32,
                    "stage_id": "stage_001",
                    "summary": "Done",
                    "run_shell": True,
                },
            )

if __name__ == "__main__":
    unittest.main()

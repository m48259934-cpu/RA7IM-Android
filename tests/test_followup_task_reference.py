import unittest

from assistant.server import _latest_followup_task_reference


TASK_ID = "a" * 32


class FollowupTaskReferenceTests(unittest.TestCase):
    def question(self, skill_id="ra7im.animation"):
        return {
            "role": "assistant",
            "content": (
                "سؤال توضيحي من Gemini: ما لغة الفيديو؟"
                "\nمرجع المهمة الحالي: task_id="
                + TASK_ID
                + "; skill_id="
                + skill_id
            ),
        }

    def test_reads_reference_from_direct_question_answer_turn(self):
        messages = [
            {"role": "user", "content": "أنشئ فيديو بهذه المهارة"},
            self.question(),
            {"role": "user", "content": "إجابة السؤال: اللغة\nالعربية"},
        ]
        self.assertEqual(
            _latest_followup_task_reference(messages),
            {"task_id": TASK_ID, "skill_id": "ra7im.animation"},
        )

    def test_preserves_reference_when_user_turn_expands_to_attachments(self):
        messages = [
            {"role": "user", "content": "أنشئ فيديو بهذه المهارة"},
            self.question(),
            {"role": "user", "content": "إجابة السؤال: اللغة\nالعربية"},
            {
                "role": "user",
                "content": "[مرفق إضافي: narration.mp3]",
                "attachment_type": "audio",
                "attachment_id": "b" * 32,
            },
        ]
        self.assertEqual(
            _latest_followup_task_reference(messages),
            {"task_id": TASK_ID, "skill_id": "ra7im.animation"},
        )

    def test_does_not_reuse_an_older_task_after_an_unrelated_assistant_turn(self):
        messages = [
            self.question(),
            {"role": "assistant", "content": "هل تريد مساعدة أخرى؟"},
            {"role": "user", "content": "نعم"},
        ]
        self.assertIsNone(_latest_followup_task_reference(messages))

    def test_requires_latest_message_to_be_from_user(self):
        self.assertIsNone(
            _latest_followup_task_reference([
                self.question(),
                {"role": "assistant", "content": "متابعة"},
            ])
        )


if __name__ == "__main__":
    unittest.main()

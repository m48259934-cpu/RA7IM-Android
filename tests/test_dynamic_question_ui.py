import unittest
from pathlib import Path


class DynamicQuestionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).parents[1]
        cls.source = (root / "ra7im-web/src/App.tsx").read_text(encoding="utf-8")
        cls.android_workflow = (root / ".github/workflows/android.yml").read_text(encoding="utf-8")

    def test_android_build_uses_the_react_ui_under_test(self):
        self.assertIn("npm run build", self.android_workflow)
        self.assertIn("cp -r ra7im-web/dist/. app/src/main/assets/web/", self.android_workflow)

    def test_question_sse_event_is_handled(self):
        self.assertIn("event.type === 'question' || event.type === 'requirement_question'", self.source)

    def test_question_task_reference_is_persisted_with_transcript_message(self):
        self.assertIn("question_task_id?: string", self.source)
        self.assertIn("question_skill_id?: string", self.source)
        self.assertIn("question_task_id: event.task_id", self.source)
        self.assertIn("question_skill_id: event.skill_id.trim()", self.source)

    def test_question_task_reference_is_forwarded_in_next_model_turn(self):
        self.assertIn("مرجع المهمة الحالي: task_id=", self.source)
        self.assertIn("m.question_task_id", self.source)
        self.assertIn("m.question_skill_id", self.source)

    def test_pending_question_and_options_are_saved_for_chat_restore(self):
        self.assertIn("is_question?: boolean", self.source)
        self.assertIn("question_text?: string", self.source)
        self.assertIn("question_options?: string[]", self.source)
        self.assertIn("is_question: true", self.source)
        self.assertIn("lastMessage?.is_question", self.source)
        self.assertIn("lastMessage.question_options", self.source)

    def test_task_reference_uses_a_real_line_break_for_server_recovery(self):
        self.assertIn("m.text + '\\nمرجع المهمة الحالي: task_id=", self.source)

    def test_answer_is_sent_as_a_new_user_turn(self):
        self.assertIn("function answerQuestion()", self.source)
        self.assertIn("send(value);", self.source)

    def test_question_options_are_rendered_as_controls(self):
        self.assertIn("question.options.map", self.source)
        self.assertIn("setAnswer(o)", self.source)

    def test_skill_zip_is_attached_to_chat_without_installing_or_running(self):
        self.assertIn("skill_attachment_id?: string", self.source)
        self.assertIn("skill_attachment_id: d.scan_id", self.source)
        self.assertIn("أُرفقت المهارة للمحادثة. لم يتم تثبيتها أو تشغيل كودها.", self.source)
        self.assertIn("...(m.skill_attachment_id ? {", self.source)
        self.assertIn("attachment_type: 'skill'", self.source)


if __name__ == "__main__":
    unittest.main()

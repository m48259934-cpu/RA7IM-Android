import unittest
from pathlib import Path


class DynamicQuestionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (Path(__file__).parents[1] / "app/src/main/assets/index.html").read_text(encoding="utf-8")

    def test_question_sse_event_is_handled(self):
        self.assertIn("event.type==='question'||event.type==='requirement_question'", self.source)

    def test_question_options_are_rendered_as_controls(self):
        self.assertIn("requirement-option", self.source)
        self.assertIn("renderRequirementQuestion", self.source)

    def test_answer_is_sent_as_normal_chat_message(self):
        self.assertIn("submitRequirementAnswer", self.source)
        self.assertIn("sendMessage();", self.source)

    def test_clarification_question_is_restored_as_assistant_context(self):
        self.assertIn("function toChatHistoryMessage(item)", self.source)
        self.assertIn("item?.type==='requirement_question'", self.source)
        self.assertIn("role:'assistant',content:'سؤال توضيحي من Gemini: '", self.source)
        self.assertIn(".map(toChatHistoryMessage)", self.source)

    def test_answer_and_question_are_sent_in_conversation_order(self):
        self.assertIn("prompt.value='إجابة السؤال: '+(item.question||'')+'\\n'+answer", self.source)
        self.assertIn("current.filter(x=>!['skill_review','execution_review'].includes(x.type))", self.source)

    def test_question_cards_are_not_sent_as_user_messages(self):
        self.assertNotIn("'requirement_question'].includes(x.type)", self.source)


    def test_task_reference_survives_question_and_answer_turn(self):
        self.assertIn("task_id:typeof event.task_id==='string'?event.task_id:null", self.source)
        self.assertIn("مرجع المهمة الحالي: task_id=", self.source)
        self.assertIn("skill_id='+String(item.skill_id||'')", self.source)


if __name__ == "__main__":
    unittest.main()

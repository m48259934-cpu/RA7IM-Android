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

    def test_question_cards_are_not_sent_as_chat_history_objects(self):
        self.assertIn("'requirement_question'].includes(x.type)", self.source)

if __name__ == "__main__":
    unittest.main()

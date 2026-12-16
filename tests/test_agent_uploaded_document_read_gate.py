import unittest
from unittest.mock import patch

from tool.agent import run_agent


class UploadedDocumentReadGateTests(unittest.TestCase):
    def make_call(self, call_id, offset):
        import json
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {
                    "name": "read_uploaded_document",
                    "arguments": json.dumps({
                        "attachment_id": "a" * 32,
                        "offset": offset,
                        "limit": 4,
                    }),
                },
            }],
        }

    def test_final_answer_is_blocked_until_every_document_chunk_reaches_eof(self):
        import json
        responses = [
            self.make_call("read-1", 0),
            {"role": "assistant", "content": "I have enough to answer."},
            self.make_call("read-2", 4),
            {"role": "assistant", "content": "تمت قراءة المستند كاملًا وتلخيصه."},
        ]
        offsets = []

        def reader(attachment_id, offset=0, limit=8000):
            offsets.append(offset)
            content = "abcd" if offset == 0 else "efgh"
            next_offset = offset + len(content)
            return {
                "ok": True,
                "attachment_id": attachment_id,
                "content": content,
                "offset": offset,
                "next_offset": next_offset,
                "total_chars": 8,
                "eof": next_offset == 8,
            }

        with patch("tool.agent._call_model_stream", side_effect=responses) as model:
            result = run_agent(
                endpoint="https://example.invalid",
                key="",
                model="test",
                messages=[
                    {"role": "system", "content": "test"},
                    {"role": "user", "content": "حلل الملف المرفق"},
                ],
                extra_handlers={"read_uploaded_document": reader},
                required_document_ids=["a" * 32],
            )

        self.assertEqual(result, "تمت قراءة المستند كاملًا وتلخيصه.")
        self.assertEqual(offsets, [0, 4])
        self.assertEqual(model.call_count, 4)
        # The premature answer is followed by an explicit instruction to continue reading.
        retry_prompt = model.call_args_list[2].args[3][-1]["content"]
        self.assertIn("حتى eof=true", retry_prompt)


    def test_rejects_out_of_order_document_chunks(self):
        responses = [
            self.make_call("read-bad", 4),
            self.make_call("read-1", 0),
            self.make_call("read-2", 4),
            {"role": "assistant", "content": "تمت القراءة بعد تصحيح التسلسل."},
        ]

        def reader(attachment_id, offset=0, limit=8000):
            content = "efgh" if offset == 4 else "abcd"
            next_offset = offset + len(content)
            return {
                "ok": True,
                "attachment_id": attachment_id,
                "content": content,
                "offset": 4 if offset == 4 and not getattr(reader, "bad_sent", False) else offset,
                "next_offset": next_offset,
                "total_chars": 8,
                "eof": next_offset == 8,
            }

        calls = {"count": 0}
        def reader_with_bad_first_chunk(attachment_id, offset=0, limit=8000):
            calls["count"] += 1
            if calls["count"] == 1:
                return {
                    "ok": True, "attachment_id": attachment_id,
                    "content": "efgh", "offset": 4, "next_offset": 8,
                    "total_chars": 8, "eof": True,
                }
            content = "abcd" if offset == 0 else "efgh"
            next_offset = offset + len(content)
            return {
                "ok": True, "attachment_id": attachment_id, "content": content,
                "offset": offset, "next_offset": next_offset,
                "total_chars": 8, "eof": next_offset == 8,
            }

        with patch("tool.agent._call_model_stream", side_effect=responses):
            result = run_agent(
                endpoint="https://example.invalid",
                key="",
                model="test",
                messages=[
                    {"role": "system", "content": "test"},
                    {"role": "user", "content": "اقرأ الملف"},
                ],
                extra_handlers={"read_uploaded_document": reader_with_bad_first_chunk},
                required_document_ids=["a" * 32],
            )

        self.assertEqual(result, "تمت القراءة بعد تصحيح التسلسل.")
        self.assertEqual(calls["count"], 3)


if __name__ == "__main__":
    unittest.main()

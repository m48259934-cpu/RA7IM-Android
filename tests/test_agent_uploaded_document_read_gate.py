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
        retry_history = model.call_args_list[2].args[3]
        self.assertTrue(any(
            "حتى eof=true" in str(item.get("content", ""))
            for item in retry_history if isinstance(item, dict)
        ))


    def test_combined_documents_cannot_exceed_request_read_limit(self):
        from tool.agent import _accept_required_document_chunk

        states = {
            "a" * 32: {"next_offset": 0, "total_chars": None, "eof": False},
            "b" * 32: {"next_offset": 0, "total_chars": None, "eof": False},
        }
        first = {
            "ok": True, "attachment_id": "a" * 32,
            "offset": 0, "next_offset": 4, "total_chars": 300000,
            "content": "abcd", "eof": False,
        }
        second = {
            "ok": True, "attachment_id": "b" * 32,
            "offset": 0, "next_offset": 4, "total_chars": 300000,
            "content": "efgh", "eof": False,
        }
        _accept_required_document_chunk(states, first)
        with self.assertRaisesRegex(ValueError, "Combined attached-document text"):
            _accept_required_document_chunk(states, second)
        self.assertEqual(states["a" * 32]["total_chars"], 300000)
        self.assertIsNone(states["b" * 32]["total_chars"])

    def test_rejects_out_of_order_document_chunks(self):
        responses = [
            self.make_call("read-bad", 4),
            self.make_call("read-1", 0),
            self.make_call("read-2", 4),
            {"role": "assistant", "content": "تمت القراءة بعد تصحيح التسلسل."},
        ]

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


    def test_direct_policy_still_reads_required_document_before_answering(self):
        import json

        read_call = {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": "read-required",
                "type": "function",
                "function": {
                    "name": "read_uploaded_document",
                    "arguments": json.dumps({
                        "attachment_id": "b" * 32,
                        "offset": 0,
                        "limit": 32,
                    }),
                },
            }],
        }
        responses = [
            {"role": "assistant", "content": "مرحبًا!"},
            read_call,
            {"role": "assistant", "content": "تمت قراءة المرفق كاملًا."},
        ]
        reads = []

        def reader(attachment_id, offset=0, limit=8000):
            reads.append((attachment_id, offset))
            return {
                "ok": True,
                "attachment_id": attachment_id,
                "content": "محتوى الملف",
                "offset": 0,
                "next_offset": len("محتوى الملف"),
                "total_chars": len("محتوى الملف"),
                "eof": True,
            }

        with patch("tool.agent._call_model_stream", side_effect=responses) as model:
            result = run_agent(
                endpoint="https://example.invalid",
                key="",
                model="test",
                messages=[
                    {"role": "system", "content": "test"},
                    {"role": "user", "content": "مرحبا"},
                ],
                extra_handlers={"read_uploaded_document": reader},
                required_document_ids=["b" * 32],
            )

        self.assertEqual(result, "تمت قراءة المرفق كاملًا.")
        self.assertEqual(reads, [("b" * 32, 0)])
        self.assertEqual(model.call_count, 3)
        first_history = model.call_args_list[0].args[3]
        self.assertTrue(any(
            item.get("role") == "system"
            and "الطلب بسيط" in item.get("content", "")
            for item in first_history
        ))

if __name__ == "__main__":
    unittest.main()

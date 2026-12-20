import json
import unittest
import uuid
from unittest.mock import patch

from assistant.server import Handler


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.data).encode("utf-8")


class AttachedSkillAssessmentTests(unittest.TestCase):
    def setUp(self):
        self.handler = Handler.__new__(Handler)

    def test_attached_skill_id_is_forwarded_to_task_creation(self):
        attachment_id = uuid.uuid4().hex
        task_id = uuid.uuid4().hex

        response_data = {
            "ok": True,
            "task": {
                "task_id": task_id,
                "state": "awaiting_approval",
            },
            "plan": {
                "status": "ready_for_review",
                "reasons": [],
                "stages": [],
                "commands": [],
                "assessment": {},
            },
        }

        attachment = {
            "id": attachment_id,
            "skill_id": "synthetic-skill",
            "name": "Synthetic skill",
        }

        with patch("assistant.server.urlopen",
                   return_value=FakeResponse(response_data)) as mocked:
            result = self.handler.agent_assess_skill_for_task(
                "synthetic-skill",
                available_inputs=["audio"],
                attachments=[],
                skill_attachment=attachment,
                task_id="a" * 32,
            )

        request = mocked.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))

        self.assertEqual(
            payload["skill_attachment_id"],
            attachment_id,
        )
        self.assertEqual(payload["skill_id"], "synthetic-skill")
        self.assertEqual(payload["available_inputs"], ["audio"])
        self.assertEqual(payload["task_id"], "a" * 32)
        self.assertEqual(result["task_card"]["task_id"], task_id)
        self.assertFalse(result["executed_skill_code"])
        self.assertFalse(result["installed_anything"])

    def test_forwards_image_and_document_inputs_to_task_creation(self):
        attachment_ids = {
            kind: uuid.uuid4().hex for kind in ("image", "file")
        }
        response_data = {
            "ok": True,
            "task": {"task_id": uuid.uuid4().hex, "state": "review_required"},
            "plan": {"status": "partially_ready", "reasons": []},
        }
        attachments = [
            {"type": kind, "attachment_id": attachment_id}
            for kind, attachment_id in attachment_ids.items()
        ]

        with patch(
            "assistant.server.urlopen",
            return_value=FakeResponse(response_data),
        ) as mocked:
            self.handler.agent_assess_skill_for_task(
                "synthetic-skill",
                attachments=attachments,
                skill_attachment={
                    "id": uuid.uuid4().hex,
                    "skill_id": "synthetic-skill",
                },
            )

        payload = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(payload["attachments"], attachments)

    def test_invalid_resume_task_id_is_rejected_before_http(self):
        with patch("assistant.server.urlopen") as mocked:
            with self.assertRaises(ValueError):
                self.handler.agent_assess_skill_for_task(
                    "synthetic-skill",
                    task_id="not-a-uuid",
                )
        mocked.assert_not_called()

    def test_invalid_attachment_id_is_rejected_before_http(self):
        attachment = {
            "id": "not-a-uuid",
            "skill_id": "synthetic-skill",
        }

        with patch("assistant.server.urlopen") as mocked:
            with self.assertRaises(ValueError):
                self.handler.agent_assess_skill_for_task(
                    "synthetic-skill",
                    skill_attachment=attachment,
                )

        mocked.assert_not_called()

    def test_attachment_skill_id_mismatch_is_rejected(self):
        attachment = {
            "id": uuid.uuid4().hex,
            "skill_id": "different-skill",
        }

        with patch("assistant.server.urlopen") as mocked:
            with self.assertRaises(ValueError):
                self.handler.agent_assess_skill_for_task(
                    "synthetic-skill",
                    skill_attachment=attachment,
                )

        mocked.assert_not_called()


if __name__ == "__main__":
    unittest.main()

import unittest

from assistant.server import (
    SYSTEM_PROMPT,
    _record_skill_source_read,
    _require_complete_skill_source_read,
    _require_complete_task_skill_read,
)


def chunk(offset, content, total, eof):
    return {
        "ok": True,
        "content": content,
        "offset": offset,
        "next_offset": offset + len(content),
        "total_chars": total,
        "eof": eof,
    }


class AgentSkillReadGateTests(unittest.TestCase):
    def test_prompt_documents_safe_repair_after_agent_stage_verification_failure(self):
        self.assertIn("فشل تحقق مرحلة agent-only", SYSTEM_PROMPT)
        self.assertIn("لا تعدّل manifest أو أوامر مرحلة تنفيذية", SYSTEM_PROMPT)
        self.assertIn("فشل تحققها", SYSTEM_PROMPT)

    def test_resume_tool_is_documented_in_the_agent_tool_inventory(self):
        self.assertIn(
            "- get_execution_task: قراءة حالة مهمة محفوظة وخطتها ومراحلها وسجل التنفيذ قبل استئنافها بعد الموافقة.",
            SYSTEM_PROMPT,
        )

    def test_stage_execution_requires_complete_current_turn_task_document(self):
        reads = {}
        _record_skill_source_read(
            reads, "task-123", "references/guide.md", 0,
            chunk(0, "first", 9, False),
        )
        with self.assertRaises(PermissionError):
            _require_complete_task_skill_read(
                reads, "task-123", "references/guide.md"
            )

        _record_skill_source_read(
            reads, "task-123", "references/guide.md", 5,
            chunk(5, "last", 9, True),
        )
        self.assertTrue(_require_complete_task_skill_read(
            reads, "task-123", "references/guide.md"
        ))

    def test_stage_document_read_for_another_task_does_not_unlock_execution(self):
        reads = {}
        _record_skill_source_read(
            reads, "task-other", "SKILL.md", 0,
            chunk(0, "complete", 8, True),
        )
        with self.assertRaises(PermissionError):
            _require_complete_task_skill_read(
                reads, "task-current", "SKILL.md"
            )

    def test_partial_skill_document_cannot_authorize_assessment(self):
        reads = {}
        _record_skill_source_read(
            reads, "demo-skill", "SKILL.md", 0,
            chunk(0, "1234", 10, False),
        )
        with self.assertRaises(PermissionError):
            _require_complete_skill_source_read(reads, "demo-skill")

    def test_contiguous_chunks_reaching_eof_authorize_assessment(self):
        reads = {}
        first = _record_skill_source_read(
            reads, "demo-skill", "SKILL.md", 0,
            chunk(0, "1234", 10, False),
        )
        self.assertFalse(first["complete"])
        last = _record_skill_source_read(
            reads, "demo-skill", "SKILL.md", 4,
            chunk(4, "567890", 10, True),
        )
        self.assertTrue(last["complete"])
        self.assertTrue(_require_complete_skill_source_read(reads, "demo-skill"))

    def test_out_of_order_chunk_is_rejected(self):
        reads = {}
        _record_skill_source_read(
            reads, "demo-skill", "SKILL.md", 0,
            chunk(0, "1234", 10, False),
        )
        with self.assertRaisesRegex(ValueError, "contiguous"):
            _record_skill_source_read(
                reads, "demo-skill", "SKILL.md", 8,
                chunk(8, "90", 10, True),
            )

    def test_different_skill_read_does_not_satisfy_gate(self):
        reads = {}
        _record_skill_source_read(
            reads, "other-skill", "SKILL.md", 0,
            chunk(0, "complete", 8, True),
        )
        with self.assertRaises(PermissionError):
            _require_complete_skill_source_read(reads, "demo-skill")

    def test_eof_flag_must_match_actual_document_end(self):
        reads = {}
        with self.assertRaisesRegex(ValueError, "EOF"):
            _record_skill_source_read(
                reads, "demo-skill", "SKILL.md", 0,
                chunk(0, "1234", 10, True),
            )

    def test_document_size_cannot_change_between_chunks(self):
        reads = {}
        _record_skill_source_read(
            reads, "demo-skill", "SKILL.md", 0,
            chunk(0, "1234", 10, False),
        )
        with self.assertRaisesRegex(ValueError, "changed"):
            _record_skill_source_read(
                reads, "demo-skill", "SKILL.md", 4,
                chunk(4, "567890", 11, True),
            )


if __name__ == "__main__":
    unittest.main()

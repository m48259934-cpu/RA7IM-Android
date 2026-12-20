import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from engine.runtime.execution_controller import ExecutionController


class ConversationTaskBindingTests(unittest.TestCase):
    def test_tasks_are_bound_to_their_own_conversations(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = ExecutionController(Path(directory) / "tasks.sqlite3")
            chat_a = uuid4().hex
            chat_b = uuid4().hex

            task_a = controller.create_task("skill-a", conversation_id=chat_a)
            task_b = controller.create_task("skill-a", conversation_id=chat_b)

            self.assertEqual(controller.get_task(task_a["task_id"])["conversation_id"], chat_a)
            self.assertEqual(controller.get_task(task_b["task_id"])["conversation_id"], chat_b)
            self.assertNotEqual(task_a["task_id"], task_b["task_id"])

    def test_unbound_legacy_task_can_be_bound_once_but_not_moved(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = ExecutionController(Path(directory) / "tasks.sqlite3")
            task = controller.create_task("legacy-skill")
            chat_a = uuid4().hex
            chat_b = uuid4().hex

            bound = controller.bind_task_to_conversation(task["task_id"], chat_a)
            self.assertEqual(bound["conversation_id"], chat_a)
            self.assertEqual(
                controller.bind_task_to_conversation(task["task_id"], chat_a)["conversation_id"],
                chat_a,
            )
            with self.assertRaises(PermissionError):
                controller.bind_task_to_conversation(task["task_id"], chat_b)

    def test_conversation_binding_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "tasks.sqlite3"
            conversation_id = uuid4().hex
            controller = ExecutionController(database)
            task = controller.create_task("persisted-skill", conversation_id=conversation_id)

            restored = ExecutionController(database)
            recovered = restored.get_task(task["task_id"])
            self.assertEqual(recovered["conversation_id"], conversation_id)
            self.assertEqual(recovered["events"][0]["event"], "task_created")

    def test_invalid_conversation_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            controller = ExecutionController(Path(directory) / "tasks.sqlite3")
            with self.assertRaises(ValueError):
                controller.create_task("skill", conversation_id="not-a-uuid")


if __name__ == "__main__":
    unittest.main()

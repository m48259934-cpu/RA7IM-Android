import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from engine.runtime.execution_controller import ExecutionController


class ExecutionControllerDatabaseTests(unittest.TestCase):
    def test_connection_is_closed_after_successful_context(self):
        controller = ExecutionController.__new__(ExecutionController)
        controller._db_path = Path(tempfile.gettempdir()) / "ra7im-db-close-test.sqlite3"
        connection = Mock()
        with patch("engine.runtime.execution_controller.sqlite3.connect", return_value=connection):
            with controller._connect():
                pass
        connection.close.assert_called_once_with()

    def test_connection_is_closed_after_exception(self):
        controller = ExecutionController.__new__(ExecutionController)
        controller._db_path = Path(tempfile.gettempdir()) / "ra7im-db-close-test.sqlite3"
        connection = Mock()
        with patch("engine.runtime.execution_controller.sqlite3.connect", return_value=connection):
            with self.assertRaisesRegex(RuntimeError, "operation failed"):
                with controller._connect():
                    raise RuntimeError("operation failed")
        connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()

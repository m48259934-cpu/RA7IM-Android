"""Regression tests for execution controller SQLite connection ownership."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine.runtime.execution_controller import ExecutionController


class ExecutionControllerConnectionTests(unittest.TestCase):
    def test_connections_close_after_initialize_restore_and_persist(self):
        original_connect = sqlite3.connect
        opened = []

        def tracked_connect(*args, **kwargs):
            connection = original_connect(*args, **kwargs)
            opened.append(connection)
            return connection

        with tempfile.TemporaryDirectory() as temporary:
            database = Path(temporary) / "execution.sqlite3"
            with patch(
                "engine.runtime.execution_controller.sqlite3.connect",
                side_effect=tracked_connect,
            ):
                controller = ExecutionController(database)
                controller.create_task("connection-regression")

        self.assertEqual(len(opened), 3)
        for connection in opened:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()

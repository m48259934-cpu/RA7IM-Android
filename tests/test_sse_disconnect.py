import unittest

from assistant.server import _write_sse_packet


class SseDisconnectTests(unittest.TestCase):
    def test_packet_writer_returns_false_when_client_pipe_is_broken(self):
        class BrokenWriter:
            def write(self, payload):
                raise BrokenPipeError("client disconnected")

            def flush(self):
                self.fail("flush must not run after a failed write")

        self.assertFalse(_write_sse_packet(BrokenWriter(), "data: done\\n\\n"))

    def test_packet_writer_flushes_and_returns_true_for_connected_client(self):
        class ConnectedWriter:
            def __init__(self):
                self.payload = None
                self.flushed = False

            def write(self, payload):
                self.payload = payload

            def flush(self):
                self.flushed = True

        writer = ConnectedWriter()
        self.assertTrue(_write_sse_packet(writer, "data: مرحبا\\n\\n"))
        self.assertEqual(writer.payload, "data: مرحبا\\n\\n".encode("utf-8"))
        self.assertTrue(writer.flushed)


if __name__ == "__main__":
    unittest.main()

import unittest

from assistant.server import parse_single_byte_range


class MediaByteRangeTests(unittest.TestCase):
    def test_full_range(self):
        self.assertEqual(parse_single_byte_range("bytes=0-99", 100), (0, 99))

    def test_open_ended_range(self):
        self.assertEqual(parse_single_byte_range("bytes=25-", 100), (25, 99))

    def test_suffix_range(self):
        self.assertEqual(parse_single_byte_range("bytes=-12", 100), (88, 99))

    def test_suffix_larger_than_file_returns_entire_file(self):
        self.assertEqual(parse_single_byte_range("bytes=-120", 100), (0, 99))

    def test_end_is_clamped_to_file_size(self):
        self.assertEqual(parse_single_byte_range("bytes=90-150", 100), (90, 99))

    def test_missing_range_returns_none(self):
        self.assertIsNone(parse_single_byte_range(None, 100))

    def test_invalid_and_unsatisfiable_ranges_are_rejected(self):
        for value in ("items=0-2", "bytes=-0", "bytes=100-", "bytes=20-10", "bytes=0-1,4-5", "bytes=-"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_single_byte_range(value, 100)

    def test_empty_file_cannot_have_a_range(self):
        with self.assertRaises(ValueError):
            parse_single_byte_range("bytes=0-", 0)


if __name__ == "__main__":
    unittest.main()

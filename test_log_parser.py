import unittest
from log_parser import parse_entry


class TestLogParser(unittest.TestCase):
    def test_combined_fields(self) -> None:
        parsed = parse_entry("Studied C pointers for 1h 20m, stuck on double pointers, tired")
        self.assertEqual(parsed.category, "coding")
        self.assertEqual(parsed.duration_min, 80)
        self.assertEqual(parsed.energy, 2)
        self.assertEqual(parsed.blocker, "double pointers")

    def test_empty_blocker_ignored(self) -> None:
        parsed = parse_entry("Built parser tests 30m, stuck on nothing, great energy")
        self.assertIsNone(parsed.blocker)
        self.assertEqual(parsed.energy, 5)


if __name__ == "__main__":
    unittest.main()

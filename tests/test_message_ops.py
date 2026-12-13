import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

from ui.main_window import question_before, truncate_history  # noqa: E402


class TruncateHistoryTests(unittest.TestCase):
    def test_removes_index_and_everything_after(self):
        history = [("user", "a"), ("assistant", "b"), ("user", "c")]

        removed = truncate_history(history, 1)

        self.assertEqual(removed, ("assistant", "b"))
        self.assertEqual(history, [("user", "a")])

    def test_removes_from_zero(self):
        history = [("user", "a"), ("assistant", "b")]

        truncate_history(history, 0)

        self.assertEqual(history, [])

    def test_out_of_range_is_a_no_op(self):
        history = [("user", "a")]

        self.assertIsNone(truncate_history(history, 5))
        self.assertIsNone(truncate_history(history, -1))
        self.assertEqual(history, [("user", "a")])


class QuestionBeforeTests(unittest.TestCase):
    def test_finds_nearest_user_message(self):
        history = [
            ("user", "q1"),
            ("assistant", "a1"),
            ("user", "q2"),
            ("assistant", "a2"),
        ]

        self.assertEqual(question_before(history, 3), ("q2", 2))
        self.assertEqual(question_before(history, 2), ("q2", 2))
        self.assertEqual(question_before(history, 1), ("q1", 0))

    def test_returns_none_without_user_message(self):
        self.assertEqual(question_before([("assistant", "a")], 0), (None, None))
        self.assertEqual(question_before([], 0), (None, None))


if __name__ == "__main__":
    unittest.main()

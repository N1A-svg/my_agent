import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

from ui.main_window import find_all_matches, session_matches  # noqa: E402
from ui.presets import PROMPT_PRESETS  # noqa: E402
from ui.widgets import pasted_image_path  # noqa: E402


class SessionMatchesTests(unittest.TestCase):
    def test_empty_keyword_matches_everything(self):
        self.assertTrue(session_matches("标题", [], ""))
        self.assertTrue(session_matches("标题", [], "   "))

    def test_matches_title_ignoring_case(self):
        self.assertTrue(session_matches("Python 笔记", [], "python"))

    def test_matches_message_content(self):
        messages = [("user", "帮我写周报"), ("assistant", "好的")]

        self.assertTrue(session_matches("新对话", messages, "周报"))
        self.assertTrue(session_matches("新对话", messages, "好的"))

    def test_does_not_match_unrelated(self):
        self.assertFalse(session_matches("标题", [("user", "无关内容")], "python"))


class PresetTests(unittest.TestCase):
    def test_presets_are_unique_single_line(self):
        labels = [label for label, _text in PROMPT_PRESETS]

        self.assertEqual(len(labels), len(set(labels)))
        self.assertGreaterEqual(len(labels), 5)

    def test_preset_text_is_usable_in_single_line_input(self):
        for label, text in PROMPT_PRESETS:
            self.assertTrue(label.strip())
            self.assertTrue(text.strip())
            self.assertNotIn("\n", text)


class FindMatchesTests(unittest.TestCase):
    def test_finds_all_matches_case_insensitively(self):
        self.assertEqual(
            find_all_matches("abc ABC abc", "abc"), [(0, 3), (4, 7), (8, 11)]
        )

    def test_empty_needle_returns_nothing(self):
        self.assertEqual(find_all_matches("abc", ""), [])

    def test_no_match(self):
        self.assertEqual(find_all_matches("abc", "zzz"), [])

    def test_works_on_chinese_text(self):
        self.assertEqual(find_all_matches("你好世界你好", "你好"), [(0, 2), (4, 6)])


class PastedImagePathTests(unittest.TestCase):
    def test_generates_png_in_given_directory(self):
        path = pasted_image_path(Path("C:/tmp/example"))

        self.assertEqual(path.suffix, ".png")
        self.assertEqual(path.parent, Path("C:/tmp/example"))

    def test_paths_are_unique(self):
        self.assertNotEqual(pasted_image_path(), pasted_image_path())


if __name__ == "__main__":
    unittest.main()

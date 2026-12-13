import unittest

from ui.main_window import shorten_paths


class ShortenPathsTests(unittest.TestCase):
    def test_keeps_last_two_segments(self):
        text = r"🔧 make_chart() → [图表] C:\Users\HP\AppData\Local\Temp\ds\chart_1.png"

        result = shorten_paths(text)

        self.assertIn(r"…\ds\chart_1.png", result)
        self.assertNotIn("Users", result)
        self.assertNotIn("HP", result)

    def test_short_path_untouched(self):
        text = r"C:\data\orders.csv"

        self.assertEqual(shorten_paths(text), text)

    def test_text_without_paths_untouched(self):
        text = "🔧 list_datasets({}) → 可查询的数据表：orders"

        self.assertEqual(shorten_paths(text), text)

    def test_multiple_paths(self):
        text = r"a C:\x\y\z\one.png b D:\p\q\two.csv"

        result = shorten_paths(text)

        self.assertIn(r"…\z\one.png", result)
        self.assertIn(r"…\q\two.csv", result)


if __name__ == "__main__":
    unittest.main()

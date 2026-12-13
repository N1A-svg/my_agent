import unittest

from ui.theme import DARK, LIGHT, PALETTES, build_stylesheet, current_theme


class PaletteTests(unittest.TestCase):
    def test_both_themes_define_the_same_keys(self):
        self.assertEqual(set(DARK), set(LIGHT))
        self.assertEqual(set(PALETTES), {"dark", "light"})

    def test_stylesheet_renders_for_both_themes(self):
        dark_qss = build_stylesheet(DARK)
        light_qss = build_stylesheet(LIGHT)

        self.assertIn(DARK["window"], dark_qss)
        self.assertIn(LIGHT["window"], light_qss)
        self.assertNotEqual(dark_qss, light_qss)

    def test_default_theme_is_dark(self):
        self.assertEqual(current_theme(), "dark")

    def test_light_text_is_dark_on_light_background(self):
        # 浅色主题的正文色必须足够深，避免白底浅字
        self.assertEqual(LIGHT["window"], "#f5f7fb")
        self.assertTrue(LIGHT["text"].startswith("#1") or LIGHT["text"].startswith("#2"))


if __name__ == "__main__":
    unittest.main()

import unittest

from ui.icon import (
    ICON_NAME,
    LIGHT_ICON_NAME,
    icon_file_name,
    icon_path,
)


class IconFileTests(unittest.TestCase):
    def test_dark_and_light_icons_exist(self):
        for name in (ICON_NAME, LIGHT_ICON_NAME):
            path = icon_path(name)
            self.assertTrue(path.is_file(), f"图标不存在：{path}")

    def test_ico_headers_are_valid(self):
        for name in (ICON_NAME, LIGHT_ICON_NAME):
            data = icon_path(name).read_bytes()
            self.assertEqual(data[:4], b"\x00\x00\x01\x00", name)
            self.assertGreater(len(data), 1024, name)

    def test_previews_are_256_square(self):
        from PIL import Image

        for name in ("icon.png", "icon-light.png"):
            png_path = icon_path(name)
            self.assertTrue(png_path.is_file(), f"预览图不存在：{png_path}")
            with Image.open(png_path) as image:
                self.assertEqual(image.size, (256, 256), name)
                self.assertEqual(image.mode, "RGBA", name)


class IconVariantTests(unittest.TestCase):
    def test_maps_scheme_to_file(self):
        self.assertEqual(icon_file_name(False), ICON_NAME)
        self.assertEqual(icon_file_name(True), LIGHT_ICON_NAME)


if __name__ == "__main__":
    unittest.main()

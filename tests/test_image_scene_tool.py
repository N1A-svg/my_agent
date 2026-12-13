import unittest
from pathlib import Path

from tests.tmp_utils import temp_dir
from tools import analyze_image_scene


class AnalyzeImageSceneTests(unittest.TestCase):
    def test_analyze_image_scene_without_api_key_returns_guidance(self):
        with temp_dir() as tmpdir:
            image_path = Path(tmpdir) / "sample.png"
            image_path.write_bytes(b"not-a-real-image")
            result = analyze_image_scene.invoke({"file_path": str(image_path)})
            self.assertIsInstance(result, str)
            self.assertTrue(len(result) > 0)


if __name__ == "__main__":
    unittest.main()

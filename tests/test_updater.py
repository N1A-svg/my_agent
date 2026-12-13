import os
import unittest
from unittest.mock import patch

from updater import get_update_info, update_manifest_url

ENV_NAME = "DEEPSEEK_ASSISTANT_UPDATE_MANIFEST_URL"


class UpdateManifestUrlTests(unittest.TestCase):
    def test_reads_environment_each_call(self):
        with patch.dict(os.environ, {ENV_NAME: "https://a.example.com/x.json"}):
            self.assertEqual(update_manifest_url(), "https://a.example.com/x.json")

            os.environ[ENV_NAME] = "https://b.example.com/y.json"
            self.assertEqual(update_manifest_url(), "https://b.example.com/y.json")

    def test_blank_value_is_empty(self):
        with patch.dict(os.environ, {ENV_NAME: "   "}):
            self.assertEqual(update_manifest_url(), "")

    def test_missing_url_means_no_update(self):
        with patch.dict(os.environ, {ENV_NAME: ""}):
            self.assertIsNone(get_update_info())

    def test_plain_http_is_rejected(self):
        with self.assertRaises(ValueError):
            get_update_info("http://example.com/manifest.json")


if __name__ == "__main__":
    unittest.main()

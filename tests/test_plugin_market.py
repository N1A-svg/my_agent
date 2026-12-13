import hashlib
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from plugin_market import (
    MarketError,
    MarketPlugin,
    download_plugin,
    fetch_catalog,
    install_plugin,
    market_status,
    parse_catalog,
    uninstall_plugin,
    validate_plugin_source,
)

VALID_INDEX = """
{
  "plugins": [
    {
      "id": "text_stats",
      "name": "文本统计",
      "version": "1.1.0",
      "description": "统计字符/词数",
      "author": "dsh",
      "url": "https://example.com/plugins/text_stats-1.1.0.py",
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    },
    {
      "id": "weather",
      "name": "天气",
      "version": "0.9",
      "url": "https://example.com/plugins/weather-0.9.py",
      "sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    }
  ]
}
"""


def make_plugin(**overrides) -> MarketPlugin:
    payload = b"print('hi')\n"
    values = dict(
        id="demo",
        name="示例",
        version="1.0.0",
        url="https://example.com/demo.py",
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    values.update(overrides)
    return MarketPlugin(**values)


class ParseCatalogTests(unittest.TestCase):
    def test_parses_valid_index(self):
        plugins = parse_catalog(VALID_INDEX)

        self.assertEqual([plugin.id for plugin in plugins], ["text_stats", "weather"])
        self.assertEqual(plugins[0].version, "1.1.0")
        self.assertEqual(plugins[0].file_name, "text_stats.py")

    def test_skips_invalid_entries(self):
        text = """
        {"plugins": [
          {"id": "../evil", "name": "x", "version": "1.0", "url": "https://a/b.py",
           "sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"},
          {"id": "ok", "name": "y", "version": "1.0", "url": "http://a/b.py",
           "sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"},
          {"id": "good", "name": "z", "version": "1.0", "url": "https://a/c.py",
           "sha256": "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"}
        ]}
        """
        plugins = parse_catalog(text)

        self.assertEqual([plugin.id for plugin in plugins], ["good"])

    def test_rejects_bad_json(self):
        with self.assertRaises(MarketError):
            parse_catalog("not json")

    def test_rejects_missing_plugins_array(self):
        with self.assertRaises(MarketError):
            parse_catalog('{"items": []}')

    def test_rejects_when_no_valid_entry(self):
        with self.assertRaises(MarketError):
            parse_catalog('{"plugins": [{"id": "BAD ID"}]}')


class ValidateSourceTests(unittest.TestCase):
    def test_https_and_localhost_allowed(self):
        self.assertEqual(validate_plugin_source("https://a/b.py"), "https://a/b.py")
        self.assertEqual(
            validate_plugin_source("http://localhost:8000/b.py"),
            "http://localhost:8000/b.py",
        )

    def test_plain_http_and_other_schemes_rejected(self):
        for url in ("http://example.com/b.py", "file:///etc/passwd", ""):
            with self.subTest(url=url):
                with self.assertRaises(MarketError):
                    validate_plugin_source(url)


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-market-{uuid.uuid4().hex}"
        self.plugin_dir = self.root / "plugins"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_installs_verified_payload(self):
        payload = b"print('hi')\n"
        plugin = make_plugin(sha256=hashlib.sha256(payload).hexdigest())

        path = install_plugin(plugin, self.plugin_dir, downloader=lambda _p: payload)

        self.assertEqual(path.read_bytes(), payload)
        self.assertEqual(path.name, "demo.py")
        self.assertTrue(path.is_file())

    def test_uninstall_removes_file(self):
        payload = b"x = 1\n"
        plugin = make_plugin(sha256=hashlib.sha256(payload).hexdigest())
        install_plugin(plugin, self.plugin_dir, downloader=lambda _p: payload)

        self.assertTrue(uninstall_plugin("demo", self.plugin_dir))
        self.assertFalse(uninstall_plugin("demo", self.plugin_dir))

    def test_rejects_unsafe_id(self):
        plugin = make_plugin(id="../evil")

        with self.assertRaises(MarketError):
            install_plugin(plugin, self.plugin_dir, downloader=lambda _p: b"x")

    def test_download_checks_digest(self):
        payload = b"payload"
        plugin = make_plugin(sha256=hashlib.sha256(b"other").hexdigest())

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                return payload

        with self.assertRaises(MarketError):
            download_plugin(plugin, opener=lambda *_a, **_k: FakeResponse())


class FetchCatalogTests(unittest.TestCase):
    def test_fetches_and_parses(self):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                return VALID_INDEX.encode("utf-8")

        plugins = fetch_catalog(
            "https://example.com/index.json", opener=lambda *_a, **_k: FakeResponse()
        )

        self.assertEqual(len(plugins), 2)

    def test_rejects_insecure_market_url(self):
        with self.assertRaises(MarketError):
            fetch_catalog("http://example.com/index.json")


class MarketStatusTests(unittest.TestCase):
    def test_not_installed(self):
        self.assertEqual(market_status(make_plugin(), None), "未安装")

    def test_installed_same_version(self):
        self.assertEqual(market_status(make_plugin(), "1.0.0"), "已安装 v1.0.0")

    def test_update_available(self):
        plugin = make_plugin(version="1.2.0")
        self.assertIn("可更新", market_status(plugin, "1.0.0"))

    def test_min_app_version(self):
        self.assertTrue(make_plugin(min_app_version="999.0").requires_newer_app())
        self.assertFalse(make_plugin(min_app_version="1.0.0").requires_newer_app())


if __name__ == "__main__":
    unittest.main()

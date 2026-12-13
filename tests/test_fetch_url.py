import unittest

from tools import fetch_url, html_to_text, validated_url


class ValidatedUrlTests(unittest.TestCase):
    def test_accepts_http_and_https(self):
        self.assertEqual(
            validated_url("https://example.com/a"), "https://example.com/a"
        )
        self.assertEqual(validated_url("  http://example.com  "), "http://example.com")

    def test_rejects_other_schemes(self):
        for url in (
            "file:///C:/Windows/win.ini",
            "ftp://example.com/file",
            "javascript:alert(1)",
            "",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    validated_url(url)

    def test_rejects_missing_host(self):
        with self.assertRaises(ValueError):
            validated_url("https:///just-a-path")


class HtmlToTextTests(unittest.TestCase):
    def test_strips_script_and_style(self):
        text = html_to_text(
            "<html><head><style>.x{color:red}</style></head>"
            "<body><script>bad()</script><p>正文内容</p></body></html>"
        )

        self.assertIn("正文内容", text)
        self.assertNotIn("bad()", text)
        self.assertNotIn("color:red", text)

    def test_decodes_entities_and_collapses_spaces(self):
        text = html_to_text("<p>A&amp;B</p><p>多   空格</p>")

        self.assertIn("A&B", text)
        self.assertIn("多 空格", text)

    def test_empty_markup(self):
        self.assertEqual(html_to_text(""), "")

    def test_blocks_become_newlines(self):
        text = html_to_text("<div>第一段</div><div>第二段</div>")

        self.assertIn("第一段", text)
        self.assertIn("第二段", text)
        self.assertNotIn("第一段第二段", text)


class FetchUrlToolTests(unittest.TestCase):
    def test_rejects_non_http_scheme(self):
        result = fetch_url.invoke({"url": "file:///etc/passwd"})

        self.assertIn("只支持 http/https", result)

    def test_rejects_missing_host(self):
        result = fetch_url.invoke({"url": "https://"})

        self.assertIn("无法读取链接", result)


if __name__ == "__main__":
    unittest.main()

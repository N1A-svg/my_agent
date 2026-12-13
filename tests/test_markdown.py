import unittest

from ui.markdown import render_inline, render_markdown


class MarkdownTests(unittest.TestCase):
    def test_paragraph_and_bold(self):
        html_text = render_markdown("这是**重点**内容")

        self.assertIn("<p>", html_text)
        self.assertIn("<b>重点</b>", html_text)

    def test_inline_code_keeps_asterisks(self):
        html_text = render_markdown("用 `**not bold**` 表示")

        self.assertIn("<code", html_text)
        self.assertIn("**not bold**", html_text)
        self.assertNotIn("<b>not bold</b>", html_text)

    def test_code_fence_escapes_html(self):
        html_text = render_markdown("```python\nprint('<script>')\n```")

        self.assertIn("<pre", html_text)
        self.assertIn("&lt;script&gt;", html_text)
        self.assertNotIn("<script>", html_text)

    def test_table(self):
        html_text = render_markdown("| 名称 | 数量 |\n| --- | --- |\n| 苹果 | 3 |")

        self.assertIn("<table", html_text)
        self.assertIn("<th", html_text)
        self.assertIn("苹果", html_text)
        self.assertIn("<td", html_text)

    def test_lists(self):
        self.assertIn("<ul", render_markdown("- 一\n- 二"))
        self.assertIn("<ol", render_markdown("1. 一\n2. 二"))

    def test_heading_and_rule(self):
        html_text = render_markdown("## 标题\n\n---")

        self.assertIn("<h2>标题</h2>", html_text)
        self.assertIn("<hr>", html_text)

    def test_raw_html_is_escaped(self):
        html_text = render_markdown("<img src=x onerror=alert(1)>")

        self.assertNotIn("<img", html_text)
        self.assertIn("&lt;img", html_text)

    def test_links(self):
        html_text = render_markdown("见 [文档](https://example.com/a)")

        self.assertIn("<a href='https://example.com/a'>文档</a>", html_text)

    def test_blockquote(self):
        html_text = render_markdown("> 引用一句")

        self.assertIn("<blockquote", html_text)
        self.assertIn("引用一句", html_text)

    def test_empty_input(self):
        self.assertEqual(render_markdown(""), "")
        self.assertEqual(render_markdown("   \n  "), "")

    def test_inline_plain_text(self):
        self.assertEqual(render_inline("普通文字"), "普通文字")


if __name__ == "__main__":
    unittest.main()

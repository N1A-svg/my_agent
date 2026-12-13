import shutil
import tempfile
import unittest
import uuid
from datetime import datetime
from pathlib import Path

from ui.export import (
    conversation_markdown,
    default_filename,
    write_docx,
    write_markdown,
)

MESSAGES = [
    ("user", "帮我总结一下"),
    ("tool", "🔧 count_text_stats({'text': 'abc'}) → 字符数：3"),
    ("assistant", "## 结论\n\n- 要点一\n\n```\ncode\n```"),
]


class DefaultFilenameTests(unittest.TestCase):
    def test_replaces_invalid_characters(self):
        original = 'a/b:c*?"<>|'
        cleaned = default_filename(original)

        for char in '/\\:*?"<>|':
            self.assertNotIn(char, cleaned)
        self.assertEqual(len(cleaned), len(original))

    def test_blank_title_gets_fallback(self):
        self.assertEqual(default_filename("   "), "对话")
        self.assertEqual(default_filename(""), "对话")


class MarkdownExportTests(unittest.TestCase):
    def test_contains_sections_meta_and_tool_line(self):
        text = conversation_markdown(
            "标题", MESSAGES, "DeepSeek", exported_at=datetime(2026, 10, 26, 22, 0)
        )

        self.assertIn("# 标题", text)
        self.assertIn("## 我", text)
        self.assertIn("## 助手", text)
        self.assertIn("> 导出时间：2026-10-26 22:00", text)
        self.assertIn("> 模型：DeepSeek", text)
        self.assertIn("> 🔧 count_text_stats", text)
        self.assertIn("要点一", text)

    def test_write_markdown_round_trip(self):
        root = Path(tempfile.gettempdir()) / f"dsh-export-{uuid.uuid4().hex}"
        root.mkdir(parents=True)
        try:
            target = root / "chat.md"
            write_markdown(target, conversation_markdown("标题", MESSAGES))
            self.assertIn("# 标题", target.read_text(encoding="utf-8"))
        finally:
            shutil.rmtree(root, ignore_errors=True)


class DocxExportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-docx-{uuid.uuid4().hex}"
        self.root.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_writes_readable_document(self):
        from docx import Document

        target = self.root / "chat.docx"
        write_docx(target, "标题", MESSAGES, "DeepSeek")

        document = Document(str(target))
        paragraphs = [paragraph.text for paragraph in document.paragraphs]

        self.assertIn("标题", paragraphs)
        self.assertTrue(any("导出时间" in text for text in paragraphs))
        self.assertIn("我", paragraphs)
        self.assertIn("助手", paragraphs)
        self.assertTrue(any("要点一" in text for text in paragraphs))
        self.assertTrue(any("count_text_stats" in text for text in paragraphs))


if __name__ == "__main__":
    unittest.main()

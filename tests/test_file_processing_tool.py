import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from file_processing import SUPPORTED_EXTENSIONS, extract_file_text
from tests.tmp_utils import temp_dir
from tools import process_file_or_image


class ProcessFileOrImageTests(unittest.TestCase):
    def test_process_file_or_image_reads_text_file(self):
        with temp_dir() as tmpdir:
            file_path = Path(tmpdir) / "example.txt"
            file_path.write_text("hello\nworld", encoding="utf-8")
            result = process_file_or_image.invoke({"file_path": str(file_path)})
            self.assertIn("hello", result)
            self.assertIn("world", result)

    def test_extract_file_text_reads_pdf_pages(self):
        with temp_dir() as tmpdir:
            file_path = Path(tmpdir) / "report.pdf"
            file_path.write_bytes(b"pdf placeholder")
            pages = [
                SimpleNamespace(extract_text=lambda: "first page"),
                SimpleNamespace(extract_text=lambda: "second page"),
            ]

            with patch.dict(
                "sys.modules",
                {"pypdf": SimpleNamespace(PdfReader=lambda _path: SimpleNamespace(pages=pages))},
            ):
                result = extract_file_text(file_path)

            self.assertIn(".pdf", SUPPORTED_EXTENSIONS)
            self.assertEqual(result, "first page\nsecond page")


if __name__ == "__main__":
    unittest.main()

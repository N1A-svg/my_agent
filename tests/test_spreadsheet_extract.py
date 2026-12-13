import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

import file_processing
from file_processing import extract_file_text

TRUNCATED_MARKER = "[文件内容超出长度限制，已截断]"
HEADING_LENGTH = len("工作表：S")  # 内层预算扣掉表头后再算行


class SpreadsheetExtractionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-sheet-{uuid.uuid4().hex}"
        self.root.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def make_sheet(self, title, rows, name="book.xlsx"):
        path = self.root / name
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = title
        for row in rows:
            sheet.append(row)
        workbook.save(path)
        workbook.close()
        return path

    def extract_inner(self, path, chars):
        """只跑表格抽取本身，避开 extract_file_text 的外层截断。"""
        with patch.object(file_processing, "MAX_EXTRACTED_CHARS", chars):
            return file_processing._extract_spreadsheet(path)

    def test_short_sheet_has_no_truncation_marker(self):
        path = self.make_sheet("S", [["a"], ["b"]])

        with patch.object(file_processing, "MAX_EXTRACTED_CHARS", 1000):
            text = extract_file_text(path)

        self.assertIn("a", text)
        self.assertIn("b", text)
        self.assertNotIn(TRUNCATED_MARKER, text)

    def test_exact_fit_does_not_count_as_truncated(self):
        path = self.make_sheet("S", [["abc"]])
        budget = HEADING_LENGTH + len("abc")  # 表头 + 一行恰好用光

        text = self.extract_inner(path, budget)

        self.assertIn("abc", text)
        self.assertNotIn(TRUNCATED_MARKER, text)

    def test_overflow_marks_truncated_and_cuts_row(self):
        path = self.make_sheet("S", [["abcdefghij"]])
        budget = HEADING_LENGTH + 3

        text = self.extract_inner(path, budget)

        self.assertIn(TRUNCATED_MARKER, text)
        self.assertIn("abc", text)
        self.assertNotIn("abcdefghij", text)

    def test_later_rows_are_dropped_when_budget_runs_out(self):
        path = self.make_sheet("S", [["abc"], ["def"]])
        budget = HEADING_LENGTH + 3

        text = self.extract_inner(path, budget)

        self.assertIn("abc", text)
        self.assertNotIn("def", text)
        self.assertIn(TRUNCATED_MARKER, text)


if __name__ == "__main__":
    unittest.main()

import shutil
import tempfile
import unittest
import uuid
from pathlib import Path

from error_log import MAX_LOG_BYTES, record_error


class RecordErrorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir()) / f"dsh-log-{uuid.uuid4().hex}"
        self.root.mkdir(parents=True)
        self.path = self.root / "error.log"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    @staticmethod
    def _raise_error(message):
        def boom():
            raise RuntimeError(message)

        try:
            boom()
        except RuntimeError as error:
            return error

    def test_writes_context_type_and_traceback(self):
        written = record_error("model=DeepSeek", self._raise_error("炸了"), self.path)

        self.assertEqual(written, self.path)
        content = self.path.read_text(encoding="utf-8")
        self.assertIn("model=DeepSeek", content)
        self.assertIn("RuntimeError", content)
        self.assertIn("炸了", content)
        self.assertIn("Traceback", content)
        self.assertIn("boom", content)

    def test_appends_instead_of_overwriting(self):
        record_error("first", ValueError("a"), self.path)
        record_error("second", ValueError("b"), self.path)

        content = self.path.read_text(encoding="utf-8")
        self.assertIn("first", content)
        self.assertIn("second", content)

    def test_rotates_when_too_large(self):
        self.path.write_text("x" * (MAX_LOG_BYTES + 10), encoding="utf-8")

        record_error("after rotate", ValueError("z"), self.path)

        self.assertTrue((self.root / "error.log.1").exists())
        self.assertLess(self.path.stat().st_size, MAX_LOG_BYTES)
        self.assertIn("after rotate", self.path.read_text(encoding="utf-8"))

    def test_unwritable_path_returns_none(self):
        blocker = self.root / "blocked"
        blocker.write_text("x", encoding="utf-8")

        self.assertIsNone(record_error("ctx", ValueError("x"), blocker / "error.log"))

    def test_error_without_traceback_is_handled(self):
        written = record_error("no-tb", ValueError("裸异常"), self.path)

        self.assertEqual(written, self.path)
        self.assertIn("裸异常", self.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

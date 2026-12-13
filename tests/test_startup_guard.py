import unittest
from pathlib import Path

import main
from tests.tmp_utils import temp_dir


class StartupFailureTests(unittest.TestCase):
    def test_writes_log_instead_of_crashing(self):
        with temp_dir() as tmpdir:
            log_path = Path(tmpdir) / "error.log"

            main._report_startup_failure(
                ValueError("boom"), show_dialog=False, log_path=log_path
            )

            text = log_path.read_text(encoding="utf-8")
            self.assertIn("startup", text)
            self.assertIn("ValueError", text)
            self.assertIn("boom", text)

    def test_unwritable_log_path_does_not_raise(self):
        with temp_dir() as tmpdir:
            blocker = Path(tmpdir) / "blocked"
            blocker.write_text("x", encoding="utf-8")

            main._report_startup_failure(
                RuntimeError("x"),
                show_dialog=False,
                log_path=blocker / "error.log",
            )


if __name__ == "__main__":
    unittest.main()

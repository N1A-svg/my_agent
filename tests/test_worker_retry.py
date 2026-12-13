import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui.worker import is_transient_error, should_retry  # noqa: E402


class FakeError(Exception):
    def __init__(self, status_code=None):
        super().__init__("fake")
        if status_code is not None:
            self.status_code = status_code


class RateLimitError(Exception):
    pass


class APIConnectionError(Exception):
    pass


class TransientErrorTests(unittest.TestCase):
    def test_server_and_rate_limit_codes_are_transient(self):
        for code in (408, 429, 500, 502, 503, 504):
            self.assertTrue(is_transient_error(FakeError(code)), code)

    def test_client_errors_are_not_transient(self):
        for code in (400, 401, 403, 404, 422):
            self.assertFalse(is_transient_error(FakeError(code)), code)

    def test_connection_and_timeout_are_transient(self):
        self.assertTrue(is_transient_error(ConnectionResetError("x")))
        self.assertTrue(is_transient_error(TimeoutError("x")))

    def test_class_name_heuristics(self):
        self.assertTrue(is_transient_error(RateLimitError("x")))
        self.assertTrue(is_transient_error(APIConnectionError("x")))

    def test_plain_errors_are_not_transient(self):
        self.assertFalse(is_transient_error(ValueError("bad")))
        self.assertFalse(is_transient_error(KeyError("x")))


class ShouldRetryTests(unittest.TestCase):
    def test_retries_once_when_nothing_output_yet(self):
        self.assertTrue(should_retry(FakeError(429), attempts=1))

    def test_gives_up_after_max_attempts(self):
        self.assertFalse(should_retry(FakeError(429), attempts=2))

    def test_never_retries_after_partial_output(self):
        self.assertFalse(
            should_retry(FakeError(429), attempts=1, has_output=True)
        )

    def test_never_retries_when_cancelled(self):
        self.assertFalse(
            should_retry(FakeError(429), attempts=1, cancelled=True)
        )

    def test_does_not_retry_client_errors(self):
        self.assertFalse(should_retry(FakeError(400), attempts=1))


if __name__ == "__main__":
    unittest.main()

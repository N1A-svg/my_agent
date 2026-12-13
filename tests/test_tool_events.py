import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

from ui.worker import (  # noqa: E402
    arguments_text,
    collect_tool_calls,
    content_text,
    format_tool_event,
)


class ArgumentsTextTests(unittest.TestCase):
    def test_dict_arguments_become_compact_json(self):
        self.assertEqual(arguments_text({"text": "abc"}), '{"text": "abc"}')

    def test_streamed_json_string_is_normalized(self):
        self.assertEqual(arguments_text('{"a":   1}'), '{"a": 1}')

    def test_broken_json_is_kept_as_is(self):
        self.assertEqual(arguments_text('{"a": '), '{"a":')

    def test_empty_arguments(self):
        self.assertEqual(arguments_text(None), "")
        self.assertEqual(arguments_text(""), "")


class ContentTextTests(unittest.TestCase):
    def test_plain_string(self):
        self.assertEqual(content_text("结果"), "结果")

    def test_block_list(self):
        blocks = [{"type": "text", "text": "abc"}, "def"]
        self.assertEqual(content_text(blocks), "abc def")

    def test_none(self):
        self.assertEqual(content_text(None), "")


class FormatToolEventTests(unittest.TestCase):
    def test_includes_name_arguments_and_result(self):
        line = format_tool_event("count_text_stats", {"text": "abc"}, "字符数：3")

        self.assertIn("count_text_stats", line)
        self.assertIn('"text": "abc"', line)
        self.assertIn("→ 字符数：3", line)

    def test_without_result_has_no_arrow(self):
        line = format_tool_event("some_tool", '{"a": 1}', "")

        self.assertIn("some_tool", line)
        self.assertNotIn("→", line)

    def test_long_values_are_truncated(self):
        line = format_tool_event("t", {"x": "y" * 500}, "z" * 500)

        self.assertLessEqual(len(line), 320)
        self.assertIn("…", line)

    def test_missing_name_falls_back(self):
        self.assertIn("工具", format_tool_event("", {}, "ok"))


class CollectToolCallsTests(unittest.TestCase):
    def test_streaming_fragments_and_parsed_dict_coexist(self):
        calls, by_id = {}, {}
        first = SimpleNamespace(
            tool_call_chunks=[
                {
                    "index": 0,
                    "id": "call_1",
                    "name": "count_text_stats",
                    "args": '{"te',
                }
            ],
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "count_text_stats",
                    "args": {"text": "abc"},
                }
            ],
        )
        collect_tool_calls(calls, by_id, first)

        second = SimpleNamespace(
            tool_call_chunks=[
                {"index": 0, "id": "call_1", "name": "", "args": 'xt": "abc"}'}
            ],
            tool_calls=[],
        )
        collect_tool_calls(calls, by_id, second)

        call = calls[0]
        self.assertEqual(call["args_text"], '{"text": "abc"}')
        self.assertEqual(call["args_dict"], {"text": "abc"})
        self.assertIs(by_id["call_1"], call)

    def test_full_tool_calls_without_streaming(self):
        calls, by_id = {}, {}
        message = SimpleNamespace(
            tool_call_chunks=[],
            tool_calls=[
                {"id": "c2", "name": "fetch_url", "args": {"url": "https://x"}}
            ],
        )

        collect_tool_calls(calls, by_id, message)

        self.assertEqual(calls[0]["name"], "fetch_url")
        self.assertEqual(calls[0]["args_dict"], {"url": "https://x"})


if __name__ == "__main__":
    unittest.main()

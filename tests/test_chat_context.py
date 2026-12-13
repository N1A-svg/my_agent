import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

# 导入 agent 前兜一个假 key（agent 导入时会构造 TavilySearch）
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage  # noqa: E402
from langchain_core.tools import tool  # noqa: E402

import agent  # noqa: E402


class BuildMessagesTests(unittest.TestCase):
    def test_history_roles_and_final_prompt(self):
        messages = agent.build_messages(
            [("user", "第一问"), ("assistant", "第一答")], "第二问"
        )

        self.assertIsInstance(messages[0], HumanMessage)
        self.assertEqual(messages[0].content, "第一问")
        self.assertIsInstance(messages[1], AIMessage)
        self.assertEqual(messages[1].content, "第一答")
        self.assertIsInstance(messages[-1], HumanMessage)
        self.assertEqual(messages[-1].content, "第二问")

    def test_empty_history_only_has_prompt(self):
        messages = agent.build_messages([], "你好")

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].content, "你好")

    def test_blank_and_unknown_roles_are_skipped(self):
        messages = agent.build_messages(
            [("assistant", "   "), ("system", "忽略我"), ("user", "保留")], "问一句"
        )

        self.assertEqual([message.content for message in messages], ["保留", "问一句"])

    def test_history_is_trimmed_to_context_limit(self):
        history = [
            ("user", f"m{index}") for index in range(agent.MAX_CONTEXT_MESSAGES + 20)
        ]
        messages = agent.build_messages(history, "最后一条")

        self.assertEqual(len(messages), agent.MAX_CONTEXT_MESSAGES + 1)
        self.assertEqual(messages[0].content, f"m{20}")

    def test_tool_entries_are_not_sent_to_the_model(self):
        history = [
            ("user", "问题"),
            ("tool", "🔧 count_text_stats() → ok"),
            ("assistant", "回答"),
        ]

        messages = agent.build_messages(history, "下一句")

        self.assertEqual(
            [message.content for message in messages], ["问题", "回答", "下一句"]
        )

    def test_char_budget_drops_oldest_messages(self):
        history = [
            ("user", "a" * 60),
            ("assistant", "b" * 60),
            ("user", "c" * 60),
        ]

        with patch.object(agent, "MAX_CONTEXT_CHARS", 100):
            messages = agent.build_messages(history, "提问")

        self.assertEqual(messages[-1].content, "提问")
        history_chars = sum(len(message.content) for message in messages[:-1])
        self.assertLessEqual(history_chars, 100)
        self.assertTrue(messages[-2].content.startswith("c"))

    def test_huge_single_message_is_truncated(self):
        with patch.object(agent, "MAX_CONTEXT_CHARS", 50):
            messages = agent.build_messages([("assistant", "x" * 500)], "p")

        self.assertLessEqual(len(messages[0].content), 50)
        self.assertTrue(messages[0].content.endswith("…"))


class SystemPromptTests(unittest.TestCase):
    @tool
    def sample_plugin_tool(text: str) -> str:
        """示例插件工具，用于统计字符。"""
        return text

    def test_prompt_unchanged_without_plugins(self):
        self.assertEqual(agent._system_prompt_with_plugins([]), agent.SYSTEM_PROMPT)

    def test_prompt_lists_plugin_tools(self):
        prompt = agent._system_prompt_with_plugins([self.sample_plugin_tool])

        self.assertTrue(prompt.startswith(agent.SYSTEM_PROMPT.rstrip()[:40]))
        self.assertIn("# 插件工具", prompt)
        self.assertIn("sample_plugin_tool", prompt)
        self.assertIn("示例插件工具", prompt)


class ToolChunkTests(unittest.TestCase):
    def test_names_are_extracted_from_chunk(self):
        from ui.worker import tool_names_from_chunk

        chunk = AIMessageChunk(
            content="",
            tool_call_chunks=[
                {"name": "count_text_stats", "args": "{}", "id": "1", "index": 0}
            ],
        )
        self.assertEqual(tool_names_from_chunk(chunk), ["count_text_stats"])

    def test_plain_text_chunk_has_no_names(self):
        from ui.worker import tool_names_from_chunk

        self.assertEqual(tool_names_from_chunk(AIMessageChunk(content="你好")), [])

    def test_names_are_extracted_from_full_tool_calls(self):
        from ui.worker import tool_names_from_chunk

        message = AIMessage(
            content="",
            tool_calls=[{"name": "sample_tool", "args": {"text": "x"}, "id": "c1"}],
        )
        self.assertEqual(tool_names_from_chunk(message), ["sample_tool"])

    def test_malformed_entries_are_ignored(self):
        from ui.worker import tool_names_from_chunk

        message = SimpleNamespace(
            tool_call_chunks=[{"name": "ok"}, "junk", {"name": ""}, {"name": None}]
        )
        self.assertEqual(tool_names_from_chunk(message), ["ok"])


if __name__ == "__main__":
    unittest.main()

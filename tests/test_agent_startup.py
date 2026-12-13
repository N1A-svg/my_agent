import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

import agent  # noqa: E402


class BuildSearchToolTests(unittest.TestCase):
    def test_missing_key_returns_none(self):
        self.assertIsNone(agent.build_search_tool(""))
        self.assertIsNone(agent.build_search_tool(None))
        self.assertIsNone(agent.build_search_tool("   "))

    def test_key_creates_tavily_tool(self):
        tool = agent.build_search_tool("tvly-test-key")

        self.assertIsNotNone(tool)
        self.assertEqual(tool.name, "tavily_search")

    def test_constructor_failure_returns_none(self):
        from unittest.mock import patch

        with patch.object(agent, "TavilySearch", side_effect=RuntimeError("boom")):
            self.assertIsNone(agent.build_search_tool("tvly-x"))

    def test_non_string_key_does_not_raise(self):
        # 传进来非字符串也不能把启动流程带崩
        self.assertIsNotNone(agent.build_search_tool(12345))


class SearchFallbackPromptTests(unittest.TestCase):
    def test_prompt_tells_model_to_search_before_saying_unknown(self):
        prompt = agent.SYSTEM_PROMPT

        self.assertIn("信息不足时先联网搜索", prompt)
        self.assertIn("主动调用 tavily_search", prompt)
        self.assertIn("不要直接说", prompt)

    def test_local_data_still_wins_over_web_numbers(self):
        self.assertIn("以 run_sql 的结果为准", agent.SYSTEM_PROMPT)

    def test_disabled_search_forbids_calling_the_tool(self):
        prompt = agent._system_prompt_with_plugins([], search_enabled=False)

        self.assertIn("不要调用 tavily_search", prompt)


class PromptWithoutSearchTests(unittest.TestCase):
    def test_prompt_mentions_missing_search(self):
        prompt = agent._system_prompt_with_plugins([], search_enabled=False)

        self.assertIn("TAVILY_API_KEY", prompt)
        self.assertIn("不能联网搜索", prompt)

    def test_prompt_unchanged_when_search_available(self):
        prompt = agent._system_prompt_with_plugins([], search_enabled=True)

        self.assertEqual(prompt, agent.SYSTEM_PROMPT)

    def test_plugin_section_still_added_without_search(self):
        class FakeTool:
            name = "sample_tool"
            description = "示例工具"

        prompt = agent._system_prompt_with_plugins(
            [FakeTool()], search_enabled=False
        )

        self.assertIn("# 插件工具", prompt)
        self.assertIn("sample_tool", prompt)
        self.assertIn("TAVILY_API_KEY", prompt)


if __name__ == "__main__":
    unittest.main()

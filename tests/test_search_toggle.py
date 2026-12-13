import os
import unittest

os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

import agent  # noqa: E402


class SearchToggleTests(unittest.TestCase):
    def tearDown(self):
        agent.set_search_enabled(True)

    def test_tool_present_when_enabled(self):
        agent.set_search_enabled(True)

        names = [tool.name for tool in agent.active_tools()]

        self.assertIn("tavily_search", names)
        self.assertIn("run_sql", names)

    def test_tool_removed_when_disabled(self):
        agent.set_search_enabled(False)

        names = [tool.name for tool in agent.active_tools()]

        self.assertNotIn("tavily_search", names)
        self.assertIn("run_sql", names)
        self.assertIn("make_chart", names)

    def test_toggle_returns_effective_state(self):
        self.assertTrue(agent.set_search_enabled(True))
        self.assertFalse(agent.set_search_enabled(False))
        self.assertTrue(agent.set_search_enabled(True))

    def test_disabled_prompt_explains_why(self):
        prompt = agent._system_prompt_with_plugins([], search_enabled=False)

        self.assertIn("不能联网搜索", prompt)
        self.assertIn("tavily_search", prompt)

    def test_missing_key_forces_off(self):
        original = agent.search_tool
        agent.search_tool = None
        try:
            self.assertFalse(agent.search_available())
            self.assertFalse(agent.search_enabled())

            agent.set_search_enabled(True)
            self.assertFalse(agent.search_enabled())
            self.assertNotIn(
                "tavily_search", [tool.name for tool in agent.active_tools()]
            )
        finally:
            agent.search_tool = original
            agent.set_search_enabled(True)


if __name__ == "__main__":
    unittest.main()

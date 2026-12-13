import os
import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

# 在导入 agent 之前兜一个假 key：agent 模块导入时会构造 TavilySearch，
# 不设的话没有 .env 的环境会直接导入失败。
os.environ.setdefault("TAVILY_API_KEY", "test-tavily-key")

from langchain.agents import create_agent  # noqa: E402
from langchain.agents.middleware import ToolErrorMiddleware  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402
from langchain_core.tools import tool  # noqa: E402

import agent  # noqa: E402


@tool
def unique_plugin_tool() -> str:
    """插件里的工具。"""
    return "ok"


@tool
def calculate() -> str:
    """故意与内置工具重名的插件工具。"""
    return "dup"


class PluginToolMergeTests(unittest.TestCase):
    def test_duplicate_names_are_dropped(self):
        with patch.object(
            agent, "get_plugin_tools", return_value=[calculate, unique_plugin_tool]
        ):
            merged = agent.tools + agent._plugin_tools_excluding_builtin()
        names = [item.name for item in merged]
        self.assertIn("unique_plugin_tool", names)
        self.assertEqual(names.count("calculate"), 1)

    def test_unique_plugin_tools_are_kept(self):
        with patch.object(agent, "get_plugin_tools", return_value=[unique_plugin_tool]):
            self.assertEqual(
                [item.name for item in agent._plugin_tools_excluding_builtin()],
                ["unique_plugin_tool"],
            )

    def test_no_plugins_means_no_extra_tools(self):
        with patch.object(agent, "get_plugin_tools", return_value=[]):
            self.assertEqual(agent._plugin_tools_excluding_builtin(), [])


class ToolFailureMessageTests(unittest.TestCase):
    def test_message_names_tool_and_error_type(self):
        request = SimpleNamespace(tool_call={"name": "count_text_stats", "args": {}})
        message = agent._describe_tool_failure(TypeError("bad input"), request)

        self.assertIn("count_text_stats", message)
        self.assertIn("TypeError", message)
        self.assertIn("bad input", message)

    def test_missing_tool_call_is_tolerated(self):
        message = agent._describe_tool_failure(RuntimeError("boom"), SimpleNamespace())

        self.assertIn("RuntimeError", message)
        self.assertIn("boom", message)

    def test_long_detail_is_truncated(self):
        request = SimpleNamespace(tool_call={"name": "t", "args": {}})
        message = agent._describe_tool_failure(ValueError("x" * 500), request)

        self.assertLess(len(message), 400)

    def test_middleware_is_wired(self):
        middleware = agent._agent_middleware()

        self.assertEqual(len(middleware), 1)
        self.assertIsInstance(middleware[0], ToolErrorMiddleware)


class ScriptedChatModel(BaseChatModel):
    """按顺序吐预设消息的假模型，用来离线驱动一轮工具调用。"""

    responses: list

    @property
    def _llm_type(self) -> str:
        return "scripted-test-model"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])


@tool
def always_fails(reason: str) -> str:
    """这个工具总是抛异常，用来验证异常会被转成错误消息回给模型。"""
    raise TypeError("插件崩了")


class ToolErrorMiddlewareIntegrationTests(unittest.TestCase):
    def test_tool_exception_becomes_error_message_instead_of_failing_the_run(self):
        responses = [
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "always_fails", "args": {"reason": "x"}, "id": "call_1"}
                ],
            ),
            AIMessage(content="那个工具报错了，我先直接回答。"),
        ]
        graph = create_agent(
            model=ScriptedChatModel(responses=responses),
            tools=[always_fails],
            system_prompt="测试用提示词",
            middleware=agent._agent_middleware(),
        )

        result = graph.invoke({"messages": [HumanMessage(content="调用那个工具")]})
        messages = result["messages"]

        self.assertEqual(messages[-1].content, "那个工具报错了，我先直接回答。")
        error_messages = [
            message for message in messages if getattr(message, "status", None) == "error"
        ]
        self.assertEqual(len(error_messages), 1)
        self.assertIn("always_fails", str(error_messages[0].content))
        self.assertIn("TypeError", str(error_messages[0].content))


class VersionTests(unittest.TestCase):
    def test_app_version_is_semver(self):
        from updater import APP_VERSION, _version_key

        self.assertRegex(APP_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(len(_version_key(APP_VERSION)), 4)


if __name__ == "__main__":
    unittest.main()

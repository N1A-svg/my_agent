import os
from dotenv import load_dotenv
from langchain_tavily import TavilySearch
from langchain.agents import create_agent
from langchain.agents.middleware import ToolErrorMiddleware
from langchain_core.messages import AIMessage, HumanMessage

import providers

from data_analysis import describe_table, list_datasets, make_chart, run_sql
from tools import (
    analyze_image_scene,
    calculate,
    create_excel_document,
    create_word_document,
    execute_python_code,
    fetch_url,
    get_current_time,
    process_file_or_image,
    remember,
    recall,
)
from plugin_system import get_plugin_tools
from prompts import SYSTEM_PROMPT

load_dotenv(providers.env_file_path())


def build_search_tool(api_key):
    """有 Key 才创建搜索工具。

    这一步在模块导入时执行，缺 Key 时绝不能抛异常——否则整个界面都起不来。
    """
    if not api_key:
        return None
    key = str(api_key).strip()
    if not key:
        return None
    try:
        return TavilySearch(max_results=5, api_key=key)
    except Exception as error:
        # 构造失败会表现为「搜索不可用」，把原因记下来，别让用户只能猜
        try:
            from error_log import record_error

            record_error("search-tool", error)
        except Exception:
            pass
        return None


search_tool = build_search_tool(os.getenv("TAVILY_API_KEY", ""))

# 所有工具（联网搜索是可选的，没配 Key 就不挂这个工具）
tools = [
    calculate,
    get_current_time,
    process_file_or_image,
    fetch_url,
    analyze_image_scene,
    execute_python_code,
    create_word_document,
    create_excel_document,
    list_datasets,
    describe_table,
    run_sql,
    make_chart,
    remember,
    recall,
]
if search_tool is not None:
    tools.append(search_tool)

# 界面上可以随时关掉联网搜索；这里只是运行期开关，不影响是否配置了 Key
_search_enabled = True


def search_available() -> bool:
    """是否配置了联网搜索（有 Key 且工具构造成功）。"""
    return search_tool is not None


def search_enabled() -> bool:
    """当前是否启用联网搜索；没配 Key 时恒为 False。"""
    return search_tool is not None and _search_enabled


def set_search_enabled(value: bool) -> bool:
    """打开/关闭联网搜索，返回实际生效的状态。"""
    global _search_enabled
    _search_enabled = bool(value)
    return search_enabled()


def active_tools():
    """本轮交给模型的工具列表（联不联网由开关决定）。"""
    selected = [
        item for item in tools if getattr(item, "name", "") != "tavily_search"
    ]
    if search_enabled():
        selected.append(search_tool)
    return selected

# 带进模型的历史上限：消息条数 + 字符数双保险，避免上下文被撑爆
MAX_CONTEXT_MESSAGES = 40
MAX_CONTEXT_CHARS = 60_000


def _trim_messages_by_chars(items, budget):
    """从最新往旧保留；旧的超预算就丢弃，最新一条超长则截断（含省略号不超预算）。"""
    kept = []
    remaining = budget
    for role, text in reversed(items):
        if remaining <= 0:
            break
        if len(text) > remaining:
            text = text[: max(remaining - 1, 0)] + "…"
        kept.append((role, text))
        remaining -= len(text)
    return list(reversed(kept))


def build_messages(history, prompt):
    """把界面保存的 (role, text) 历史拼成模型消息，末尾接上本轮提示。

    只看 user/assistant：工具调用记录留在界面与导出里，不塞进模型上下文。
    """
    relevant = [
        (item[0], item[1])
        for item in history
        if isinstance(item, (tuple, list))
        and len(item) == 2
        and item[0] in ("user", "assistant")
        and isinstance(item[1], str)
    ]
    selected = _trim_messages_by_chars(
        relevant[-MAX_CONTEXT_MESSAGES:], MAX_CONTEXT_CHARS
    )

    messages = []
    for role, text in selected:
        if not text.strip():
            continue
        if role == "user":
            messages.append(HumanMessage(content=text))
        else:
            messages.append(AIMessage(content=text))
    messages.append(HumanMessage(content=prompt))
    return messages


def _plugin_tools_excluding_builtin():
    """插件工具；与内置工具重名的会被跳过，避免模型收到两个同名工具。"""
    builtin_names = {tool.name for tool in tools}
    return [tool for tool in get_plugin_tools() if tool.name not in builtin_names]


def _system_prompt_with_plugins(plugin_tools, search_enabled=True):
    """把启用插件、以及「搜索不可用」这类信息追加到系统提示词。"""
    sections = []

    if not search_enabled:
        sections.append(
            "# 工具可用性\n"
            "本机当前不能联网搜索（未配置 TAVILY_API_KEY，或用户关闭了联网搜索）。"
            "需要实时信息时直接说明无法联网查询，不要调用 tavily_search。"
        )

    if plugin_tools:
        lines = ["# 插件工具", "本机安装了以下插件工具，按需调用："]
        for plugin_tool in plugin_tools:
            description = " ".join((plugin_tool.description or "").split())
            if len(description) > 120:
                description = description[:120] + "…"
            if description:
                lines.append(f"- {plugin_tool.name}：{description}")
            else:
                lines.append(f"- {plugin_tool.name}")
        sections.append("\n".join(lines))

    if not sections:
        return SYSTEM_PROMPT

    return SYSTEM_PROMPT.rstrip() + "\n\n" + "\n\n".join(sections) + "\n"


def _describe_tool_failure(error, request):
    """把工具异常转成给模型看的错误消息。

    插件是任意代码，一个异常不该让整轮回答作废：把异常类型和简短原因回给模型，
    它可以换个做法重试，也可以直接告诉用户这一步没成。
    """
    tool_name = "工具"
    tool_call = getattr(request, "tool_call", None)
    if isinstance(tool_call, dict) and isinstance(tool_call.get("name"), str):
        tool_name = tool_call["name"]

    detail = str(error).strip()
    if len(detail) > 200:
        detail = detail[:200] + "…"
    message = f"工具 {tool_name} 执行失败：{type(error).__name__}"
    if detail:
        message += f"（{detail}）"
    return message + "。请调整做法后重试，或直接告诉用户这一步没有成功。"


def _agent_middleware():
    """工具异常中间件；只给 on_error 时，同步和异步路径都会用它。"""
    return [ToolErrorMiddleware(on_error=_describe_tool_failure)]


def create_agent_for_provider(provider):
    config = providers.resolve(provider)
    llm = providers.build_chat_model(config)

    plugin_tools = _plugin_tools_excluding_builtin()
    return create_agent(
        model=llm,
        tools=active_tools() + plugin_tools,
        system_prompt=_system_prompt_with_plugins(
            plugin_tools, search_enabled=search_enabled()
        ),
        middleware=_agent_middleware(),
    )

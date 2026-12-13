"""后台工作线程：一轮对话跑在 QThread 里，流式片段回传界面。"""
import asyncio
import json
import time

from PySide6.QtCore import QThread, Signal

from agent import build_messages, create_agent_for_provider
from error_log import record_error
from file_processing import build_attachment_context


MAX_ARGUMENT_CHARS = 120
MAX_RESULT_CHARS = 160
MAX_ATTEMPTS = 2
RETRY_DELAY_SECONDS = 1.5
TRANSIENT_STATUS_CODES = {408, 409, 429, 500, 502, 503, 504}


def is_transient_error(error) -> bool:
    """限流、超时、连接失败、5xx 值得重试一次；参数错误之类不重试。"""
    for attribute in ("status_code", "status", "http_status"):
        code = getattr(error, attribute, None)
        if isinstance(code, int) and code in TRANSIENT_STATUS_CODES:
            return True
    if isinstance(error, (ConnectionError, TimeoutError)):
        return True

    name = type(error).__name__.lower()
    return any(
        keyword in name for keyword in ("ratelimit", "apiconnection", "timeout", "connection")
    )


def should_retry(error, attempts, has_output=False, cancelled=False) -> bool:
    """只在「还没产生任何输出」且错误可重试时再来一次，避免重复内容。"""
    if cancelled or has_output or attempts >= MAX_ATTEMPTS:
        return False
    return is_transient_error(error)


def shorten(text, limit: int) -> str:
    collapsed = " ".join(str(text or "").split())
    return collapsed if len(collapsed) <= limit else collapsed[:limit] + "…"


def arguments_text(arguments) -> str:
    """把工具参数压成一行可读文本。"""
    if isinstance(arguments, dict):
        text = json.dumps(arguments, ensure_ascii=False, default=str)
    elif isinstance(arguments, str):
        raw = arguments.strip()
        # 有些模型会先流一个占位的 {}，再流真实参数，拼起来就成了 {}{"a": 1}
        if raw.startswith("{}") and len(raw) > 2:
            raw = raw[2:].strip()
        try:
            text = json.dumps(json.loads(raw), ensure_ascii=False)
        except (ValueError, TypeError):
            text = raw
    else:
        text = ""
    return shorten(text, MAX_ARGUMENT_CHARS)


def content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                parts.append(str(block.get("text") or ""))
        return " ".join(parts)
    return "" if content is None else str(content)


def format_tool_event(name, arguments, result) -> str:
    """一次工具调用 → 聊天里显示的一行。"""
    line = f"🔧 {name or '工具'}({arguments_text(arguments)})"
    outcome = shorten(content_text(result), MAX_RESULT_CHARS)
    return f"{line} → {outcome}" if outcome else line


def collect_tool_calls(calls: dict, call_by_id: dict, message) -> None:
    """累计工具调用的名字与参数。

    同一条片段里可能同时有「流式参数字符串」和「已解析的参数字典」，
    两者必须分开存，否则拼接时会因为类型不同而报错。
    """
    for chunk in getattr(message, "tool_call_chunks", None) or []:
        if not isinstance(chunk, dict):
            continue
        index = chunk.get("index", 0)
        call = calls.setdefault(
            index, {"id": "", "name": "", "args_text": "", "args_dict": None}
        )
        call_id = chunk.get("id")
        if isinstance(call_id, str) and call_id:
            # 同一轮里 index 会重复使用；换了 id 说明是一次新的调用，参数要重新累计
            if call.get("id") and call["id"] != call_id:
                call = {"id": call_id, "name": "", "args_text": "", "args_dict": None}
                calls[index] = call
            call["id"] = call_id
            call_by_id[call_id] = call
        name = chunk.get("name")
        if isinstance(name, str) and name:
            call["name"] = name
        fragment = chunk.get("args")
        if isinstance(fragment, str):
            call["args_text"] += fragment

    for call_info in getattr(message, "tool_calls", None) or []:
        if not isinstance(call_info, dict):
            continue
        call_id = call_info.get("id") or ""
        call = call_by_id.get(call_id)
        if call is None:
            call = {"id": call_id, "name": "", "args_text": "", "args_dict": None}
            if call_id:
                call_by_id[call_id] = call
            calls[len(calls)] = call
        if not call.get("name"):
            call["name"] = call_info.get("name", "") or ""
        arguments = call_info.get("args")
        if isinstance(arguments, dict) and arguments:
            call["args_dict"] = arguments


def tool_names_from_chunk(message):
    """从模型片段里取出本轮要调用的工具名（同一片段内去重）。

    流式模型给的是 tool_call_chunks，非流式（或已聚合）的片段给的是 tool_calls，
    两种都要认；chunk 上两者会同时出现，所以这里按首次出现顺序去重。
    跨片段重复由调用方（AIWorker）负责去重。
    """
    names = []
    for attribute in ("tool_call_chunks", "tool_calls"):
        for tool_call in getattr(message, attribute, None) or []:
            if not isinstance(tool_call, dict):
                continue
            name = tool_call.get("name")
            if isinstance(name, str) and name.strip():
                clean_name = name.strip()
                if clean_name not in names:
                    names.append(clean_name)
    return names


class AIWorker(QThread):
    chunk_received = Signal(str, str)
    tool_started = Signal(str, str)
    retrying = Signal(int, str)
    response_ready = Signal(str, str, int, object)

    def __init__(self, question, thread_id, file_paths, model_provider, history):
        super().__init__()
        self.question = question
        self.thread_id = thread_id
        self.file_paths = file_paths
        self.model_provider = model_provider
        self.history = list(history)
        self.response_text = ""
        self.streamed_length = 0
        self.reported_tools = set()
        self.cancelled = False
        self.tool_events = []
        self._calls = {}
        self._call_by_id = {}

    def cancel(self):
        """请求停止本轮生成：下一个流式片段到达时退出循环。"""
        self.cancelled = True

    def build_prompt(self):
        question = self.question.strip() or "请阅读附件并简要总结。"
        if not self.file_paths:
            return question
        attachment_context = build_attachment_context(self.file_paths)
        return f"{question}\n\n请根据以下附件内容回答：\n{attachment_context}"

    def run(self):
        attempts = 0
        while True:
            attempts += 1
            try:
                # 附件解析也可能失败，一起放在 try 里
                prompt = self.build_prompt()
                asyncio.run(self.stream_response(prompt))
                break
            except Exception as error:
                has_output = bool(self.response_text or self.tool_events)
                if should_retry(error, attempts, has_output, self.cancelled):
                    self.retrying.emit(attempts + 1, self.thread_id)
                    time.sleep(RETRY_DELAY_SECONDS)
                    continue

                record_error(
                    f"model={self.model_provider} thread={self.thread_id}", error
                )
                error_text = f"出错了：{error}"
                if self.response_text:
                    self.response_text += f"\n{error_text}"
                else:
                    self.response_text = error_text
                break

        if self.cancelled and not self.response_text:
            self.response_text = "（已停止）"
        self.response_ready.emit(
            self.response_text, self.thread_id, self.streamed_length, self.tool_events
        )

    def report_tool_calls(self, message):
        """模型决定调用工具时通知界面，让用户看到"正在调用什么"。"""
        for name in tool_names_from_chunk(message):
            if name in self.reported_tools:
                continue
            self.reported_tools.add(name)
            self.tool_started.emit(name, self.thread_id)

    def collect_tool_calls(self, message):
        collect_tool_calls(self._calls, self._call_by_id, message)

    def record_tool_result(self, message):
        """工具执行完把「调用 + 结果」记成聊天里的一行。"""
        call_id = getattr(message, "tool_call_id", "") or ""
        call = self._call_by_id.get(call_id)
        if call is None:
            call = next(
                (item for item in self._calls.values() if not item.get("paired")),
                {},
            )
        call["paired"] = True
        name = call.get("name") or getattr(message, "name", "") or "工具"
        arguments = call.get("args_dict")
        if arguments is None:
            arguments = call.get("args_text", "")
        self.tool_events.append(
            format_tool_event(name, arguments, getattr(message, "content", ""))
        )

    async def stream_response(self, prompt):
        config = {"configurable": {"thread_id": self.thread_id}}
        agent = create_agent_for_provider(self.model_provider)
        async for message, metadata in agent.astream(
            {"messages": build_messages(self.history, prompt)},
            config=config,
            stream_mode="messages",
        ):
            if self.cancelled:
                break
            node = metadata.get("langgraph_node")
            if node == "tools":
                self.record_tool_result(message)
                continue
            if node != "model":
                continue
            self.report_tool_calls(message)
            self.collect_tool_calls(message)
            content = message.content
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                text = "".join(
                    block if isinstance(block, str) else block.get("text", "")
                    for block in content
                    if isinstance(block, str)
                    or (isinstance(block, dict) and block.get("type") in ("text", "output_text"))
                )
            else:
                text = ""
            if text:
                self.response_text += text
                self.streamed_length += len(text)
                self.chunk_received.emit(text, self.thread_id)

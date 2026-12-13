"""对话历史的本地持久化。

把界面里的会话（标题 + 消息）以 JSON 存下来，关窗重开还能看到；
打包版存 `%APPDATA%\\DataScope\\conversations.json`，开发时存在项目根目录。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import app_info

STORE_FILE_NAME = "conversations.json"
MAX_STORED_MESSAGES = 400
MAX_STORED_CONVERSATIONS = 200


def default_store_path() -> Path:
    """打包后放 %APPDATA%，开发时放项目根，和 memory.json 的策略一致。"""
    return app_info.storage_dir() / STORE_FILE_NAME


@dataclass
class Conversation:
    thread_id: str
    title: str = "新对话"
    messages: list[tuple[str, str]] = field(default_factory=list)
    provider: str = ""


class ConversationStore:
    """读写会话文件；任何读写失败都退化成空历史，不打断应用启动。"""

    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else default_store_path()

    def load(self) -> list[Conversation]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []

        conversations: list[Conversation] = []
        for item in raw[-MAX_STORED_CONVERSATIONS:]:
            if not isinstance(item, dict):
                continue
            thread_id = item.get("thread_id")
            if not isinstance(thread_id, str) or not thread_id:
                continue

            title = item.get("title")
            if not isinstance(title, str) or not title.strip():
                title = "新对话"

            messages: list[tuple[str, str]] = []
            raw_messages = item.get("messages")
            if isinstance(raw_messages, list):
                for message in raw_messages:
                    if not isinstance(message, (list, tuple)) or len(message) != 2:
                        continue
                    role, text = message
                    if role in ("user", "assistant", "tool") and isinstance(text, str):
                        messages.append((role, text))

            conversations.append(
                Conversation(
                    thread_id=thread_id,
                    title=title,
                    messages=messages[-MAX_STORED_MESSAGES:],
                    provider=(
                        item.get("provider")
                        if isinstance(item.get("provider"), str)
                        else ""
                    ),
                )
            )
        return conversations

    def save(self, conversations: list[Conversation]) -> bool:
        """写盘成功返回 True；失败（例如目录只读）返回 False，由调用方提示。"""
        payload = []
        for conversation in conversations[-MAX_STORED_CONVERSATIONS:]:
            entry = {
                "thread_id": conversation.thread_id,
                "title": conversation.title,
                "messages": [
                    [role, text]
                    for role, text in conversation.messages[-MAX_STORED_MESSAGES:]
                ],
            }
            if conversation.provider:
                entry["provider"] = conversation.provider
            payload.append(entry)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_file = self.path.with_name(self.path.name + ".tmp")
            temporary_file.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary_file.replace(self.path)
        except OSError:
            return False
        return True

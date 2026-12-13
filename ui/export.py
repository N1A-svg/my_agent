"""把一段对话导出成 Markdown 或 Word 文件。"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*]')


def default_filename(title: str) -> str:
    """把会话标题变成安全的文件名（不带扩展名）。"""
    name = INVALID_FILENAME_CHARS.sub("_", (title or "").strip()).strip(" .")
    return name or "对话"


def conversation_markdown(
    title: str,
    messages,
    model_label: str = "",
    exported_at: datetime | None = None,
) -> str:
    """生成 Markdown 文本；工具调用行以引用块形式保留。"""
    exported_at = exported_at or datetime.now().astimezone()
    lines = [f"# {title or '对话'}", ""]

    meta = [f"导出时间：{exported_at.strftime('%Y-%m-%d %H:%M')}"]
    if model_label:
        meta.append(f"模型：{model_label}")
    lines.extend(f"> {item}" for item in meta)
    lines.append("")

    for role, text in messages:
        if role == "user":
            lines.extend(["## 我", "", text, ""])
        elif role == "assistant":
            lines.extend(["## 助手", "", text, ""])
        elif role == "tool":
            lines.extend([f"> {text}", ""])

    return "\n".join(lines).rstrip() + "\n"


def write_markdown(path, content: str) -> None:
    Path(path).write_text(content, encoding="utf-8")


def write_docx(
    path,
    title: str,
    messages,
    model_label: str = "",
    exported_at: datetime | None = None,
) -> None:
    """写成 .docx；回答里的标题/列表做粗加工，代码块保持等宽段落。"""
    from docx import Document

    exported_at = exported_at or datetime.now().astimezone()
    document = Document()
    document.add_heading(title or "对话", level=1)

    meta = f"导出时间：{exported_at.strftime('%Y-%m-%d %H:%M')}"
    if model_label:
        meta += f"　模型：{model_label}"
    document.add_paragraph(meta)

    for role, text in messages:
        if role == "user":
            document.add_heading("我", level=2)
            add_body(document, text)
        elif role == "assistant":
            document.add_heading("助手", level=2)
            add_body(document, text)
        elif role == "tool":
            document.add_paragraph(text)

    document.save(str(path))


def add_body(document, text: str) -> None:
    """把回答的常见 Markdown 结构转成 Word 段落。"""
    in_code = False
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            document.add_paragraph(line)
            continue
        if not stripped:
            continue

        heading = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if heading:
            level = min(len(heading.group(1)) + 2, 6)
            document.add_heading(heading.group(2), level=level)
        elif stripped.startswith(("- ", "* ")):
            document.add_paragraph(stripped[2:], style="List Bullet")
        else:
            document.add_paragraph(stripped)

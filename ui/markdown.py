"""把模型回答里的 Markdown 转成聊天区可显示的 HTML 片段。

只覆盖聊天里常见的语法：标题、粗体/斜体/删除线、行内代码、代码块、列表、
引用、水平线、链接和 GFM 表格。输入先整体 HTML 转义再套标签，避免模型输出
里的 HTML 注入到聊天区。
"""
from __future__ import annotations

import html
import re

from ui.theme import COLORS

CODE_FENCE = re.compile(r"^```([\w+-]*)\s*$")
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET = re.compile(r"^\s*[-*+]\s+(.*)$")
ORDERED = re.compile(r"^\s*\d+[.)]\s+(.*)$")
RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
TABLE_DIVIDER = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$")

BLOCK_TAGS = (
    "p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5",
    "h6", "section", "article", "header", "footer", "blockquote", "ul", "ol",
    "table", "pre", "hr", "main", "nav", "aside", "form",
)
SKIP_TAGS = {"script", "style", "noscript", "head", "svg", "template", "iframe"}


def render_markdown(text: str) -> str:
    """把一段 Markdown 转成 HTML 片段；无法识别时退化成转义后的段落。"""
    if not text or not text.strip():
        return ""

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    paragraph: list[str] = []
    index = 0

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(f"<p>{render_inline(' '.join(paragraph))}</p>")
            paragraph.clear()

    while index < len(lines):
        line = lines[index]

        fence = CODE_FENCE.match(line)
        if fence:
            flush_paragraph()
            language = fence.group(1)
            code: list[str] = []
            index += 1
            while index < len(lines) and not CODE_FENCE.match(lines[index]):
                code.append(lines[index])
                index += 1
            index += 1  # 跳过结束围栏
            body = html.escape("\n".join(code))
            # 语言标签放在 <pre> 外面：放进 <pre> 里会和第一行代码粘在一起（显示成 sqlSELECT…）
            label = (
                f"<p style='color:{COLORS['code_lang']};font-size:11px;"
                f"margin:8px 0 0 0'>{html.escape(language)}</p>"
                if language
                else ""
            )
            blocks.append(
                f"{label}<pre style=\"background-color:{COLORS['code_bg']};padding:10px;"
                f"border-left:2px solid {COLORS['code_border']};margin:6px 0;"
                "font-family:Consolas,'Cascadia Mono',monospace\">"
                f"<code>{body}</code></pre>"
            )
            continue

        if not line.strip():
            flush_paragraph()
            index += 1
            continue

        heading = HEADING.match(line)
        if heading:
            flush_paragraph()
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{render_inline(heading.group(2))}</h{level}>")
            index += 1
            continue

        if RULE.match(line):
            flush_paragraph()
            blocks.append("<hr>")
            index += 1
            continue

        if line.lstrip().startswith(">"):
            flush_paragraph()
            quoted: list[str] = []
            while index < len(lines) and lines[index].lstrip().startswith(">"):
                quoted.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            blocks.append(
                f"<blockquote style=\"color:{COLORS['muted']};"
                f"border-left:2px solid {COLORS['border']};padding-left:10px\">"
                f"{render_inline(' '.join(quoted))}</blockquote>"
            )
            continue

        if (
            "|" in line
            and index + 1 < len(lines)
            and TABLE_DIVIDER.match(lines[index + 1])
        ):
            flush_paragraph()
            header = line
            rows: list[str] = []
            index += 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                rows.append(lines[index])
                index += 1
            blocks.append(render_table(header, rows))
            continue

        bullet = BULLET.match(line)
        ordered = ORDERED.match(line)
        if bullet or ordered:
            flush_paragraph()
            is_ordered = ordered is not None
            pattern = ORDERED if is_ordered else BULLET
            items: list[str] = []
            while index < len(lines):
                match = pattern.match(lines[index])
                if not match:
                    break
                items.append(match.group(1))
                index += 1
            tag = "ol" if is_ordered else "ul"
            entries = "".join(f"<li>{render_inline(item)}</li>" for item in items)
            blocks.append(f"<{tag} style='margin-left:18px'>{entries}</{tag}>")
            continue

        paragraph.append(line.strip())
        index += 1

    flush_paragraph()
    return "".join(blocks)


def render_inline(text: str) -> str:
    """行内语法：先转义，再按行内代码 / 粗体 / 斜体 / 删除线 / 链接替换。"""
    escaped = html.escape(text)
    parts = re.split(r"(`[^`\n]+`)", escaped)

    for position, part in enumerate(parts):
        if len(part) > 1 and part.startswith("`") and part.endswith("`"):
            parts[position] = (
                f"<code style=\"background-color:{COLORS['code_bg']};padding:1px 4px;"
                "font-family:Consolas,'Cascadia Mono',monospace\">"
                f"{part[1:-1]}</code>"
            )
            continue

        part = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", part)
        part = re.sub(r"__(.+?)__", r"<b>\1</b>", part)
        part = re.sub(r"~~(.+?)~~", r"<s>\1</s>", part)
        part = re.sub(r"(?<!\*)\*(?!\*)([^*]+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", part)
        part = re.sub(
            r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
            r"<a href='\2'>\1</a>",
            part,
        )
        parts[position] = part

    return "".join(parts)


def render_table(header_line: str, rows: list[str]) -> str:
    def cells(line: str) -> list[str]:
        stripped = line.strip()
        if stripped.startswith("|"):
            stripped = stripped[1:]
        if stripped.endswith("|"):
            stripped = stripped[:-1]
        return [cell.strip() for cell in stripped.split("|")]

    header = cells(header_line)
    if not header:
        return ""

    head = "".join(
        f"<th style=\"background-color:{COLORS['card']};padding:6px 10px\">"
        f"{render_inline(cell)}</th>"
        for cell in header
    )
    body_rows = []
    for row in rows:
        values = cells(row)
        values += [""] * (len(header) - len(values))
        body_rows.append(
            "<tr>"
            + "".join(
                f"<td style='padding:6px 10px'>{render_inline(cell)}</td>"
                for cell in values[: len(header)]
            )
            + "</tr>"
        )

    return (
        f"<table border='1' cellspacing='0' cellpadding='6' "
        f"style=\"border-color:{COLORS['border']}\">"
        f"<tr>{head}</tr>{''.join(body_rows)}</table>"
    )

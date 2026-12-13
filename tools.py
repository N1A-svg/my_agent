import ast
import base64
import builtins
import io
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool

import app_info
from file_processing import extract_file_text


@tool
def get_current_time() -> str:
    """获取运行此助手的设备当前本地日期和时间。"""
    current_time = datetime.now().astimezone()
    return current_time.strftime("%Y年%m月%d日 %H:%M:%S %Z")


@tool
def process_file_or_image(file_path: str) -> str:
    """读取并解析本地文件或图片内容。支持文本、Word、Excel、图片 OCR 等格式。参数 file_path 为本地文件路径。"""
    try:
        content = extract_file_text(file_path)
        return content if content.strip() else "未识别到可读内容。"
    except (OSError, ValueError) as error:
        return f"处理文件失败：{error}"


@tool
def analyze_image_scene(file_path: str, question: str = "请用中文描述这张图片的主要内容、场景和细节。") -> str:
    """识别并描述图片的视觉内容，适合照片、截图和图表的场景理解。参数 file_path 为图片路径。"""
    path = Path(file_path)
    if not path.is_file():
        return f"图片不存在：{file_path}"
    if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}:
        return "该工具仅支持图片文件，支持 .png / .jpg / .jpeg / .bmp / .tif / .tiff / .webp。"

    try:
        from PIL import Image

        with Image.open(path) as image:
            image.verify()
    except Exception:
        return f"无法读取图片文件：{path.name}"

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        ocr_text = extract_file_text(path)
        if ocr_text and "未识别到可读取文本" not in ocr_text:
            return f"当前未配置支持图像输入的视觉模型（OPENAI_API_KEY），已回退到 OCR 识别：\n{ocr_text[:2000]}"
        return "当前未配置支持图像输入的视觉模型（OPENAI_API_KEY），无法识别图片画面。"

    mime_type = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".bmp": "image/bmp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
        ".webp": "image/webp",
    }.get(path.suffix.lower(), "image/png")

    try:
        with path.open("rb") as image_file:
            image_base64 = base64.b64encode(image_file.read()).decode("utf-8")

        try:
            from langchain_openai import ChatOpenAI
        except ImportError:
            return "未安装 langchain-openai，无法识别图片画面；安装后重试，或改用 OCR 读取文字。"

        model = ChatOpenAI(model="gpt-4o-mini", api_key=api_key)

        image_message = {
            "type": "image_url",
            "image_url": {"url": f"data:{mime_type};base64,{image_base64}"},
        }
        response = model.invoke([
            HumanMessage(content=[
                {"type": "text", "text": question},
                image_message,
            ])
        ])
        content = getattr(response, "content", response)
        if isinstance(content, list):
            return "".join(
                block.get("text", "")
                if isinstance(block, dict) and block.get("type") in ("text", "output_text")
                else ""
                for block in content
            )
        return str(content)
    except Exception as error:
        ocr_text = extract_file_text(path)
        fallback_text = ocr_text if ocr_text and "未识别到可读取文本" not in ocr_text else ""
        if fallback_text:
            return f"视觉模型分析失败：{error}。已回退到 OCR 识别：\n{fallback_text[:2000]}"
        return f"视觉模型分析失败：{error}"


_MAX_CODE_CHARS = 20000
_MAX_OUTPUT_CHARS = 8000
_MAX_EXPRESSION_CHARS = 500
_MAX_RESULT_BITS = 4096
_MAX_POWER_EXPONENT = 4096
CODE_TIMEOUT_SECONDS = 10.0

_ALLOWED_IMPORTS = {
    "collections",
    "datetime",
    "json",
    "math",
    "random",
    "re",
    "statistics",
    "string",
}

_BLOCKED_ATTRIBUTES = frozenset({"format", "format_map"})

_SAFE_BUILTIN_NAMES = (
    "abs", "all", "any", "ascii", "bin", "bool", "callable", "chr", "dict",
    "divmod", "enumerate", "filter", "float", "format", "frozenset", "hash",
    "hex", "int", "isinstance", "issubclass", "iter", "len", "list", "map",
    "max", "min", "next", "oct", "ord", "pow", "print", "range", "repr",
    "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple",
    "type", "zip",
    "ArithmeticError", "AssertionError", "AttributeError", "Exception",
    "IndexError", "KeyError", "LookupError", "NameError", "NotImplementedError",
    "OverflowError", "RuntimeError", "StopIteration", "TypeError",
    "UnicodeError", "ValueError", "ZeroDivisionError",
)

_BLOCKED_CODE_NODES = (
    ast.AsyncFunctionDef,
    ast.Await,
    ast.ClassDef,
    ast.Global,
    ast.Nonlocal,
    ast.While,
)


def _build_safe_builtins() -> dict[str, object]:
    safe_builtins = {name: getattr(builtins, name) for name in _SAFE_BUILTIN_NAMES}

    def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name.split(".")[0] in _ALLOWED_IMPORTS:
            return __import__(name, globals, locals, fromlist, level)
        raise ImportError(f"不允许导入模块：{name}")

    safe_builtins["__import__"] = safe_import
    return safe_builtins


_SAFE_BUILTINS = _build_safe_builtins()


def _validate_code(code: str):
    """校验待执行代码：返回 (错误信息, 语法树)，错误为 None 表示通过。

    这里用 AST 白名单替代原来的「替换 __builtins__」方案：那种写法既挡不住
    ().__class__.__base__.__subclasses__() 这类属性遍历，又会让 try/except、
    isinstance 等正常代码报 NameError。
    """
    if len(code) > _MAX_CODE_CHARS:
        return f"代码过长（上限 {_MAX_CODE_CHARS} 字符）。", None

    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return f"代码语法错误：{error.msg}（第 {error.lineno} 行）", None

    for node in ast.walk(tree):
        if isinstance(node, _BLOCKED_CODE_NODES):
            return f"出于安全考虑，代码中不允许使用 {type(node).__name__} 语句。", None
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
            )
            for module in modules:
                if module.split(".")[0] not in _ALLOWED_IMPORTS:
                    return f"不允许导入模块：{module}", None
        elif isinstance(node, ast.Name) and node.id.startswith("_"):
            return f"不允许使用名称：{node.id}", None
        elif isinstance(node, ast.Attribute) and (
            node.attr.startswith("_") or node.attr in _BLOCKED_ATTRIBUTES
        ):
            return f"不允许访问属性：{node.attr}", None
        elif isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            literal = node.value if isinstance(node.value, str) else repr(node.value)
            if "__" in literal:
                return "代码中的字符串不允许包含 “__”。", None
    return None, tree


class _ExecutionTimeout(Exception):
    """用户代码超时（内部中断信号）。"""


def _timeout_tracer(deadline):
    """按行检查截止时间的 trace 函数，超时直接抛异常打断执行。"""

    def trace(frame, event, arg):
        if time.monotonic() > deadline:
            raise _ExecutionTimeout()
        return trace

    return trace


def _has_loop(tree) -> bool:
    """只有含循环的代码才需要装超时检查（直线代码本来就很快）。"""
    return tree is not None and any(isinstance(node, ast.For) for node in ast.walk(tree))


@tool
def execute_python_code(code: str) -> str:
    """执行一段 Python 代码，返回标准输出内容。适合数据处理、快速验证和脚本运行。
    参数 code: 要执行的 Python 代码文本。

    限制：只能导入 collections/datetime/json/math/random/re/statistics/string；
    不支持以下划线开头的名称与属性、str.format/format_map 和 while 循环；
    含循环的代码最多运行 10 秒，超时会被中止。字符串拼接请使用 f-string。
    """
    if not code or not code.strip():
        return "代码不能为空。"

    validation_error, tree = _validate_code(code)
    if validation_error:
        return f"代码未通过安全校验：{validation_error}"

    # 只能在本进程内执行：PyInstaller 打包后 sys.executable 指向应用自身，
    # 没有可用的独立解释器可以开子进程。因此用 AST 白名单把可达面收窄到纯计算，
    # 这是防止模型误用与顺手提权的护栏，但不等同于隔离恶意代码的沙箱。
    namespace = {
        "__builtins__": dict(_SAFE_BUILTINS),
        "__name__": "__main__",
    }

    deadline = (
        time.monotonic() + CODE_TIMEOUT_SECONDS if _has_loop(tree) else None
    )

    captured = io.StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    previous_tracer = sys.gettrace()
    if deadline is not None:
        sys.settrace(_timeout_tracer(deadline))
    try:
        sys.stdout = captured
        sys.stderr = captured
        exec(code, namespace, namespace)
    except _ExecutionTimeout:
        return f"代码执行超时（超过 {CODE_TIMEOUT_SECONDS:.0f} 秒），已中止。"
    except Exception as error:
        return f"代码执行错误：{type(error).__name__}: {error}"
    finally:
        sys.settrace(previous_tracer)
        sys.stdout = old_stdout
        sys.stderr = old_stderr

    output = captured.getvalue().strip()
    if not output:
        return "代码已执行，但没有输出。"
    if len(output) > _MAX_OUTPUT_CHARS:
        output = output[:_MAX_OUTPUT_CHARS] + "\n[输出过长，已截断]"
    return output


_ALLOWED_EXPRESSION_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Tuple,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.USub,
    ast.UAdd,
)

_EXPRESSION_FUNCTIONS: dict[str, object] = {
    "abs": abs,
    "float": float,
    "int": int,
    "len": len,
    "max": max,
    "min": min,
    "pow": pow,
    "round": round,
    "sum": sum,
}


def _check_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("表达式的结果必须是数字。")
    if isinstance(value, int) and value.bit_length() > _MAX_RESULT_BITS:
        raise ValueError("计算过程中数值过大。")
    if isinstance(value, float) and (
        value != value or value in (float("inf"), float("-inf"))
    ):
        raise ValueError("计算结果无效。")
    return value


def _apply_operator(operator, left, right):
    if isinstance(operator, ast.Add):
        result = left + right
    elif isinstance(operator, ast.Sub):
        result = left - right
    elif isinstance(operator, ast.Mult):
        result = left * right
    elif isinstance(operator, ast.Div):
        result = left / right
    elif isinstance(operator, ast.FloorDiv):
        result = left // right
    elif isinstance(operator, ast.Mod):
        result = left % right
    elif isinstance(operator, ast.Pow):
        if not isinstance(right, (int, float)) or abs(right) > _MAX_POWER_EXPONENT:
            raise ValueError("幂运算的指数过大。")
        if (
            isinstance(left, int)
            and isinstance(right, int)
            and right > 0
            and left.bit_length() * right > _MAX_RESULT_BITS
        ):
            raise ValueError("幂运算的结果过大。")
        result = left ** right
    else:
        raise ValueError(f"不支持的运算符：{type(operator).__name__}")
    return _check_number(result)


def _eval_expression_node(node):
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("表达式只支持数字常量。")
        return node.value
    if isinstance(node, ast.UnaryOp):
        operand = _eval_expression_node(node.operand)
        return _check_number(-operand if isinstance(node.op, ast.USub) else +operand)
    if isinstance(node, ast.BinOp):
        return _apply_operator(
            node.op,
            _eval_expression_node(node.left),
            _eval_expression_node(node.right),
        )
    if isinstance(node, ast.Tuple):
        return tuple(_eval_expression_node(element) for element in node.elts)
    if isinstance(node, ast.Name):
        return _EXPRESSION_FUNCTIONS[node.id]
    if isinstance(node, ast.Call):
        function = _EXPRESSION_FUNCTIONS[node.func.id]
        return function(*[_eval_expression_node(argument) for argument in node.args])
    raise ValueError(f"表达式中不允许使用 {type(node).__name__}。")


def _evaluate_expression(expression: str):
    """用 AST 白名单求值，替代原来的 eval(expression)。"""
    if len(expression) > _MAX_EXPRESSION_CHARS:
        raise ValueError(f"表达式过长（上限 {_MAX_EXPRESSION_CHARS} 字符）。")

    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as error:
        raise ValueError(f"表达式语法错误：{error.msg}") from error

    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_EXPRESSION_NODES):
            raise ValueError(f"表达式中不允许使用 {type(node).__name__}。")
        if isinstance(node, ast.Name) and node.id not in _EXPRESSION_FUNCTIONS:
            raise ValueError(f"表达式中不允许使用名称：{node.id}")
        if isinstance(node, ast.Call):
            if (
                not isinstance(node.func, ast.Name)
                or node.func.id not in _EXPRESSION_FUNCTIONS
            ):
                raise ValueError(
                    "表达式只允许调用：" + "、".join(sorted(_EXPRESSION_FUNCTIONS))
                )
            if node.keywords:
                raise ValueError("表达式中的函数调用不支持关键字参数。")

    return _check_number(_eval_expression_node(tree.body))


@tool
def calculate(expression: str) -> str:
    """当用户需要数学计算时使用此工具。
    参数 expression: 数学表达式，例如 '2 + 3 * 4'。
    """
    try:
        return str(_evaluate_expression(expression))
    except (ValueError, TypeError, ZeroDivisionError, OverflowError) as error:
        return f"计算失败：{error}"


MAX_FETCH_BYTES = 2 * 1024 * 1024
MAX_FETCH_CHARS = 8000
FETCH_TIMEOUT_SECONDS = 15
FETCH_USER_AGENT = app_info.USER_AGENT


class _HtmlTextExtractor(HTMLParser):
    """把 HTML 朴素地抽成文本：跳过脚本样式，块级标签断行。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in _HTML_SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):
        if tag in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _HTML_SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self.parts.append(data)


_HTML_SKIP_TAGS = {"script", "style", "noscript", "head", "svg", "template", "iframe"}
_HTML_BLOCK_TAGS = {
    "p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5",
    "h6", "section", "article", "header", "footer", "blockquote", "ul", "ol",
    "table", "pre", "hr", "main", "nav", "aside", "form",
}


def html_to_text(markup: str) -> str:
    """HTML → 纯文本；解析失败只返回空串，不抛异常。"""
    parser = _HtmlTextExtractor()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:
        return ""

    text = "".join(parser.parts)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validated_url(url: str) -> str:
    """只接受 http/https 链接，挡住 file:// 之类。"""
    target = (url or "").strip()
    parsed = urlsplit(target)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("只支持 http/https 链接")
    if not parsed.netloc:
        raise ValueError("链接缺少主机名")
    return target


@tool
def fetch_url(url: str, max_chars: int = 4000) -> str:
    """读取一个网页或文本接口的正文，返回纯文本（自动去掉脚本与样式）。
    参数 url: 以 http:// 或 https:// 开头的链接。
    参数 max_chars: 返回的最大字符数，默认 4000，上限 8000。
    """
    try:
        target = validated_url(url)
    except ValueError as error:
        return f"无法读取链接：{error}"

    try:
        limit = int(max_chars)
    except (TypeError, ValueError):
        limit = 4000
    limit = max(500, min(limit, MAX_FETCH_CHARS))

    request = Request(
        target,
        headers={
            "User-Agent": FETCH_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        },
    )
    try:
        with urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(MAX_FETCH_BYTES + 1)
    except Exception as error:  # 网络错误种类很多，统一转成可读提示
        return f"读取失败：{type(error).__name__}: {error}"

    if len(raw) > MAX_FETCH_BYTES:
        return f"页面超过 {MAX_FETCH_BYTES // (1024 * 1024)} MB 上限，已放弃读取。"

    charset_match = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    charset = charset_match.group(1) if charset_match else "utf-8"
    try:
        text = raw.decode(charset, errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")

    if "html" in content_type.lower() or text.lstrip()[:1] == "<":
        text = html_to_text(text)

    text = text.strip()
    if not text:
        return "页面没有可读正文（可能是纯前端渲染），换一个来源再试。"
    if len(text) > limit:
        text = text[:limit] + "\n[内容过长，已截断]"
    return text


def _document_output_path(filename: str, extension: str) -> Path:
    name = re.sub(r'[<>:"/\\|?*]', "_", Path(filename).name).strip(" .")
    if name.lower().endswith(extension):
        name = name[:-len(extension)].strip(" .")
    if not name:
        raise ValueError("文件名不能为空。")

    output_directory = Path.home() / "Documents" / app_info.APP_SLUG
    output_directory.mkdir(parents=True, exist_ok=True)
    output_path = output_directory / f"{name}{extension}"
    version = 2
    while output_path.exists():
        output_path = output_directory / f"{name}_{version}{extension}"
        version += 1
    return output_path


@tool
def create_word_document(filename: str, content: str) -> str:
    """生成可由 WPS 文字或 Microsoft Word 打开的 .docx 文档。"""
    try:
        from docx import Document

        output_path = _document_output_path(filename, ".docx")
        document = Document()
        for line in content.splitlines():
            stripped_line = line.strip()
            if stripped_line.startswith("### "):
                document.add_heading(stripped_line[4:], level=3)
            elif stripped_line.startswith("## "):
                document.add_heading(stripped_line[3:], level=2)
            elif stripped_line.startswith("# "):
                document.add_heading(stripped_line[2:], level=1)
            elif stripped_line.startswith(("- ", "* ")):
                document.add_paragraph(stripped_line[2:], style="List Bullet")
            elif stripped_line:
                document.add_paragraph(stripped_line)
        document.save(output_path)
        return f"已生成 WPS/Word 文档：{output_path}"
    except (OSError, ValueError, ImportError) as error:
        return f"生成 WPS/Word 文档失败：{error}"


@tool
def create_excel_document(
    filename: str,
    headers_json: str,
    rows_json: str,
    sheet_name: str = "Sheet1",
) -> str:
    """生成可由 WPS 表格或 Microsoft Excel 打开的 .xlsx 表格。表头和数据行分别传入 JSON 数组。"""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        headers = json.loads(headers_json)
        rows = json.loads(rows_json)
        if not isinstance(headers, list) or not headers or not all(
            isinstance(header, str) for header in headers
        ):
            raise ValueError("headers_json 必须是非空字符串数组。")
        if not isinstance(rows, list) or any(
            not isinstance(row, list) or len(row) > len(headers)
            for row in rows
        ):
            raise ValueError("rows_json 必须是二维数组，且每行列数不能超过表头。")
        if any(
            value is not None and not isinstance(value, (str, int, float, bool))
            for row in rows for value in row
        ):
            raise ValueError("表格单元格仅支持字符串、数字、布尔值或 null。")

        output_path = _document_output_path(filename, ".xlsx")
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = re.sub(r"[\\/*?:\[\]]", "_", sheet_name)[:31] or "Sheet1"
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="365F91")
        for row in rows:
            sheet.append(row + [None] * (len(headers) - len(row)))
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            column_letter = column[0].column_letter
            width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[column_letter].width = min(width + 2, 40)
        workbook.save(output_path)
        workbook.close()
        return f"已生成 Excel/WPS 表格（{len(rows)} 行）：{output_path}"
    except (OSError, ValueError, json.JSONDecodeError, ImportError) as error:
        return f"生成 Excel/WPS 表格失败：{error}"


MEMORY_FILE = app_info.storage_dir() / "memory.json"
_memory_lock = Lock()


def _load_memories() -> list[dict[str, str]]:
    if not MEMORY_FILE.exists():
        return []

    with MEMORY_FILE.open("r", encoding="utf-8") as memory_file:
        memories = json.load(memory_file)
    if not isinstance(memories, list):
        raise ValueError("memory.json 的格式必须是 JSON 数组")
    return memories


def _save_memories(memories: list[dict[str, str]]) -> None:
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_file = MEMORY_FILE.with_name(MEMORY_FILE.name + ".tmp")
    temporary_file.write_text(
        json.dumps(memories, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_file.replace(MEMORY_FILE)


@tool
def remember(content: str) -> str:
    """将用户明确要求记住的信息保存到本地长期记忆。"""
    normalized_content = content.strip()
    if not normalized_content:
        return "记忆内容不能为空。"

    try:
        with _memory_lock:
            memories = _load_memories()
            if any(item.get("content") == normalized_content for item in memories):
                return "这条记忆已经保存过了。"

            memories.append({
                "content": normalized_content,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
            _save_memories(memories)
        return "已保存到长期记忆。"
    except (OSError, json.JSONDecodeError, ValueError) as error:
        return f"保存记忆失败：{error}"


@tool
def recall(query: str = "") -> str:
    """从本地长期记忆中查找信息；query 留空时返回最近的记忆。"""
    try:
        with _memory_lock:
            memories = _load_memories()
    except (OSError, json.JSONDecodeError, ValueError) as error:
        return f"读取记忆失败：{error}"

    if not memories:
        return "当前没有已保存的记忆。"

    normalized_query = query.strip().casefold()
    if normalized_query:
        matches = [
            item for item in memories
            if normalized_query in item.get("content", "").casefold()
        ]
        if not matches:
            return "没有找到与该关键词匹配的记忆。"
    else:
        matches = memories

    results = matches[-20:]
    return "\n".join(
        f"{index}. {item.get('content', '')}"
        for index, item in enumerate(reversed(results), start=1)
    )
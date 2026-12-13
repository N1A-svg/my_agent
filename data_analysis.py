"""数据分析工具：把 data/ 里的 CSV / Excel 变成 SQLite 表，让模型用 SQL 查询并画图。

设计要点：
- 只读：连接打开 `PRAGMA query_only`，SQL 只允许单条 SELECT / WITH
- 有界：返回行数、单元格长度、结果字符数、执行时间都有上限
- 零新依赖：sqlite3 + openpyxl + Pillow 都是环境里现成的，不引入 pandas / matplotlib

表名 = 文件名（小写、非字母数字转下划线），例如 `data/orders.csv` → `orders`。
"""
from __future__ import annotations

import csv
import os
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from langchain_core.tools import tool

import app_info

DATA_DIR_ENV = "DATASCOPE_DATA_DIR"
DB_FILE_NAME = "analysis.db"

MAX_ROWS = 20
MAX_CELL_CHARS = 40
MAX_RESULT_CHARS = 6000
MAX_SQL_CHARS = 2000
MAX_TABLE_COLUMNS = 64
SQL_TIMEOUT_SECONDS = 10.0
CHART_WIDTH = 760
CHART_HEIGHT = 420

_BLOCKED_SQL_KEYWORDS = (
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "attach",
    "detach",
    "pragma",
    "vacuum",
    "replace",
    "reindex",
)

_build_lock = threading.Lock()
_built_signature: tuple | None = None
_database_file: Path | None = None


def data_dir() -> Path:
    """数据集目录：环境变量优先；打包版是 exe 同级的 data/，开发时是项目根 data/。"""
    override = os.getenv(DATA_DIR_ENV, "").strip()
    if override:
        return Path(override)
    if getattr(__import__("sys"), "frozen", False):
        return Path(__import__("sys").executable).resolve().parent / "data"
    return Path(__file__).resolve().parent / "data"


def chart_dir() -> Path:
    """图表输出目录（放临时区，避免污染数据目录）。"""
    base = Path(os.getenv("TEMP") or tempfile.gettempdir()) / f"{app_info.APP_SLUG}-charts"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _table_name(stem: str) -> str:
    cleaned = re.sub(r"[^0-9a-zA-Z_]+", "_", stem).strip("_").lower()
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}" if cleaned else "table_1"
    return cleaned[:48]


def _column_name(name: str, index: int) -> str:
    cleaned = re.sub(r"\s+", "_", (name or "").strip()).strip("_")
    return cleaned[:48] or f"col_{index + 1}"


def _infer_type(values: list[str]) -> str:
    """按列内容猜类型：全是整数 → INTEGER，全是数字 → REAL，否则 TEXT。"""
    sample = [value for value in values if value not in ("", None)]
    if not sample:
        return "TEXT"

    integer_like = True
    float_like = True
    for value in sample:
        try:
            int(value)
            continue
        except ValueError:
            integer_like = False
        try:
            float(value)
        except ValueError:
            float_like = False
            break

    if integer_like:
        return "INTEGER"
    if float_like:
        return "REAL"
    return "TEXT"


def _coerce(value: str, column_type: str):
    if value == "":
        return None
    if column_type == "INTEGER":
        try:
            return int(value)
        except ValueError:
            return None
    if column_type == "REAL":
        try:
            return float(value)
        except ValueError:
            return None
    return value


def _create_table(conn: sqlite3.Connection, table: str, header: list[str], rows: list[list[str]]) -> None:
    columns = [_column_name(name, index) for index, name in enumerate(header)][:MAX_TABLE_COLUMNS]
    if not columns:
        return

    values_by_column = [
        [row[index] if index < len(row) else "" for row in rows] for index in range(len(columns))
    ]
    types = [_infer_type(values) for values in values_by_column]

    quoted = ", ".join(f'"{name}" {type_name}' for name, type_name in zip(columns, types))
    conn.execute(f'DROP TABLE IF EXISTS "{table}"')
    conn.execute(f'CREATE TABLE "{table}" ({quoted})')

    placeholders = ",".join("?" * len(columns))
    payload = [
        tuple(
            _coerce(row[index] if index < len(row) else "", types[index])
            for index in range(len(columns))
        )
        for row in rows
    ]
    conn.executemany(f'INSERT INTO "{table}" VALUES ({placeholders})', payload)


def _read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, [])
        rows = [row for row in reader if any(cell.strip() for cell in row)]
    return header, rows


def _read_excel(path: Path) -> tuple[list[str], list[list[str]]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        rows = []
        header: list[str] = []
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            values = ["" if cell is None else str(cell) for cell in row]
            if index == 0:
                header = values
                continue
            if any(cell.strip() for cell in values):
                rows.append(values)
        return header, rows
    finally:
        workbook.close()


def _build_database(target: Path) -> None:
    """扫描数据目录，把每张表写进一个 SQLite 文件。"""
    directory = data_dir()
    if target.exists():
        target.unlink()

    conn = sqlite3.connect(target)
    try:
        for path in sorted(directory.glob("*.csv")):
            header, rows = _read_csv(path)
            if header:
                _create_table(conn, _table_name(path.stem), header, rows)
        for path in sorted(directory.glob("*.xlsx")):
            header, rows = _read_excel(path)
            if header:
                _create_table(conn, _table_name(path.stem), header, rows)
        conn.commit()
    finally:
        conn.close()


def _data_signature() -> tuple:
    """数据文件指纹：文件名 + 修改时间 + 大小，用来判断要不要重建库。"""
    directory = data_dir()
    if not directory.is_dir():
        return ()
    entries = []
    for path in sorted(directory.glob("*")):
        if path.suffix.lower() not in (".csv", ".xlsx"):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((path.name, int(stat.st_mtime), stat.st_size))
    return tuple(entries)


def _database_path() -> Path | None:
    """确保库是最新的，返回库文件路径；没有数据文件时返回 None。"""
    global _built_signature, _database_file

    signature = _data_signature()
    if not signature:
        return None

    with _build_lock:
        if (
            _built_signature == signature
            and _database_file is not None
            and _database_file.exists()
        ):
            return _database_file

        target = chart_dir().parent / DB_FILE_NAME
        _build_database(target)
        _built_signature = signature
        _database_file = target
        return target


def _open_database() -> sqlite3.Connection | None:
    """每次调用开一个只读连接：SQLite 连接不能跨线程复用。"""
    path = _database_path()
    if path is None:
        return None

    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    return connection


def refresh_datasets() -> None:
    """丢掉缓存的建库状态，下次查询时重建。"""
    global _built_signature, _database_file
    with _build_lock:
        _built_signature = None
        _database_file = None


def _tables(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
    ).fetchall()
    return [row["name"] for row in rows]


def _format_table(columns: list[str], rows: list[tuple]) -> str:
    def cell(value) -> str:
        text = "" if value is None else str(value)
        text = text.replace("|", "\\|").replace("\n", " ")
        return text if len(text) <= MAX_CELL_CHARS else text[: MAX_CELL_CHARS - 1] + "…"

    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    return "\n".join([header, divider, *body])


def validate_sql(sql: str) -> str | None:
    """只放行单条 SELECT / WITH；返回错误文案或 None。"""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        return "SQL 不能为空。"
    if len(text) > MAX_SQL_CHARS:
        return f"SQL 太长（上限 {MAX_SQL_CHARS} 字符）。"
    if ";" in text:
        return "一次只能执行一条语句。"

    first_word = text.split(None, 1)[0].lower()
    if first_word not in ("select", "with"):
        return "只允许 SELECT 查询（只读）。"

    lowered = text.lower()
    for keyword in _BLOCKED_SQL_KEYWORDS:
        if re.search(rf"\b{keyword}\b", lowered):
            return f"查询里不允许出现 {keyword.upper()}。"
    return None


@tool
def list_datasets() -> str:
    """列出当前可查询的数据表（表名、行数、字段数）。分析数据前先用它看有哪些数据。"""
    conn = _open_database()
    if conn is None:
        return f"还没有数据：把 CSV 或 Excel 文件放进 {data_dir()} 后再试。"

    try:
        lines = []
        for table in _tables(conn):
            count = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            columns = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
            lines.append(f"- {table}：{count} 行，{len(columns)} 列")
        return "可查询的数据表：\n" + "\n".join(lines)
    finally:
        conn.close()


@tool
def describe_table(table: str) -> str:
    """查看一张表的字段、类型、空值数量和样例数据。写 SQL 前先用它了解字段。

    参数 table: 表名（list_datasets 里列出的名字）。
    """
    conn = _open_database()
    if conn is None:
        return f"还没有数据：把 CSV 或 Excel 文件放进 {data_dir()} 后再试。"

    try:
        tables = _tables(conn)
        if table not in tables:
            return f"没有这张表。可用表：{'、'.join(tables)}"

        info = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        total = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]

        lines = [f"表 {table}：{total} 行"]
        for column in info:
            name = column["name"]
            nulls = conn.execute(
                f'SELECT COUNT(*) FROM "{table}" WHERE "{name}" IS NULL'
            ).fetchone()[0]
            lines.append(f"- {name}（{column['type']}，空 {nulls} 行）")

        sample = conn.execute(f'SELECT * FROM "{table}" LIMIT 3').fetchall()
        if sample:
            columns = [column["name"] for column in info]
            lines.append("样例：")
            lines.append(_format_table(columns, [tuple(row) for row in sample]))
        return "\n".join(lines)
    finally:
        conn.close()


@tool
def run_sql(sql: str) -> str:
    """对数据表执行只读 SQL 查询（SQLite 语法），返回命中行数和前 20 行结果。

    参数 sql: 单条 SELECT 语句，例如 SELECT region, SUM(amount) FROM orders GROUP BY region。
    """
    error = validate_sql(sql)
    if error:
        return error

    conn = _open_database()
    if conn is None:
        return f"还没有数据：把 CSV 或 Excel 文件放进 {data_dir()} 后再试。"

    try:
        return _execute_query(conn, sql)
    finally:
        conn.close()


def _execute_query(conn: sqlite3.Connection, sql: str) -> str:
    text = sql.strip().rstrip(";").strip()
    deadline = time.monotonic() + SQL_TIMEOUT_SECONDS

    def _abort_if_slow() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(_abort_if_slow, 10000)
    try:
        cursor = conn.execute(text)
        rows = cursor.fetchmany(MAX_ROWS + 1)
        columns = [description[0] for description in cursor.description or []]
    except sqlite3.Error as error:
        return f"SQL 执行失败：{error}"
    finally:
        conn.set_progress_handler(None, 0)

    if not columns:
        return "查询没有返回列，请检查 SQL。"

    total = None
    try:
        total = conn.execute(f"SELECT COUNT(*) FROM ({text})").fetchone()[0]
    except sqlite3.Error:
        total = None

    shown = rows[:MAX_ROWS]
    header = f"共 {total} 行" if total is not None else f"返回 {len(shown)} 行"
    if len(rows) > MAX_ROWS:
        header += f"（只显示前 {MAX_ROWS} 行）"

    result = header + "\n" + _format_table(columns, [tuple(row) for row in shown])
    if len(result) > MAX_RESULT_CHARS:
        result = result[:MAX_RESULT_CHARS] + "\n[结果过长，已截断]"
    return result


def _font(size: int):
    from PIL import ImageFont

    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "arial.ttf"):
        path = Path("C:/Windows/Fonts") / name
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except OSError:
                continue
    return ImageFont.load_default()


def _format_value(value: float) -> str:
    """把数值压成适合图表标注的短文本。"""
    if abs(value) >= 1e8:
        return f"{value / 1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value / 1e4:.1f}万"
    if abs(value) >= 1:
        return f"{value:,.0f}"
    return f"{value:g}"


def _draw_chart(pairs: list[tuple[str, float]], kind: str, title: str, target: Path) -> None:
    from PIL import Image, ImageDraw

    width, height = CHART_WIDTH, CHART_HEIGHT
    margin_left, margin_right, margin_top, margin_bottom = 96, 28, 64, 78

    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font_title = _font(19)
    font_label = _font(12)

    draw.text((margin_left, 18), title or "查询结果", fill="#1b2130", font=font_title)

    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom

    if kind == "pie":
        colors = ["#2f6fdd", "#4c8dff", "#7fb0ff", "#a9c8ff", "#2f8f63", "#6fbf8f", "#c9a227", "#e0a33c"]
        total = sum(value for _, value in pairs) or 1
        start = -90
        legend_x = width - 230
        size = min(plot_height, 250)
        for index, (label, value) in enumerate(pairs[:8]):
            span = 360 * (value / total)
            color = colors[index % len(colors)]
            draw.pieslice(
                (margin_left, margin_top, margin_left + size, margin_top + size),
                start=start,
                end=start + span,
                fill=color,
                outline="white",
            )
            start += span
            draw.text(
                (legend_x, margin_top + index * 26),
                f"{label}  {_format_value(value)}（{value / total:.0%}）",
                fill="#1b2130",
                font=font_label,
            )
        image.save(target)
        return

    values = [value for _, value in pairs]
    peak = max(values) if values else 1
    maximum = (peak if peak > 0 else 1) * 1.18

    # 横向网格线 + 左侧刻度，方便读数值量级
    for step in range(5):
        ratio = step / 4
        y = margin_top + plot_height * (1 - ratio)
        draw.line(
            [(margin_left, y), (width - margin_right, y)],
            fill="#e6ebf3" if step else "#c4ccd9",
            width=1,
        )
        draw.text(
            (margin_left - 78, y - 8),
            _format_value(maximum * ratio),
            fill="#8b94a4",
            font=font_label,
        )

    if kind == "line":
        points = []
        for index, (_, value) in enumerate(pairs):
            x = margin_left + plot_width * (index + 0.5) / max(len(pairs), 1)
            y = margin_top + plot_height * (1 - value / maximum)
            points.append((x, y))
        if len(points) >= 2:
            draw.line(points, fill="#2f6fdd", width=3)
        for x, y in points:
            draw.ellipse((x - 4, y - 4, x + 4, y + 4), fill="#2f6fdd", outline="white")
    else:
        count = max(len(pairs), 1)
        slot = plot_width / count
        bar_width = max(min(slot * 0.58, 64), 6)
        for index, (_, value) in enumerate(pairs):
            x = margin_left + slot * (index + 0.5) - bar_width / 2
            top = margin_top + plot_height * (1 - value / maximum)
            draw.rectangle(
                (x, top, x + bar_width, margin_top + plot_height),
                fill="#4c8dff",
            )
            draw.text(
                (x + bar_width / 2 - 22, top - 17),
                _format_value(value),
                fill="#1b2130",
                font=font_label,
            )

    count = max(len(pairs), 1)
    slot = plot_width / count
    for index, (label, _) in enumerate(pairs):
        text = label if len(label) <= 8 else label[:7] + "…"
        draw.text(
            (margin_left + slot * (index + 0.5) - 22, margin_top + plot_height + 12),
            text,
            fill="#5b6474",
            font=font_label,
        )

    image.save(target)


@tool
def make_chart(sql: str, kind: str = "bar", title: str = "") -> str:
    """把查询结果画成图表并显示在对话里。

    参数 sql: 单条 SELECT，必须返回两列（第一列作为标签，第二列作为数值）；
    kind: bar（柱状）、line（折线）或 pie（饼图）；title: 图表标题。
    例：SELECT region, SUM(amount) FROM orders GROUP BY region ORDER BY 2 DESC
    """
    error = validate_sql(sql)
    if error:
        return error

    normalized_kind = (kind or "bar").strip().lower()
    if normalized_kind not in ("bar", "line", "pie"):
        return "图表类型只支持 bar、line、pie。"

    conn = _open_database()
    if conn is None:
        return f"还没有数据：把 CSV 或 Excel 文件放进 {data_dir()} 后再试。"

    try:
        text = sql.strip().rstrip(";").strip()
        deadline = time.monotonic() + SQL_TIMEOUT_SECONDS

        def _abort_if_slow() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_abort_if_slow, 10000)
        try:
            cursor = conn.execute(text)
            rows = cursor.fetchmany(12)
        except sqlite3.Error as error:
            return f"SQL 执行失败：{error}"
        finally:
            conn.set_progress_handler(None, 0)
    finally:
        conn.close()

    if not rows or len(rows[0]) < 2:
        return "画图需要至少两列（标签 + 数值），请检查 SQL。"

    pairs = []
    for row in rows:
        label = row[0]
        try:
            value = float(row[1])
        except (TypeError, ValueError):
            continue
        pairs.append((str(label), value))

    if not pairs:
        return "查询结果里没有可画的数值列。"

    target = chart_dir() / f"chart_{time.strftime('%Y%m%d_%H%M%S')}_{len(pairs)}.png"
    _draw_chart(pairs, normalized_kind, title, target)

    preview = "\n".join(
        f"- {label}：{_format_value(value)}" for label, value in pairs[:10]
    )
    return f"[图表] {target}\n{preview}"

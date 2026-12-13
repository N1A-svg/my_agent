from pathlib import Path
from functools import lru_cache


SUPPORTED_EXTENSIONS = {
    ".txt", ".md", ".csv", ".docx", ".xlsx", ".pdf",
    ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp",
}
MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_CHARS = 30000
MAX_TOTAL_CONTEXT_CHARS = 60000


def extract_file_text(file_path: str | Path) -> str:
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件格式：{suffix or '无扩展名'}")
    if not path.is_file():
        raise ValueError(f"文件不存在：{path}")
    if path.stat().st_size > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"文件超过 20 MB 限制：{path.name}")

    if suffix in {".txt", ".md", ".csv"}:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
    elif suffix == ".docx":
        text = _extract_word_document(path)
    elif suffix == ".xlsx":
        text = _extract_spreadsheet(path)
    elif suffix == ".pdf":
        text = _extract_pdf(path)
    else:
        text = _extract_image(path)

    text = text.strip()
    if len(text) > MAX_EXTRACTED_CHARS:
        text = text[:MAX_EXTRACTED_CHARS] + "\n[文件内容超出长度限制，已截断]"
    return text or "未识别到可读取文本。"


def _extract_word_document(path: Path) -> str:
    from docx import Document

    document = Document(path)
    lines = [paragraph.text for paragraph in document.paragraphs if paragraph.text]
    for table in document.tables:
        for row in table.rows:
            lines.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(lines)


def build_attachment_context(file_paths: list[str]) -> str:
    sections = []
    remaining = MAX_TOTAL_CONTEXT_CHARS

    for file_path in file_paths:
        path = Path(file_path)
        text = extract_file_text(path)
        heading = f"【附件：{path.name}】\n"
        available = remaining - len(heading)
        if available <= 0:
            sections.append("[附件内容达到总长度限制，其余附件未包含]")
            break

        sections.append(heading + text[:available])
        remaining -= len(heading) + min(len(text), available)
        if len(text) > available:
            sections.append("[附件内容达到总长度限制，已截断]")
            break

    return "\n\n".join(sections)


def _extract_spreadsheet(path: Path) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    lines = []
    remaining = MAX_EXTRACTED_CHARS
    truncated = False
    try:
        for sheet in workbook.worksheets:
            heading = f"工作表：{sheet.title}"
            lines.append(heading)
            remaining -= len(heading)
            if remaining <= 0:
                truncated = True
                break

            for row in sheet.iter_rows(values_only=True):
                row_text = "\t".join("" if value is None else str(value) for value in row)
                if not row_text.strip():
                    continue
                if len(row_text) > remaining:
                    # 只有真正被截掉内容才标记；恰好填满预算不算截断
                    if remaining > 0:
                        lines.append(row_text[:remaining])
                    truncated = True
                    remaining = 0
                    break
                lines.append(row_text)
                remaining -= len(row_text)
            if truncated:
                break
    finally:
        workbook.close()

    if truncated:
        lines.append("[文件内容超出长度限制，已截断]")
    return "\n".join(lines)


def _extract_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(path)
    return "\n".join(
        text
        for page in reader.pages
        if (text := page.extract_text())
    )


def _extract_image(path: Path) -> str:
    results, _elapsed = _get_ocr_engine()(str(path))
    if not results:
        return ""
    return "\n".join(
        str(item[1])
        for item in results
        if isinstance(item, (list, tuple)) and len(item) > 1 and item[1]
    )


@lru_cache(maxsize=1)
def _get_ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()
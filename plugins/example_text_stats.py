"""示例插件：统计文本的字数、字符数与行数。

复制这个文件改名即可作为自己插件的起点；不需要时可以在主界面
「🧩 插件」对话框里取消勾选，或把文件名改成以 `_` 开头来停用。
"""
from langchain_core.tools import tool

PLUGIN_NAME = "文本统计"
PLUGIN_VERSION = "1.0"
PLUGIN_DESCRIPTION = "示例插件：统计文本的字符数、非空白字符数、行数和词数。"


@tool
def count_text_stats(text: str) -> str:
    """统计一段文本的字符数、非空白字符数、行数和词数。参数 text 为要统计的文本。"""
    if not isinstance(text, str):
        return "参数 text 必须是字符串。"
    line_count = len(text.splitlines()) or 1
    return (
        f"字符数：{len(text)}\n"
        f"非空白字符数：{sum(1 for char in text if not char.isspace())}\n"
        f"行数：{line_count}\n"
        f"词数：{len(text.split())}"
    )


def register(context):
    """把本插件的工具交给主程序。"""
    return [count_text_stats]

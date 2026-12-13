# 插件说明

把 `.py` 文件放进这个目录，重启应用即可让模型多出一批可调用的工具。

- 开发运行时读取项目根的 `plugins/`。
- 打包后读取 **exe 同级** 的 `plugins/` 目录（首次启动会自动创建）。
- 文件名以 `.` 或 `_` 开头的会被忽略，可以这样临时停用某个插件。
- 启用/停用也可以在主界面「🧩 插件」对话框里勾选，状态保存在 `plugins.json`
  （打包版存在 `%APPDATA%\DeepSeekDesktopAssistant\plugins.json`）。

## 插件写法

```python
from langchain_core.tools import tool

PLUGIN_NAME = "文本统计"          # 可选，对话框里的显示名
PLUGIN_VERSION = "1.0"           # 可选
PLUGIN_DESCRIPTION = "一句话说明"  # 可选


@tool
def count_words(text: str) -> str:
    """统计一段文本的词数。参数 text 为要统计的文本。"""
    return f"词数：{len(text.split())}"


def register(context):
    """返回一个工具，或工具列表。context 提供 key/path/plugin_dir/app_dir。"""
    return [count_words]
```

## 约定与限制

- `register(context)` 是唯一必需的入口，返回值必须是 `@tool` 装饰后的工具（或它们的列表）。
- 工具名不能和内置工具（calculate、tavily_search、create_word_document 等）或别的插件重名，
  重名的插件会显示为加载失败。
- 每个插件在独立模块里加载，加载失败只影响它自己；错误原因显示在「🧩 插件」对话框。
- 插件运行在主进程里：它可以自由读写文件、联网。**装插件等于信任它做任何事**，只装你信得过的代码。
- 插件代码会在启动时执行一次；改动文件后，在对话框点「重新扫描」即可重新加载，不必重启。

## 安全提示

插件不受 `execute_python_code` 的 AST 白名单约束，也不做任何沙箱。这是有意的设计：
插件是用户自己安装的、值得信任的扩展。请不要从不明来源复制插件文件。

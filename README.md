# 数析 DataScope

一个面向**数据分析**的 Windows 桌面智能体：用自然语言提问，自动翻译成 SQL 查询底层数据，
给出结论、表格和图表。界面用 PySide6，智能体用 LangChain/LangGraph，模型可选 DeepSeek 或 OpenAI。

## 界面预览

深色主题：

![深色主题](docs/images/main-dark.png)

浅色主题：

![浅色主题](docs/images/main-light.png)

设置面板（模型、生成参数、联网搜索状态、主题、插件市场）：

![设置面板](docs/images/settings.png)

## 数据分析（核心功能）

把 CSV / Excel 放进 `data/`（打包版是 exe 同级的 `data/`），直接问就行：

> "各区域销售额排名如何？画个柱状图"
> "哪个月销售额最高？"
> "数码品类占整体销售额多少？"

智能体的执行链路固定为 **先看表结构 → 再写 SQL → 查真实数据 → 出结论/图表**：

| 工具 | 作用 |
|---|---|
| `list_datasets` | 列出可查询的表、行数、字段数 |
| `describe_table` | 查看字段、类型、空值率、样例数据 |
| `run_sql` | 只读 SQLite 查询，返回总行数 + 前 20 行 |
| `make_chart` | 把查询结果画成柱状/折线/饼图，图片直接显示在对话里 |

安全与边界：连接只读（`PRAGMA query_only`）、只允许单条 `SELECT`/`WITH`、写操作关键字全部拒绝、
执行超时 10 秒、结果行数与字符数都有上限。

本地数据查不到时（字段不存在、结果为空、问的是外部事实），智能体会**主动联网搜索**补充，
并注明来源；本地能查到的数字始终以数据库为准。不想要联网可以点顶栏「🌐 搜索」关掉。

仓库自带一份演示数据 `data/orders.csv`（2400 行电商订单，字段见 `data/README.md`）。

## 功能

| 能力 | 说明 |
|---|---|
| 多轮对话 | 会话列表、重命名、删除、**侧边栏搜索**；关窗后对话自动恢复 |
| 回答渲染 | 助手回答按 **Markdown** 显示：标题、粗体、列表、代码块、表格、链接 |
| 生成控制 | **重新生成**最后一个回答、**停止**正在生成的回答 |
| 消息操作 | 在任意消息上右键：复制这条、编辑并重发、从这里重新回答、删除这条、从这里截断 |
| 界面 | 暗色主题、消息卡片与间距、按钮分层（主/次/幽灵）、顶部会话标题与状态点、细滚动条 |
| 对话导出 | 整段对话导出为 **Markdown** 或 **Word**，工具调用记录一并保留 |
| 对话内查找 | `Ctrl+F` 在当前对话里查找并逐个跳转，显示「第 n/m 处」 |
| 工具调用详情 | 每次工具调用的参数与返回摘要以灰字留在对话里（也会导出） |
| 快捷操作 | 常用提问面板、Ctrl+V 粘贴截图、快捷键（见下） |
| 模型切换 | 顶栏选择 DeepSeek / ChatGPT (OpenAI)，每个对话记住各自用的模型 |
| 生成参数 | 设置里可选填温度（0~2）与最大输出 token，留空用模型默认值 |
| 外观主题 | 深色 / 浅色一键切换，窗口图标跟着换 |
| 联网搜索 | `tavily_search`（新闻、天气、实时价格）；顶栏「🌐 搜索」可随时开关 |
| 网页正文 | `fetch_url` 读取指定链接的正文，不只是搜索摘要 |
| 文件解析 | 文本 / Markdown / CSV / Word / Excel / PDF / 图片 OCR，单个 20 MB 以内 |
| 图片理解 | 配置 `OPENAI_API_KEY` 时用视觉模型；否则自动回退 OCR |
| 计算与代码 | `calculate`（AST 白名单，只做数学）+ `execute_python_code`（受限执行） |
| 文档生成 | `create_word_document` / `create_excel_document`，保存到「文档\DataScope」 |
| 长期记忆 | `remember` / `recall`，跨启动保存用户明确要求记住的内容 |
| 工具插件 | `plugins/` 放 `.py` 即扩展工具，带「🧩 插件」对话框查看/启停 |
| 自动更新 | HTTPS 清单 + SHA-256 校验 + PowerShell 自替换（需自建清单） |

## 快速开始

```powershell
# 1. 虚拟环境
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 配置密钥
#    在项目根建 .env，至少填 DeepSeek：
#    DEEPSEEK_API_KEY=sk-...
#    TAVILY_API_KEY=tvly-...        # 联网搜索需要

# 3. 运行
.\.venv\Scripts\python.exe main.py
```

也可以复制 `.env` 到别处；程序会从 exe 所在目录向上逐级查找 `.env`（打包版同样适用）。

### 环境变量

可以直接复制 `.env.example` 改成 `.env` 再填写。

| 变量 | 必需 | 用途 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 是（用 DeepSeek 时） | DeepSeek 对话 |
| `TAVILY_API_KEY` | 否 | 联网搜索工具 |
| `OPENAI_API_KEY` | 否 | ChatGPT 提供方、图片视觉理解 |
| `CUSTOM_BASE_URL` / `CUSTOM_MODEL` / `CUSTOM_API_KEY` | 否 | 自定义 OpenAI 兼容接口（见下） |
| `DEEPSEEK_ASSISTANT_UPDATE_MANIFEST_URL` | 否 | 自动更新清单地址（HTTPS） |

### 自定义接口（OpenAI 兼容）

在「⚙️ 设置」里填三项，就能把模型换成任意 OpenAI 兼容后端（vLLM、Ollama、LM Studio、
OpenRouter、公司内网网关等）。保存后顶栏下拉框会多出「自定义接口（模型名）」，
可以随时切回 DeepSeek：

| 字段 | 环境变量 | 说明 |
|---|---|---|
| 接口地址 | `CUSTOM_BASE_URL` | 到 `/v1` 为止，例如 `http://localhost:11434/v1` |
| 模型名称 | `CUSTOM_MODEL` | 服务暴露的模型 id，例如 `qwen2.5`、`gpt-4o-mini` |
| 接口 Key | `CUSTOM_API_KEY` | 本地服务通常留空，客户端会用占位值 |

下拉框里只出现「已经配置好」的提供方；配置写在 `.env` 里，改完立即生效，不需要重启。
接本地服务时也可以直接把这三项写进 `.env`，效果一样。

### 生成参数

「⚙️ 设置」里可以选填温度（0~2，越低越稳定）和最大输出 token，留空就用模型默认值；
对应 `.env` 的 `DEEPSEEK_ASSISTANT_TEMPERATURE` / `DEEPSEEK_ASSISTANT_MAX_TOKENS`。
参数只在你填了的时候才发给模型，避免不兼容的自定义后端直接报错。

### 按对话记住模型

顶栏下拉框的选择跟着**当前对话**走：在 A 对话切到 ChatGPT，新开 B 对话用 DeepSeek，
切回 A 时自动恢复成 ChatGPT。选择会随对话一起存进 `conversations.json`。

### 外观主题

「⚙️ 设置」→「外观:」可以在深色 / 浅色之间切换，**立即生效**并记住选择
（存在 QSettings，不写 `.env`）。窗口图标会跟着换：深色用白色气泡、浅色用蓝色气泡。

因为消息里的颜色是在渲染时写进 HTML 的，切换主题会自动重绘一次当前对话。
两套调色板都在 [ui/theme.py](ui/theme.py) 的 `DARK` / `LIGHT` 里，键名完全一致，
加第三套只需要再写一个字典。

## 快捷键

| 快捷键 | 作用 |
|---|---|
| `Ctrl+N` | 新建对话 |
| `Ctrl+F` | 在当前对话中查找（`Esc` 关闭查找条） |
| `Ctrl+Shift+F` | 聚焦会话列表搜索框 |
| `Ctrl+R` | 重新生成最后一个回答 |
| `Esc` | 关闭查找条；没有查找条时停止正在生成的回答 |

另外：输入框里 `Ctrl+V` 如果剪贴板是截图，会直接加成图片附件；
窗口大小/位置会自动记住。

## 消息操作

在聊天区任意消息上**右键**：

| 菜单项 | 作用 |
|---|---|
| 复制这条消息 | 只复制这一条的原文 |
| 编辑并重发（仅用户消息） | 改完内容后，用它重新提问（这条及其后的消息会被替换） |
| 从这里重新回答（仅助手消息） | 退回它对应的提问，重新生成 |
| 删除这条消息 | 只删这一条，保留上下文其余部分 |
| 从这里截断（含之后） | 删掉这条及其后的全部消息，相当于回滚到该点 |

不在消息上右键时，仍保留系统默认菜单（复制选中文本、全选等）。

工具调用会以灰字插在对话里，形如：

```
🔧 count_text_stats({"text": "你好 hello world"}) → 字符数：14 非空白字符数：12 行数：1 词数：3
```

这些记录会随对话一起保存和导出，但**不会**发给模型当上下文（只有你和助手的文字会进上下文）。

## 插件

把 `.py` 文件放进 `plugins/`（开发时项目根，打包版是 **exe 同级** 目录），定义：

```python
from langchain_core.tools import tool

def register(context):
    @tool
    def my_tool(text: str) -> str:
        """工具说明，模型据此决定何时调用。"""
        return text
    return [my_tool]
```

重启或点「🧩 插件」→「重新扫描」即可生效；勾选状态存在 `plugins.json`。
详细约定见 [plugins/README.md](plugins/README.md)，示例见 [plugins/example_text_stats.py](plugins/example_text_stats.py)。
插件是任意 Python 代码，装插件等于信任它。

### 插件市场

「🧩 插件」→「浏览插件市场…」可以列出远程索引里的插件并一键安装/更新/卸载。
地址在「⚙️ 设置」的「插件市场地址」里填，或写进 `.env` 的 `PLUGIN_MARKET_URL`。

自己托管市场只需要两个东西：一个静态 JSON 索引 + 一堆 `.py` 文件（任意静态托管都行）：

```json
{
  "plugins": [
    {
      "id": "text_stats",
      "name": "文本统计",
      "version": "1.1.0",
      "description": "统计字符/词数",
      "author": "dsh",
      "url": "https://example.com/plugins/text_stats-1.1.0.py",
      "sha256": "64 位小写十六进制",
      "min_app_version": "1.2.0"
    }
  ]
}
```

生成 sha256：`Get-FileHash .\text_stats-1.1.0.py -Algorithm SHA256`。

客户端的约束：只接受 HTTPS（本地 localhost 例外）、必须匹配 SHA-256、单文件 ≤ 512 KB、
索引 ≤ 512 KB、id 只能是 `[a-z0-9_-]`；安装时只写文件不执行代码，执行发生在下次加载插件时。
`min_app_version` 高于当前版本的插件会禁用安装按钮并提示升级应用。

## 打包

用 PyInstaller 的 onedir 模式打成 `DataScope.exe`（含 `_internal`），再把 `plugins\*.py`
和 README 复制到 exe 同级——插件加载器读的是 exe 同级目录，PyInstaller 的 datas 会进 `_internal`，
所以这一步不能省。

## 自动更新

更新包是一个 zip + 一份清单。流程：

1. 升 `updater.py` 里的 `APP_VERSION`（格式 `1.2.3`）。
2. 打包后把整个 `DataScope` 目录（exe + `_internal` + `plugins`）压成 zip。
3. 上传后写清单：

```json
{
  "version": "1.1.0",
  "url": "https://example.com/app-1.1.0.zip",
  "sha256": "64位小写十六进制",
  "notes": "更新说明"
}
```

4. 客户端设置 `DEEPSEEK_ASSISTANT_UPDATE_MANIFEST_URL` 指向清单。

客户端只接受 HTTPS、校验 SHA-256、拒绝 zip 里的绝对路径/符号链接/越界路径，
替换失败会自动回滚到旧版本。清单版本号必须**大于** `APP_VERSION`，否则静默跳过。

## 排查问题

- 出错日志：`%APPDATA%\DataScope\error.log`（开发时是项目根 `error.log`），
  超过 1 MB 滚动为 `error.log.1`；设置对话框里的「打开错误日志目录」可直接跳转。
- 插件加载失败：状态栏提示失败数量，详情看「🧩 插件」对话框。
- 对话历史：`%APPDATA%\DataScope\conversations.json`。
- 没有配置 Key：启动时状态栏会提示，点「⚙️ 设置」填写即可，无需重启。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

覆盖工具安全（AST 白名单、逃逸拦截）、文件解析、插件加载与启停、对话持久化、
上下文拼装、工具异常降级、版本号格式等。

## 目录

```
main.py                 应用入口（创建 QApplication、套主题、设图标、打开窗口）
ui/                     界面层：worker.py、theme.py、dialogs.py、main_window.py
                        markdown.py（回答渲染）、widgets.py（粘贴截图）、presets.py（常用提问）
                        icon.py（窗口图标）
assets/                 应用图标：icon.png（256×256）、icon.ico（多尺寸）
agent.py                模型装配、工具清单、提示词注入、消息拼装、工具异常中间件
data_analysis.py        数据分析工具：CSV/Excel → SQLite、只读 SQL、图表绘制
data/                   演示数据集：orders.csv（2400 行电商订单）+ README
app_info.py             应用身份（名称、exe 名、数据目录、旧目录迁移）
tools.py                内置工具（计算/时间/文件/图像/代码/文档/记忆）
plugin_system.py        插件发现与隔离加载
conversation_store.py   会话持久化（JSON）
error_log.py            运行期错误日志（滚动写盘）
file_processing.py      文本/Office/PDF/图片文本抽取
updater.py              自动更新（清单、校验、替换）
prompts.py              系统提示词
plugins/                插件目录（exe 同级生效）
tests/                  单元与集成测试
scripts/                推送前密钥自检 + pre-push 钩子安装
```

## 安全说明

- `calculate` 用 AST 白名单求值，只接受数字与少量函数，**不接受 `eval`**。
- `execute_python_code` 在进程内执行，靠 AST 白名单收窄可达面（禁止下划线名称/属性、
  `__` 字面量、`while`、非白名单导入），这是护栏而非沙箱。
- 插件不受上述限制，可读写文件、联网。
- API Key 以明文存在 `.env`（可用系统环境变量替代），`memory.json` / `conversations.json`
  只存在本机。
- **仓库里只放 `.env.example`**：`.env`、对话历史、日志都已在 `.gitignore` 里排除，
  请不要把真实 Key 提交到 GitHub；一旦误提交，立刻去平台吊销并换新 Key。

### 推送前自检

`git add` 之后、`commit` 之前跑一次，会检查：不该提交的文件（`.env`、会话、日志、打包产物）、
真实 Key 值有没有出现在要提交的内容里、常见密钥格式（`sk-` / `tvly-` / 私钥头等）、超大文件。

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1           # 检查暂存区
powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1 -Worktree # 还没 init 时扫工作区
powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1 -All      # 检查 HEAD 全量（首次推送）
```

有问题会列出文件与行号并返回退出码 1；通过了才推送。

**装成 git 钩子**（推送时自动检查，发现问题直接中断）：

```powershell
git init -b main
powershell -ExecutionPolicy Bypass -File scripts\install_hooks.ps1   # 装 pre-push 钩子
# 之后：git push 会自动跑检查；临时跳过用 git push --no-verify 或 SKIP_PUSH_CHECK=1
```

钩子装在 `.git\hooks\`（不随仓库分发），换机器或重新 clone 后要再跑一次 `install_hooks.ps1`。

## 已知限制

- 每次只把最近 40 条消息带进模型上下文，单个对话最多存 400 条。
- 对话历史在本机 JSON 里，不支持多设备同步。
- 自动更新需要你自建 HTTPS 清单与安装包托管。
- 仅 Windows 打包版支持自动替换（依赖 PowerShell）。

## 开源协议

[MIT](LICENSE) © 2026 DataScope authors

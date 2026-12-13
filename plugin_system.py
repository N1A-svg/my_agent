"""插件系统：从 plugins/ 目录加载工具插件。

插件是 plugins/ 下的一个 .py 文件（或含 __init__.py 的子目录），需要定义
`register(context)`，返回一个或多个 LangChain 工具（用 @tool 装饰后的对象）：

    PLUGIN_NAME = "文本统计"          # 可选，显示名称
    PLUGIN_VERSION = "1.0"           # 可选
    PLUGIN_DESCRIPTION = "一句话说明"  # 可选

    @tool
    def my_tool(text: str) -> str:
        \"\"\"工具说明，模型据此判断什么时候调用。\"\"\"
        return text

    def register(context):
        return [my_tool]

`context` 提供 key / path / plugin_dir / app_dir。每个插件在独立的模块命名空间里
加载：单个插件报错只会记录到主界面「🧩 插件」对话框，不影响其他插件和主程序。

注意：插件就是任意 Python 代码，装一个插件等于允许它做它能做的任何事。
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import app_info

PLUGIN_DIR_NAME = "plugins"
CONFIG_FILE_NAME = "plugins.json"
PLUGIN_FILE_SUFFIX = ".py"


class PluginError(Exception):
    """插件内容不符合约定时抛出，用于给用户可读的提示。"""


def application_directory() -> Path:
    """开发时是项目根目录，打包后是 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def default_config_path() -> Path:
    """插件启停状态的存放位置：打包后放 %APPDATA%，开发时放项目根。"""
    return app_info.storage_dir() / CONFIG_FILE_NAME


@dataclass
class PluginContext:
    """传给 register(context) 的上下文。"""

    key: str
    path: Path
    plugin_dir: Path
    app_dir: Path


@dataclass
class PluginRecord:
    """一个插件的加载结果。error 非空表示加载失败。"""

    key: str
    name: str
    version: str = ""
    description: str = ""
    path: Path | None = None
    tools: list = field(default_factory=list)
    error: str = ""
    enabled: bool = True

    @property
    def ok(self) -> bool:
        return not self.error


def _describe_error(error: BaseException) -> str:
    if isinstance(error, PluginError):
        return str(error)
    return f"{type(error).__name__}: {error}"


class PluginManager:
    """扫描、加载并管理插件。一个实例对应一个插件目录与一份启停配置。"""

    def __init__(self, plugin_dir: Path | None = None, config_path: Path | None = None):
        self._plugin_dir = Path(plugin_dir) if plugin_dir else application_directory() / PLUGIN_DIR_NAME
        self._config_path = Path(config_path) if config_path else default_config_path()
        self._records: list[PluginRecord] = []
        self._cache: dict[str, tuple[tuple[int, int], PluginRecord]] = {}
        self._disabled: set[str] = self._read_disabled()
        self._lock = threading.RLock()

    @property
    def plugin_dir(self) -> Path:
        return self._plugin_dir

    @property
    def config_path(self) -> Path:
        return self._config_path

    def ensure_dir(self) -> Path:
        try:
            self._plugin_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return self._plugin_dir

    # ---------- 启停配置 ----------

    def _read_disabled(self) -> set[str]:
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        disabled = data.get("disabled") if isinstance(data, dict) else None
        if not isinstance(disabled, list):
            return set()
        return {item for item in disabled if isinstance(item, str)}

    def _write_disabled(self) -> bool:
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_file = self._config_path.with_suffix(".json.tmp")
            temporary_file.write_text(
                json.dumps({"disabled": sorted(self._disabled)}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary_file.replace(self._config_path)
        except OSError:
            return False
        return True

    def is_enabled(self, key: str) -> bool:
        return key not in self._disabled

    def set_enabled(self, key: str, enabled: bool) -> bool:
        """记录启停状态；写盘失败时返回 False（当前运行期间仍然生效）。"""
        with self._lock:
            if enabled:
                self._disabled.discard(key)
            else:
                self._disabled.add(key)
            for record in self._records:
                if record.key == key:
                    record.enabled = enabled
            return self._write_disabled()

    # ---------- 扫描与加载 ----------

    def records(self) -> list[PluginRecord]:
        with self._lock:
            return list(self._records)

    def scan(self) -> list[PluginRecord]:
        """扫描插件目录。未改动的插件复用上次的加载结果，不会重复执行其代码。"""
        self.ensure_dir()
        with self._lock:
            records: list[PluginRecord] = []
            claimed: set[str] = set()
            discovered = self._discover()
            seen_keys = set()

            for path in discovered:
                key = path.name
                seen_keys.add(key)
                stat_key = self._stat_key(path)
                cached = self._cache.get(key)
                if cached and cached[0] == stat_key:
                    record = cached[1]
                    record.enabled = self.is_enabled(key)
                    claimed.update(tool.name for tool in record.tools)
                    records.append(record)
                    continue

                record = self._load_one(path, claimed)
                self._cache[key] = (stat_key, record)
                records.append(record)

            for key in list(self._cache):
                if key not in seen_keys:
                    del self._cache[key]

            self._records = records
            return list(records)

    def tools(self) -> list:
        """当前已启用且加载成功的插件工具。"""
        with self._lock:
            result = []
            seen: set[str] = set()
            for record in self._records:
                if not record.enabled or not record.ok:
                    continue
                for tool in record.tools:
                    if tool.name in seen:
                        continue
                    seen.add(tool.name)
                    result.append(tool)
            return result

    @staticmethod
    def _stat_key(path: Path) -> tuple[int, int]:
        try:
            stat = path.stat()
        except OSError:
            return (0, 0)
        if path.is_dir():
            try:
                stat = (path / "__init__.py").stat()
            except OSError:
                return (0, 0)
        return (int(stat.st_mtime_ns), int(stat.st_size))

    def _discover(self) -> list[Path]:
        try:
            entries = sorted(self._plugin_dir.iterdir(), key=lambda item: item.name.casefold())
        except OSError:
            return []

        found: list[Path] = []
        for entry in entries:
            if entry.name.startswith((".", "_")):
                continue
            try:
                if entry.is_file() and entry.suffix.lower() == PLUGIN_FILE_SUFFIX:
                    found.append(entry)
                elif entry.is_dir() and (entry / "__init__.py").is_file():
                    found.append(entry)
            except OSError:
                continue
        return found

    def _load_one(self, path: Path, claimed_names: set[str]) -> PluginRecord:
        key = path.name
        record = PluginRecord(
            key=key,
            name=path.stem,
            path=path,
            enabled=self.is_enabled(key),
        )
        try:
            module = self._import_plugin(path)
        except (Exception, SystemExit) as error:
            record.error = _describe_error(error)
            return record
        except BaseException as error:  # 插件里 os._exit / KeyboardInterrupt 之类的兜底
            record.error = _describe_error(error)
            return record

        try:
            custom_name = getattr(module, "PLUGIN_NAME", None)
            if isinstance(custom_name, str) and custom_name.strip():
                record.name = custom_name.strip()
            custom_version = getattr(module, "PLUGIN_VERSION", None)
            if isinstance(custom_version, str) and custom_version.strip():
                record.version = custom_version.strip()
            custom_description = getattr(module, "PLUGIN_DESCRIPTION", None)
            if isinstance(custom_description, str) and custom_description.strip():
                record.description = custom_description.strip()

            register = getattr(module, "register", None)
            if not callable(register):
                raise PluginError("插件缺少 register(context) 函数")

            context = PluginContext(
                key=key,
                path=path,
                plugin_dir=self._plugin_dir,
                app_dir=application_directory(),
            )
            produced = register(context)
            tools = self._normalize_tools(produced)

            for tool in tools:
                tool_name = tool.name
                if tool_name in claimed_names:
                    raise PluginError(f"工具名与已有工具重复：{tool_name}")
            claimed_names.update(tool.name for tool in tools)
            record.tools = tools
        except (Exception, SystemExit) as error:
            record.error = _describe_error(error)
            record.tools = []
        return record

    @staticmethod
    def _normalize_tools(produced) -> list:
        if produced is None:
            return []
        candidates = list(produced) if isinstance(produced, (list, tuple)) else [produced]

        tools = []
        for candidate in candidates:
            if not callable(getattr(candidate, "invoke", None)):
                raise PluginError("register() 必须返回用 @tool 装饰的工具，或它们的列表")
            name = getattr(candidate, "name", None)
            if not isinstance(name, str) or not name.strip():
                raise PluginError("插件工具缺少 name")
            tools.append(candidate)
        return tools

    @staticmethod
    def _import_plugin(path: Path):
        module_name = "_dsh_plugin_" + re.sub(r"\W+", "_", path.stem)
        if path.is_dir():
            spec = importlib.util.spec_from_file_location(
                module_name,
                path / "__init__.py",
                submodule_search_locations=[str(path)],
            )
        else:
            spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise PluginError("无法加载插件（文件类型不支持）")

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        return module


plugin_manager = PluginManager()


def get_plugin_tools() -> list:
    """给 agent 用：当前启用且加载成功的插件工具。"""
    return plugin_manager.tools()

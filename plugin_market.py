"""插件市场：从 HTTPS 索引拉取插件清单，校验后安装到本地 plugins 目录。

索引是一个 JSON 文件：

    {
      "plugins": [
        {
          "id": "text_stats",
          "name": "文本统计",
          "version": "1.1.0",
          "description": "统计字符/词数",
          "author": "dsh",
          "url": "https://example.com/plugins/text_stats-1.1.0.py",
          "sha256": "<64 位小写十六进制>",
          "min_app_version": "1.2.0"
        }
      ]
    }

安装只做三件事：地址必须是 HTTPS、内容必须匹配 SHA-256、原子写入
`plugins/<id>.py`。它不会执行下载到的代码——执行发生在下次加载插件时，
和手工把文件放进 plugins 目录完全一样（也就是：装插件等于信任它）。
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from updater import APP_VERSION, _version_key

ENV_MARKET_URL = "PLUGIN_MARKET_URL"

MAX_INDEX_BYTES = 512 * 1024
MAX_PLUGIN_BYTES = 512 * 1024
REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "DeepSeekDesktopAssistant/1.8 (+plugin-market)"

PLUGIN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class MarketError(Exception):
    """市场操作失败（网络、格式、校验）时抛出，消息可直接展示给用户。"""


@dataclass(frozen=True)
class MarketPlugin:
    id: str
    name: str
    version: str
    url: str
    sha256: str
    description: str = ""
    author: str = ""
    min_app_version: str = ""

    @property
    def file_name(self) -> str:
        return f"{self.id}.py"

    def requires_newer_app(self) -> bool:
        """插件要求的最低应用版本是否高于当前版本。"""
        if not self.min_app_version:
            return False
        try:
            return _version_key(self.min_app_version) > _version_key(APP_VERSION)
        except ValueError:
            return False


def market_url() -> str:
    """当前配置的插件市场地址（没有就是空串）。"""
    return os.getenv(ENV_MARKET_URL, "").strip()


def validate_plugin_source(url: str, what: str = "地址") -> str:
    """只接受 HTTPS；本地 localhost 的 http 留给调试与测试。"""
    target = (url or "").strip()
    if not target:
        raise MarketError(f"{what}不能为空")
    parsed = urlsplit(target)
    if parsed.scheme == "https" and parsed.netloc:
        return target
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return target
    raise MarketError(f"{what}必须是 HTTPS 链接（本地 localhost 除外）")


def parse_catalog(text: str) -> list[MarketPlugin]:
    """解析索引 JSON；格式不对的条目跳过，一条都没有才算失败。"""
    try:
        data = json.loads(text)
    except ValueError as error:
        raise MarketError(f"索引不是合法 JSON：{error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        raise MarketError("索引格式错误：缺少 plugins 数组")

    plugins: list[MarketPlugin] = []
    seen: set[str] = set()

    for raw in data["plugins"]:
        if not isinstance(raw, dict):
            continue

        plugin_id = str(raw.get("id", "")).strip()
        name = str(raw.get("name", "")).strip()
        version = str(raw.get("version", "")).strip()
        url = str(raw.get("url", "")).strip()
        digest = str(raw.get("sha256", "")).strip().lower()

        if not PLUGIN_ID_PATTERN.match(plugin_id) or plugin_id in seen:
            continue
        if not name or not version:
            continue
        try:
            _version_key(version)
        except ValueError:
            continue
        try:
            validate_plugin_source(url, "插件下载地址")
        except MarketError:
            continue
        if not SHA256_PATTERN.match(digest):
            continue

        seen.add(plugin_id)
        plugins.append(
            MarketPlugin(
                id=plugin_id,
                name=name,
                version=version,
                url=url,
                sha256=digest,
                description=str(raw.get("description", "")).strip(),
                author=str(raw.get("author", "")).strip(),
                min_app_version=str(raw.get("min_app_version", "")).strip(),
            )
        )

    if not plugins:
        raise MarketError("索引里没有可用的插件条目（检查 id / 版本号 / 下载地址 / sha256）")
    return plugins


def fetch_catalog(url: str, opener=None) -> list[MarketPlugin]:
    """下载并解析索引。opener 便于测试注入。"""
    target = validate_plugin_source(url, "插件市场地址")
    opener = opener or urlopen

    request = Request(target, headers={"User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read(MAX_INDEX_BYTES + 1)
    except Exception as error:  # 网络错误种类很多，统一转成可读提示
        raise MarketError(f"无法访问插件市场：{type(error).__name__}: {error}") from error

    if len(raw) > MAX_INDEX_BYTES:
        raise MarketError("插件市场索引超过大小限制")
    return parse_catalog(raw.decode("utf-8", errors="replace"))


def download_plugin(plugin: MarketPlugin, opener=None) -> bytes:
    """下载插件文件并校验 SHA-256。"""
    target = validate_plugin_source(plugin.url, "插件下载地址")
    opener = opener or urlopen

    request = Request(target, headers={"User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = response.read(MAX_PLUGIN_BYTES + 1)
    except Exception as error:
        raise MarketError(f"下载插件失败：{type(error).__name__}: {error}") from error

    if len(payload) > MAX_PLUGIN_BYTES:
        raise MarketError("插件文件超过大小限制（512 KB）")
    if not payload:
        raise MarketError("插件文件是空的")

    digest = hashlib.sha256(payload).hexdigest()
    if not hmac.compare_digest(digest, plugin.sha256):
        raise MarketError("插件文件校验失败（SHA-256 不匹配），已放弃安装")
    return payload


def install_plugin(plugin: MarketPlugin, plugin_dir: Path, downloader=None) -> Path:
    """下载 → 校验 → 原子写入 plugins/<id>.py。"""
    if not PLUGIN_ID_PATTERN.match(plugin.id):
        raise MarketError("插件 id 不合法")

    payload = (downloader or download_plugin)(plugin)
    if not payload:
        raise MarketError("插件内容是空的")

    directory = Path(plugin_dir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / plugin.file_name
    temporary_file = directory / (plugin.file_name + ".tmp")
    temporary_file.write_bytes(payload)
    temporary_file.replace(target)
    return target


def uninstall_plugin(plugin_id: str, plugin_dir: Path) -> bool:
    """删除 plugins/<id>.py；不存在时返回 False。"""
    if not PLUGIN_ID_PATTERN.match(plugin_id):
        raise MarketError("插件 id 不合法")
    target = Path(plugin_dir) / f"{plugin_id}.py"
    if not target.is_file():
        return False
    target.unlink()
    return True


def market_status(plugin: MarketPlugin, installed_version: str | None) -> str:
    """给对话框用的一句状态描述。"""
    if not installed_version:
        return "未安装"
    try:
        if _version_key(installed_version) < _version_key(plugin.version):
            return f"可更新（本地 v{installed_version}）"
    except ValueError:
        return f"已安装 v{installed_version}"
    return f"已安装 v{installed_version}"

"""应用身份：名称、可执行文件名、数据目录。

改名只改这里（外加 build 脚本里的 $AppSlug 供打包用），其余代码都从这里取。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "数析 DataScope"
APP_SLUG = "DataScope"
APP_EXE = f"{APP_SLUG}.exe"

STORAGE_DIR_NAME = APP_SLUG
LEGACY_STORAGE_DIR_NAMES = ("DeepSeekDesktopAssistant",)

USER_AGENT = f"{APP_SLUG}/2.0 (+data-analysis)"


def storage_base() -> Path:
    """用户数据目录的父目录：打包版用 %APPDATA%，开发时用项目根。"""
    if getattr(sys, "frozen", False):
        return Path(os.getenv("APPDATA", Path.home()))
    return Path(__file__).resolve().parent


def storage_dir() -> Path:
    """本应用的私有数据目录（会话、错误日志、插件状态、记忆）。"""
    base = storage_base()
    target = base / STORAGE_DIR_NAME
    if getattr(sys, "frozen", False):
        migrate_legacy_storage(target, base)
    return target


def migrate_legacy_storage(target: Path, base: Path | None = None) -> bool:
    """旧版本目录还在、新目录不存在时整体搬家，保住历史会话。"""
    base = base or target.parent
    if target.exists():
        return False

    for legacy_name in LEGACY_STORAGE_DIR_NAMES:
        legacy = base / legacy_name
        if not legacy.is_dir():
            continue
        try:
            legacy.rename(target)
        except OSError:
            return False
        return True
    return False

"""应用图标：开发时读项目根 assets，打包后读 PyInstaller 的解包目录。

提供深色 / 浅色两个版本，跟随**应用主题**：浅色主题用蓝气泡那版，深色主题用白气泡那版。
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon

from ui.theme import current_theme

ICON_NAME = "icon.ico"
LIGHT_ICON_NAME = "icon-light.ico"


def assets_dir() -> Path:
    """图标所在目录：冻结版在 _MEIPASS/assets，源码运行时在项目根 assets。"""
    if getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS) / "assets"
    return Path(__file__).resolve().parent.parent / "assets"


def icon_path(name: str = ICON_NAME) -> Path:
    return assets_dir() / name


def icon_file_name(light: bool) -> str:
    """浅色主题用蓝色气泡那版，深色主题用白色气泡那版。"""
    return LIGHT_ICON_NAME if light else ICON_NAME


def app_icon() -> QIcon:
    """按当前应用主题挑图标。"""
    path = icon_path(icon_file_name(current_theme() == "light"))
    return QIcon(str(path)) if path.is_file() else QIcon()

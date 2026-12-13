"""主题：深色 / 浅色两套调色板 + 全局 QSS。

所有颜色集中在 PALETTES 里，界面各处（消息卡片、Markdown 代码块、对话框提示）
都从 COLORS 取；切换主题时 COLORS 原地更新，已渲染的内容重绘即可跟着变。

注意：聊天区的 HTML 颜色是在渲染时写进文本的，所以换主题后必须重绘一次对话。
"""
from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor, QPalette

import app_info

DARK = {
    "window": "#1b1e24",
    "panel": "#22262e",
    "card": "#262b33",
    "card_hover": "#2c323c",
    "border": "#31363f",
    "text": "#e6e8eb",
    "muted": "#9aa3ad",
    "faint": "#6d757f",
    "accent": "#4c8dff",
    "accent_hover": "#5f9aff",
    "accent_pressed": "#3d78e0",
    "user_bubble": "#243449",
    "ai_rule": "#3f8f6b",
    "tool_text": "#8a93a0",
    "code_bg": "#15181d",
    "code_border": "#3a414c",
    "code_lang": "#8a93a0",
    "button": "#333a45",
    "button_hover": "#3e4652",
    "button_pressed": "#272d36",
    "button_border": "#3f4753",
    "button_hover_border": "#4c5665",
    "button_disabled": "#232830",
    "button_disabled_border": "#2a2f37",
    "footer": "#1f232b",
    "scrollbar": "#3a414c",
    "scrollbar_hover": "#4a525e",
    "ai_label": "#8fd08f",
    "state_ready": "#3f8f6b",
    "state_busy": "#e0a33c",
    "section_title": "#9aa3ad",
    "warning": "#c9a227",
    "success": "#6fbf8f",
}

LIGHT = {
    "window": "#f5f7fb",
    "panel": "#ffffff",
    "card": "#ffffff",
    "card_hover": "#eef2f8",
    "border": "#d7dee9",
    "text": "#1b2130",
    "muted": "#5b6474",
    "faint": "#8b94a4",
    "accent": "#2f6fdd",
    "accent_hover": "#3d7ceb",
    "accent_pressed": "#255ab8",
    "user_bubble": "#dbe7fb",
    "ai_rule": "#2f8f63",
    "tool_text": "#6b7484",
    "code_bg": "#eef2f8",
    "code_border": "#d6deea",
    "code_lang": "#6b7280",
    "button": "#e9eef6",
    "button_hover": "#dde5f1",
    "button_pressed": "#d2dcea",
    "button_border": "#cfd8e6",
    "button_hover_border": "#b9c6da",
    "button_disabled": "#f0f3f8",
    "button_disabled_border": "#e2e7f0",
    "footer": "#eef2f8",
    "scrollbar": "#c4ccd9",
    "scrollbar_hover": "#a9b4c6",
    "ai_label": "#2f7d4f",
    "state_ready": "#2f8f63",
    "state_busy": "#b07a00",
    "section_title": "#5b6474",
    "warning": "#b07a00",
    "success": "#2f7d4f",
}

PALETTES = {"dark": DARK, "light": LIGHT}
THEME_LABELS = {"dark": "深色", "light": "浅色"}
DEFAULT_THEME = "dark"

# 当前生效的调色板；原地更新，其他模块 import 一次就能一直拿到最新值
COLORS = dict(DARK)

SETTINGS_ORG = app_info.APP_SLUG
SETTINGS_APP = app_info.APP_SLUG
THEME_KEY = "ui/theme"


def build_stylesheet(colors: dict | None = None) -> str:
    """按给定调色板生成 QSS。"""
    c = colors if colors is not None else COLORS
    return f"""
QWidget {{
    color: {c["text"]};
    font-size: 13px;
}}
QMainWindow, QDialog, QMessageBox {{
    background-color: {c["window"]};
}}
#leftPanel {{
    background-color: {c["panel"]};
    border-right: 1px solid {c["border"]};
}}
#footerBar {{
    background-color: {c["footer"]};
    border-top: 1px solid {c["border"]};
}}
#panelTitle {{
    color: {c["muted"]};
    font-weight: 600;
    padding: 14px 12px 6px 12px;
}}
QLineEdit, QComboBox {{
    background-color: {c["card"]};
    border: 1px solid {c["border"]};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {c["accent"]};
    selection-color: white;
}}
QLineEdit:focus, QComboBox:focus {{
    border-color: {c["accent"]};
}}
QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QComboBox QAbstractItemView {{
    background-color: {c["card"]};
    border: 1px solid {c["border"]};
    selection-background-color: {c["accent"]};
    selection-color: white;
    outline: none;
}}
QPushButton {{
    background-color: {c["button"]};
    border: 1px solid {c["button_border"]};
    border-radius: 8px;
    padding: 7px 12px;
}}
QPushButton:hover {{
    background-color: {c["button_hover"]};
    border-color: {c["button_hover_border"]};
}}
QPushButton:pressed {{
    background-color: {c["button_pressed"]};
}}
QPushButton:checked {{
    background-color: {c["accent"]};
    border-color: {c["accent"]};
    color: white;
}}
QPushButton:checked:hover {{
    background-color: {c["accent_hover"]};
    border-color: {c["accent_hover"]};
}}
QPushButton:checked:disabled {{
    background-color: {c["button_disabled"]};
    border-color: {c["button_disabled_border"]};
    color: {c["faint"]};
}}
QPushButton:disabled {{
    color: {c["faint"]};
    background-color: {c["button_disabled"]};
    border-color: {c["button_disabled_border"]};
}}
QPushButton#primaryButton {{
    background-color: {c["accent"]};
    border: 1px solid {c["accent"]};
    color: white;
    font-weight: 600;
    padding: 8px 18px;
}}
QPushButton#primaryButton:hover {{
    background-color: {c["accent_hover"]};
    border-color: {c["accent_hover"]};
}}
QPushButton#primaryButton:pressed {{
    background-color: {c["accent_pressed"]};
    border-color: {c["accent_pressed"]};
}}
QPushButton#ghostButton {{
    background-color: transparent;
    border: none;
    color: {c["muted"]};
    padding: 6px 8px;
}}
QPushButton#ghostButton:hover {{
    color: {c["text"]};
    background-color: {c["card_hover"]};
}}
QToolButton {{
    background-color: {c["button"]};
    border: 1px solid {c["button_border"]};
    border-radius: 8px;
    padding: 6px 9px;
    color: {c["text"]};
}}
QToolButton:hover {{
    background-color: {c["button_hover"]};
    border-color: {c["button_hover_border"]};
}}
QToolButton::menu-indicator {{
    image: none;
    width: 0px;
}}
QMenu {{
    background-color: {c["card"]};
    border: 1px solid {c["border"]};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 20px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    background-color: {c["accent"]};
    color: white;
}}
QMenu::item:disabled {{
    color: {c["faint"]};
}}
QMenu::separator {{
    height: 1px;
    background: {c["border"]};
    margin: 6px 8px;
}}
QListWidget {{
    background-color: transparent;
    border: none;
    outline: none;
}}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 8px;
    margin: 1px 6px;
}}
QListWidget::item:hover {{
    background-color: {c["card_hover"]};
}}
QListWidget::item:selected {{
    background-color: {c["accent"]};
    color: white;
}}
QTextEdit#chatArea {{
    background-color: {c["window"]};
    border: none;
    padding: 4px 10px;
}}
QLabel#thinkingLabel {{
    color: {c["muted"]};
    padding-left: 4px;
}}
QLabel#mutedLabel {{
    color: {c["faint"]};
}}
QLabel#topTitle {{
    font-size: 15px;
    font-weight: 600;
}}
QStatusBar {{
    background-color: {c["panel"]};
    color: {c["muted"]};
    border-top: 1px solid {c["border"]};
}}
QStatusBar::item {{
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 2px;
}}
QScrollBar::handle:vertical {{
    background: {c["scrollbar"]};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {c["scrollbar_hover"]};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px 4px;
}}
QScrollBar::handle:horizontal {{
    background: {c["scrollbar"]};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QSplitter::handle {{
    background: transparent;
    width: 1px;
}}
"""


def saved_theme() -> str:
    """上次选的主题；没存过或值不合法时回退深色。"""
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    name = str(settings.value(THEME_KEY, DEFAULT_THEME))
    return name if name in PALETTES else DEFAULT_THEME


def save_theme(name: str) -> None:
    settings = QSettings(SETTINGS_ORG, SETTINGS_APP)
    settings.setValue(THEME_KEY, name)
    settings.sync()


def current_theme() -> str:
    """按当前 COLORS 反查主题名（用于窗口图标等）。"""
    window_color = COLORS.get("window")
    for name, palette in PALETTES.items():
        if palette["window"] == window_color:
            return name
    return DEFAULT_THEME


def apply_theme(app, name: str | None = None) -> str:
    """套用主题：原地更新 COLORS，并设置应用调色板与 QSS。返回实际生效的主题名。"""
    theme_name = name if name in PALETTES else saved_theme()
    COLORS.clear()
    COLORS.update(PALETTES[theme_name])

    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLORS["window"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLORS["panel"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLORS["text"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(COLORS["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(COLORS["card"]))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(COLORS["text"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet())
    return theme_name


def set_theme(app, name: str) -> str:
    """切换并记住主题。"""
    applied = apply_theme(app, name)
    save_theme(applied)
    return applied


def apply_dark_theme(app) -> None:
    """兼容旧调用：按保存的主题启动（默认深色）。"""
    apply_theme(app)

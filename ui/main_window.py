"""主窗口：会话列表、聊天区、附件、模型切换与更新流程。"""
import html
import re
import sys
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSplitter, QTextEdit, QToolButton, QVBoxLayout, QWidget,
)

import app_info
import agent
import providers
from conversation_store import Conversation, ConversationStore
from file_processing import SUPPORTED_EXTENSIONS
from plugin_system import plugin_manager
from ui import theme
from ui.dialogs import PluginsDialog, SettingsDialog
from ui.icon import app_icon
from ui.export import (
    conversation_markdown,
    default_filename,
    write_docx,
    write_markdown,
)
from ui.theme import COLORS
from ui.markdown import render_markdown
from ui.presets import PROMPT_PRESETS
from ui.widgets import InputBox
from ui.worker import AIWorker
from updater import (
    APP_VERSION,
    update_manifest_url,
    UpdateCheckWorker,
    UpdateInfo,
    UpdateInstallWorker,
    launch_update_helper,
)


def session_matches(title, messages, keyword):
    """会话是否匹配关键词：标题或任意消息内容，忽略大小写。"""
    keyword = (keyword or "").strip().casefold()
    if not keyword:
        return True
    if keyword in (title or "").casefold():
        return True
    return any(keyword in (text or "").casefold() for _role, text in messages)


def truncate_history(history, index):
    """删掉 index 及其之后的全部消息，返回被删掉的那条（越界返回 None）。"""
    if not (0 <= index < len(history)):
        return None
    removed = history[index]
    del history[index:]
    return removed


def question_before(history, index):
    """返回 index（含）之前最近一条用户消息 (文本, 位置)；没有则 (None, None)。"""
    for cursor in range(min(index, len(history) - 1), -1, -1):
        if history[cursor][0] == "user":
            return history[cursor][1], cursor
    return None, None


def find_all_matches(text, needle):
    """返回所有匹配的 (起, 止) 偏移；大小写不敏感，空关键词返回空。"""
    needle = needle or ""
    if not needle:
        return []

    haystack, target = text, needle
    lowered, lowered_target = text.lower(), needle.lower()
    if len(lowered) == len(text) and len(lowered_target) == len(needle):
        haystack, target = lowered, lowered_target

    matches = []
    start = haystack.find(target)
    while start != -1:
        matches.append((start, start + len(target)))
        start = haystack.find(target, start + max(len(target), 1))
    return matches


CHART_PATTERN = re.compile(r"\[图表\]\s*(\S+?\.png)")
WINDOWS_PATH = re.compile(r"[A-Za-z]:\\[^\s\"'<>|]+")


def shorten_paths(text: str) -> str:
    """把长路径压成 `…\\目录\\文件`，工具行更好读，也不会把本机用户名带进截图。"""
    def replace(match):
        parts = [part for part in match.group(0).split("\\") if part]
        if len(parts) <= 3:
            return match.group(0)
        return "…\\" + "\\".join(parts[-2:])

    return WINDOWS_PATH.sub(replace, text or "")


def chart_image_paths(text: str) -> list[str]:
    """从工具结果里找出图表文件路径（只返回真实存在的）。"""
    found: list[str] = []
    for match in CHART_PATTERN.findall(text or ""):
        candidate = match.strip("'\"")
        if candidate not in found and Path(candidate).is_file():
            found.append(candidate)
    return found


def strip_chart_lines(text: str) -> str:
    """渲染回答前去掉 `[图表] 路径` 这类标记行（图片单独插）。"""
    lines = [
        line for line in (text or "").splitlines() if not CHART_PATTERN.match(line.strip())
    ]
    return "\n".join(lines)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(app_info.APP_NAME)
        self.resize(1040, 680)
        self.setMinimumSize(900, 560)
        self.conversations = {}
        self.titles = {}
        self.conversation_providers = {}
        self.pending_files = {}
        self.active_thread_id = None
        self.busy = False
        self.store = ConversationStore()
        self.settings = QSettings(app_info.APP_SLUG, app_info.APP_SLUG)
        geometry = self.settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

        # 中央容器
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)

        # ---------- 左侧会话列表 ----------
        left_panel = QWidget()
        left_panel.setObjectName("leftPanel")
        left_panel.setMinimumWidth(200)
        left_panel.setMaximumWidth(260)
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(6, 6, 6, 10)
        left_layout.setSpacing(8)

        title = QLabel("会话")
        title.setObjectName("panelTitle")
        left_layout.addWidget(title)

        self.session_search = QLineEdit()
        self.session_search.setPlaceholderText("搜索会话…")
        self.session_search.setClearButtonEnabled(True)
        self.session_search.textChanged.connect(self.filter_sessions)
        left_layout.addWidget(self.session_search)

        self.session_list = QListWidget()
        self.session_list.currentItemChanged.connect(self.on_conversation_selected)
        left_layout.addWidget(self.session_list, 1)

        button_row = QHBoxLayout()
        button_row.setSpacing(6)

        self.new_button = QPushButton("＋ 新建对话")
        self.new_button.clicked.connect(self.create_conversation)
        button_row.addWidget(self.new_button, 1)

        self.sessions_menu_button = QToolButton()
        self.sessions_menu_button.setText("⋯")
        self.sessions_menu_button.setToolTip("重命名 / 删除对话")
        self.sessions_menu_button.setPopupMode(
            QToolButton.ToolButtonPopupMode.InstantPopup
        )
        sessions_menu = QMenu(self)
        self.rename_action = sessions_menu.addAction("重命名")
        self.rename_action.triggered.connect(self.rename_conversation)
        self.delete_action = sessions_menu.addAction("删除对话")
        self.delete_action.triggered.connect(self.delete_conversation)
        self.sessions_menu_button.setMenu(sessions_menu)
        button_row.addWidget(self.sessions_menu_button)
        left_layout.addLayout(button_row)

        # ---------- 右侧聊天区 ----------
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)

        # 顶部工具栏
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)

        self.title_label = QLabel("新对话")
        self.title_label.setObjectName("topTitle")
        top_bar.addWidget(self.title_label, 1)

        self.state_label = QLabel("● 就绪")
        self.state_label.setObjectName("mutedLabel")
        top_bar.addWidget(self.state_label)
        top_bar.addSpacing(4)

        self.model_combo = QComboBox()
        self.model_combo.setToolTip("选择模型 / 接口（按对话单独记住）")
        self.model_combo.setMinimumWidth(170)
        self.refresh_model_choices()
        self.model_combo.currentTextChanged.connect(self.on_provider_changed)
        top_bar.addWidget(self.model_combo)

        self.search_btn = QPushButton("🌐 搜索")
        self.search_btn.setCheckable(True)
        self.search_btn.setObjectName("searchToggle")
        self.search_btn.clicked.connect(self.on_search_toggled)
        top_bar.addWidget(self.search_btn)
        self.apply_search_state(self.settings.value("ui/search", True, type=bool))

        self.plugins_btn = QPushButton("🧩 插件")
        self.plugins_btn.clicked.connect(self.open_plugins)

        self.settings_btn = QPushButton("⚙️ 设置")
        self.settings_btn.clicked.connect(self.open_settings)

        top_bar.addWidget(self.plugins_btn)
        top_bar.addWidget(self.settings_btn)
        right_layout.addLayout(top_bar)

        # 聊天显示区
        self.chat_area = QTextEdit()
        self.chat_area.setObjectName("chatArea")
        self.chat_area.setReadOnly(True)
        self.chat_area.setPlaceholderText(
            "开始提问吧 —— 直接用一句话问你的数据\n\n"
            "例如「各区域销售额排名如何？画个柱状图」\n"
            "数据放进 data/ 目录（CSV 或 Excel），表名就是文件名\n"
            "Ctrl+F 查找 · Ctrl+R 重新生成 · Esc 停止生成"
        )
        self.chat_area.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.chat_area.customContextMenuRequested.connect(self.show_message_menu)
        self.message_blocks = []
        self.streaming_block = None
        self.find_bar = QWidget()
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(0, 0, 0, 0)

        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("在当前对话中查找…")
        self.find_input.textChanged.connect(self.refresh_find)
        self.find_input.returnPressed.connect(lambda: self.find_next(1))
        find_layout.addWidget(self.find_input, 1)

        self.find_label = QLabel("")
        self.find_label.setMinimumWidth(64)
        find_layout.addWidget(self.find_label)

        self.find_prev_button = QPushButton("上一个")
        self.find_prev_button.clicked.connect(lambda: self.find_next(-1))
        find_layout.addWidget(self.find_prev_button)

        self.find_next_button = QPushButton("下一个")
        self.find_next_button.clicked.connect(lambda: self.find_next(1))
        find_layout.addWidget(self.find_next_button)

        self.find_close_button = QPushButton("✕")
        self.find_close_button.clicked.connect(self.hide_find_bar)
        find_layout.addWidget(self.find_close_button)

        self.find_bar.hide()
        self.find_matches = []
        self.find_index = -1
        right_layout.addWidget(self.find_bar)

        right_layout.addWidget(self.chat_area)

        self.thinking_label = QLabel()
        self.thinking_label.setFixedHeight(22)
        right_layout.addWidget(self.thinking_label)
        self.thinking_dots = 0
        self.thinking_thread_id = None
        self.thinking_timer = QTimer(self)
        self.thinking_timer.setInterval(400)
        self.thinking_timer.timeout.connect(self.update_thinking_animation)

        attachment_layout = QHBoxLayout()
        attachment_layout.setSpacing(8)

        self.add_files_button = QPushButton("添加文件")
        self.add_files_button.clicked.connect(self.add_files)
        attachment_layout.addWidget(self.add_files_button)

        self.more_button = QToolButton()
        self.more_button.setText("⋯")
        self.more_button.setToolTip("更多操作")
        self.more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more_menu = QMenu(self)
        self.clear_files_action = more_menu.addAction("清除附件")
        self.clear_files_action.triggered.connect(self.clear_files)
        self.copy_action = more_menu.addAction("复制最后一条回答")
        self.copy_action.triggered.connect(self.copy_latest_answer)
        self.regenerate_action = more_menu.addAction("重新生成")
        self.regenerate_action.setToolTip(
            "重新回答最后一个问题（不会重新读取当时的附件内容）"
        )
        self.regenerate_action.triggered.connect(self.regenerate_last_answer)
        self.export_action = more_menu.addAction("导出对话…")
        self.export_action.triggered.connect(self.export_conversation)
        self.more_button.setMenu(more_menu)
        attachment_layout.addWidget(self.more_button)

        self.clear_files_action.setEnabled(False)
        self.copy_action.setEnabled(False)
        self.regenerate_action.setEnabled(False)

        self.attachment_label = QLabel("未选择附件")
        self.attachment_label.setObjectName("mutedLabel")
        self.attachment_label.setWordWrap(True)
        attachment_layout.addWidget(self.attachment_label, 1)

        # 底部输入区
        input_layout = QHBoxLayout()
        input_layout.setSpacing(8)
        self.input_box = InputBox()
        self.input_box.setPlaceholderText("输入你的问题…（Ctrl+V 可粘贴截图）")
        self.input_box.returnPressed.connect(self.on_send)
        self.input_box.image_pasted.connect(self.paste_image_to_pending)

        self.presets_button = QPushButton("常用提问")
        presets_menu = QMenu(self)
        for label, preset_text in PROMPT_PRESETS:
            action = presets_menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, value=preset_text: self.apply_preset(value)
            )
        self.presets_button.setMenu(presets_menu)

        self.send_btn = QPushButton("发送")
        self.send_btn.setObjectName("primaryButton")
        self.send_btn.clicked.connect(self.on_send)

        input_layout.addWidget(self.presets_button)
        input_layout.addWidget(self.input_box, 1)
        input_layout.addWidget(self.send_btn)

        footer = QWidget()
        footer.setObjectName("footerBar")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 8, 10, 10)
        footer_layout.setSpacing(8)
        footer_layout.addLayout(attachment_layout)
        footer_layout.addLayout(input_layout)
        right_layout.addWidget(footer)

        # 分割器
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 820])

        main_layout.addWidget(splitter)
        self.install_shortcuts()
        self.restore_conversations()
        self.refresh_plugins()
        self.check_api_keys()
        self.start_update_check()

    def apply_search_state(self, enabled):
        """同步联网搜索开关：没配 Key 时按钮禁用并说明原因。"""
        available = agent.search_available()
        state = available and bool(enabled)

        self.search_btn.blockSignals(True)
        self.search_btn.setChecked(state)
        self.search_btn.blockSignals(False)
        self.search_btn.setEnabled(available)
        agent.set_search_enabled(state)

        if available:
            self.search_btn.setToolTip(
                "联网搜索已开启（点击关闭）" if state else "联网搜索已关闭（点击开启）"
            )
        else:
            self.search_btn.setToolTip("未配置 TAVILY_API_KEY，联网搜索不可用")

    def on_search_toggled(self, checked):
        self.apply_search_state(checked)
        state = agent.search_enabled()
        self.settings.setValue("ui/search", state)
        self.settings.sync()
        self.statusBar().showMessage(
            "联网搜索已开启" if state else "联网搜索已关闭", 3000
        )

    def open_settings(self):
        dialog = SettingsDialog(self)
        if dialog.exec():
            self.refresh_model_choices()
            self.change_theme(dialog.theme)

    def change_theme(self, name):
        """切换主题：重设 QSS/调色板，换图标，并重绘对话（HTML 颜色是渲染时写死的）。"""
        applied = theme.set_theme(QApplication.instance(), name)
        self.setWindowIcon(app_icon())
        if self.active_thread_id is not None:
            self.render_conversation(self.active_thread_id)
        self.update_state_label(self.busy)
        if applied != name:
            self.statusBar().showMessage(f"主题已切换为「{name}」", 3000)

    def refresh_model_choices(self):
        """按当前配置刷新模型下拉框；改完设置立刻可见，不用重启。"""
        current = self.model_combo.currentText()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(providers.available_providers())
        index = self.model_combo.findText(current)
        self.model_combo.setCurrentIndex(index if index >= 0 else 0)
        self.model_combo.blockSignals(False)

    def on_provider_changed(self, label):
        """顶栏换模型：只影响当前对话，切换对话时会各自恢复。"""
        if self.active_thread_id is not None:
            self.conversation_providers[self.active_thread_id] = label
        if label:
            self.statusBar().showMessage(f"当前模型：{label}", 3000)

    def apply_conversation_provider(self, thread_id):
        """把某个对话记住的模型回填到下拉框。"""
        provider = self.conversation_providers.get(thread_id, "")
        if not provider:
            self.conversation_providers[thread_id] = self.model_combo.currentText()
            return

        index = self.model_combo.findText(provider)
        if index < 0:
            # 该提供方现在不可用（比如 Key 被删了），保持当前选择
            return
        if self.model_combo.currentIndex() != index:
            blocked = self.model_combo.blockSignals(True)
            self.model_combo.setCurrentIndex(index)
            self.model_combo.blockSignals(blocked)

    def open_plugins(self):
        PluginsDialog(plugin_manager, self).exec()
        self.refresh_plugins()

    def install_shortcuts(self):
        for keys, handler in (
            ("Ctrl+N", self.create_conversation),
            ("Ctrl+F", self.show_find_bar),
            ("Ctrl+Shift+F", self.focus_search),
            ("Ctrl+R", self.regenerate_last_answer),
            ("Esc", self.handle_escape),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(handler)

    def focus_search(self):
        self.session_search.setFocus()
        self.session_search.selectAll()

    def handle_escape(self):
        """Esc：先关查找条，再停生成。"""
        if self.find_bar.isVisible():
            self.hide_find_bar()
        else:
            self.stop_generation()

    def show_find_bar(self):
        self.find_bar.show()
        self.find_input.setFocus()
        self.find_input.selectAll()
        self.refresh_find(self.find_input.text())

    def hide_find_bar(self):
        self.find_bar.hide()
        self.find_matches = []
        self.find_index = -1
        self.chat_area.setFocus()

    def refresh_find(self, text=""):
        self.find_matches = find_all_matches(self.chat_area.toPlainText(), text)
        self.find_index = -1
        if not text:
            self.find_label.setText("")
            return
        if not self.find_matches:
            self.find_label.setText("无匹配")
            return
        self.find_next(1)

    def update_find_label(self):
        if self.find_matches:
            self.find_label.setText(f"{self.find_index + 1}/{len(self.find_matches)}")

    def find_next(self, step=1):
        if not self.find_matches:
            self.refresh_find(self.find_input.text())
            if not self.find_matches:
                return

        if self.find_index < 0:
            self.find_index = 0 if step > 0 else len(self.find_matches) - 1
        else:
            self.find_index = (self.find_index + step) % len(self.find_matches)

        start, end = self.find_matches[self.find_index]
        cursor = QTextCursor(self.chat_area.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.chat_area.setTextCursor(cursor)
        self.chat_area.ensureCursorVisible()
        self.update_find_label()

    def export_conversation(self):
        thread_id = self.active_thread_id
        if thread_id is None:
            return

        messages = list(self.conversations.get(thread_id, []))
        if not messages:
            QMessageBox.information(
                self, "没有内容", "这个对话还没有消息，先聊几句再导出吧。"
            )
            return

        title = self.titles.get(thread_id, "对话")
        suggested = str(Path.home() / f"{default_filename(title)}.md")
        path, selected_filter = QFileDialog.getSaveFileName(
            self,
            "导出对话",
            suggested,
            "Markdown (*.md);;Word 文档 (*.docx)",
        )
        if not path:
            return

        target = Path(path)
        model_label = self.model_combo.currentText()
        try:
            if target.suffix.lower() == ".docx" or "docx" in selected_filter:
                if target.suffix.lower() != ".docx":
                    target = target.with_suffix(".docx")
                write_docx(target, title, messages, model_label)
            else:
                if target.suffix.lower() != ".md":
                    target = target.with_suffix(".md")
                write_markdown(
                    target, conversation_markdown(title, messages, model_label)
                )
        except OSError as error:
            QMessageBox.critical(self, "导出失败", f"写文件失败：\n{error}")
            return
        except ImportError:
            QMessageBox.critical(
                self, "导出失败", "缺少 python-docx，无法导出 Word 文档。"
            )
            return
        except Exception as error:  # 文档库可能抛各种异常
            QMessageBox.critical(self, "导出失败", f"导出时出错：\n{error}")
            return

        self.statusBar().showMessage(f"已导出到 {target}", 6000)

    def filter_sessions(self, keyword=""):
        """按关键词过滤侧边栏；空关键词显示全部。"""
        for index in range(self.session_list.count()):
            item = self.session_list.item(index)
            thread_id = item.data(Qt.ItemDataRole.UserRole)
            matched = session_matches(
                self.titles.get(thread_id, ""),
                self.conversations.get(thread_id, []),
                keyword,
            )
            item.setHidden(not matched)

    def apply_preset(self, text):
        self.input_box.setText(text)
        self.input_box.setCursorPosition(len(text))
        self.input_box.setFocus()

    def paste_image_to_pending(self, path):
        if self.active_thread_id is None:
            return
        files = self.pending_files[self.active_thread_id]
        if path not in files:
            files.append(path)
        self.update_attachment_display()
        self.statusBar().showMessage("已把剪贴板图片加入附件", 3000)

    def refresh_plugins(self):
        """加载插件；有插件加载失败就在状态栏提示，不打断使用。"""
        records = plugin_manager.scan()
        failed = [record for record in records if not record.ok]
        enabled_count = sum(
            1 for record in records if record.ok and record.enabled
        )
        if failed:
            names = "、".join(record.name for record in failed)
            self.statusBar().showMessage(
                f"{len(failed)} 个插件加载失败：{names}（详情见「🧩 插件」）"
            )
        else:
            self.statusBar().showMessage(f"已加载 {enabled_count} 个插件", 4000)

    def check_api_keys(self):
        """一个可用提供方都没配时先提示一句，别让用户先撞上报错。"""
        if providers.has_configured_provider():
            return
        self.statusBar().showMessage(
            "还没有配置模型：点「⚙️ 设置」填 DeepSeek Key，或填自定义接口地址后即可对话"
        )

    def start_update_check(self):
        if not getattr(sys, "frozen", False) or not update_manifest_url():
            return
        self.update_check_worker = UpdateCheckWorker(self)
        self.update_check_worker.update_available.connect(self.on_update_available)
        self.update_check_worker.start()

    def on_update_available(self, update: UpdateInfo):
        message = f"发现新版本 {update.version}，当前版本为 {APP_VERSION}。"
        if update.notes:
            message += f"\n\n更新说明：\n{update.notes}"
        answer = QMessageBox.question(
            self,
            "发现新版本",
            f"{message}\n\n现在下载并安装吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.statusBar().showMessage("正在下载并验证更新包...")
        installation_directory = Path(sys.executable).resolve().parent
        self.update_install_worker = UpdateInstallWorker(
            update, installation_directory, self
        )
        self.update_install_worker.ready.connect(self.on_update_ready)
        self.update_install_worker.failed.connect(self.on_update_failed)
        self.update_install_worker.start()

    def on_update_ready(self, staged_directory: str, staging_root: str):
        try:
            launch_update_helper(Path(staged_directory), Path(staging_root))
        except Exception as error:
            self.statusBar().clearMessage()
            QMessageBox.critical(self, "更新失败", str(error))
            return

        QMessageBox.information(
            self,
            "准备更新",
            "更新包已校验。应用将关闭，更新完成后自动重新启动。",
        )
        QApplication.quit()

    def on_update_failed(self, error: str):
        self.statusBar().clearMessage()
        QMessageBox.critical(self, "更新失败", f"下载或校验更新包失败：\n{error}")

    def create_conversation(self):
        thread_id = uuid4().hex
        self.conversations[thread_id] = []
        self.titles[thread_id] = "新对话"
        self.conversation_providers[thread_id] = self.model_combo.currentText()
        self.pending_files[thread_id] = []

        item = QListWidgetItem("新对话")
        item.setData(Qt.ItemDataRole.UserRole, thread_id)
        self.session_list.addItem(item)
        self.session_list.setCurrentItem(item)
        self.filter_sessions(self.session_search.text())
        self.update_title_label()

    def restore_conversations(self):
        """启动时恢复上次的会话，并选中最近的一个。"""
        restored = self.store.load()
        if not restored:
            self.create_conversation()
            return

        self.session_list.blockSignals(True)
        for conversation in restored:
            thread_id = conversation.thread_id
            self.conversations[thread_id] = list(conversation.messages)
            self.titles[thread_id] = conversation.title
            self.conversation_providers[thread_id] = conversation.provider
            self.pending_files[thread_id] = []

            item = QListWidgetItem(conversation.title)
            item.setData(Qt.ItemDataRole.UserRole, thread_id)
            self.session_list.addItem(item)
        self.session_list.blockSignals(False)

        self.session_list.setCurrentRow(self.session_list.count() - 1)

    def save_conversations(self):
        """把当前会话写盘；侧边栏顺序就是保存顺序。"""
        conversations = []
        for index in range(self.session_list.count()):
            item = self.session_list.item(index)
            thread_id = item.data(Qt.ItemDataRole.UserRole)
            conversations.append(
                Conversation(
                    thread_id=thread_id,
                    title=self.titles.get(thread_id, "新对话"),
                    messages=list(self.conversations.get(thread_id, [])),
                    provider=self.conversation_providers.get(thread_id, ""),
                )
            )
        if not self.store.save(conversations):
            self.statusBar().showMessage("对话历史保存失败（写不进磁盘）", 5000)

    def closeEvent(self, event):
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.sync()
        self.save_conversations()
        super().closeEvent(event)

    def on_conversation_selected(self, current, _previous):
        if current is None:
            self.active_thread_id = None
            self.chat_area.clear()
            self.message_blocks = []
            self.copy_action.setEnabled(False)
            self.regenerate_action.setEnabled(False)
            self.update_attachment_display()
            self.update_title_label()
            return

        self.active_thread_id = current.data(Qt.ItemDataRole.UserRole)
        self.update_attachment_display()
        self.apply_conversation_provider(self.active_thread_id)
        self.render_conversation(self.active_thread_id)
        self.update_title_label()

    def render_conversation(self, thread_id, scroll_to_end=True):
        """整段重绘，并记录每条消息占用的文本块，供右键菜单定位。"""
        if thread_id != self.active_thread_id:
            return

        self.chat_area.clear()
        self.message_blocks = []
        self.streaming_block = None
        document = self.chat_area.document()
        for index, (role, text) in enumerate(self.conversations.get(thread_id, [])):
            before = document.blockCount()
            self.append_message(role, text)
            after = document.blockCount()
            start = before if after > before else before - 1
            self.message_blocks.append((start, after - 1, index))

        if scroll_to_end:
            self.chat_area.moveCursor(QTextCursor.MoveOperation.End)
            self.chat_area.ensureCursorVisible()

        if self.find_bar.isVisible() and self.find_input.text():
            self.refresh_find(self.find_input.text())

    def drop_streaming_block(self):
        """删掉流式阶段临时写入聊天区的内容（正式渲染前调用）。"""
        start = self.streaming_block
        self.streaming_block = None
        if start is None:
            return

        document = self.chat_area.document()
        last = document.blockCount() - 1
        if start > last:
            return

        cursor = QTextCursor(document.findBlockByNumber(start))
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        end = QTextCursor(document.findBlockByNumber(last))
        end.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.setPosition(end.position(), QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()

        self.message_blocks = [
            (block_start, block_end, index)
            for block_start, block_end, index in self.message_blocks
            if block_end < start
        ]

    def append_tracked(self, role, text, index):
        """追加一条消息，并登记它占用的文本块（右键定位要用）。"""
        document = self.chat_area.document()
        before = document.blockCount()
        self.append_message(role, text)
        after = document.blockCount()
        start = before if after > before else before - 1
        self.message_blocks.append((start, after - 1, index))

    def append_message(self, role, text):
        if role == "tool":
            shown = html.escape(shorten_paths(text))
            self.chat_area.append(
                f"<p style=\"color:{COLORS['tool_text']};font-size:11px;"
                f"margin:2px 0 2px 12px\">{shown}</p>"
            )
            self.append_chart_images(text)
            return

        if role == "user":
            body = html.escape(text).replace("\n", "<br>")
            self.chat_area.append(
                f"<p style=\"color:{COLORS['muted']};font-size:11px;"
                f"margin:16px 0 4px 0\">你</p>"
                f"<table width='100%' cellspacing='0' cellpadding='10' "
                f"bgcolor='{COLORS['user_bubble']}'><tr><td>{body}</td></tr></table>"
            )
            return

        body = render_markdown(strip_chart_lines(text)) or html.escape(text).replace("\n", "<br>")
        self.chat_area.append(
            f"<p style=\"color:{COLORS['ai_rule']};font-size:11px;"
            f"margin:16px 0 4px 0\">助手</p>"
            f"<table width='100%' cellspacing='0' cellpadding='10'><tr>"
            f"<td style=\"border-left:2px solid {COLORS['ai_rule']}\">{body}</td>"
            f"</tr></table>"
        )
        self.append_chart_images(text)

    def append_chart_images(self, text):
        """把工具结果里的 `[图表] 路径` 渲染成图片。"""
        for path in chart_image_paths(text):
            self.chat_area.append(
                f"<p style='margin:10px 0 14px 0'>"
                f"<img src='{Path(path).as_uri()}' width='620'></p>"
            )

    def message_index_at(self, position):
        """右键位置落在第几条消息上。"""
        block = self.chat_area.cursorForPosition(position).blockNumber()
        for start, end, index in self.message_blocks:
            if start <= block <= end:
                return index
        return None

    def show_message_menu(self, position):
        thread_id = self.active_thread_id
        if self.busy or thread_id is None:
            return

        index = self.message_index_at(position)
        if index is None:
            # 不在消息上：保留系统默认菜单（复制选中文本、全选等）
            standard_menu = self.chat_area.createStandardContextMenu(position)
            standard_menu.exec(self.chat_area.mapToGlobal(position))
            return
        history = self.conversations.get(thread_id, [])
        if not (0 <= index < len(history)):
            return
        role, text = history[index]

        menu = QMenu(self)
        copy_action = menu.addAction("复制这条消息")
        edit_action = menu.addAction("编辑并重发") if role == "user" else None
        regenerate_action = (
            menu.addAction("从这里重新回答") if role == "assistant" else None
        )
        menu.addSeparator()
        delete_action = menu.addAction("删除这条消息")
        truncate_action = menu.addAction("从这里截断（含之后）")

        chosen = menu.exec(self.chat_area.mapToGlobal(position))
        if chosen is None:
            return
        if chosen is copy_action:
            QApplication.clipboard().setText(text)
            self.statusBar().showMessage("已复制这条消息", 3000)
        elif chosen is edit_action:
            self.edit_message(index)
        elif chosen is regenerate_action:
            self.regenerate_from(index)
        elif chosen is delete_action:
            self.delete_message(index)
        elif chosen is truncate_action:
            self.truncate_from(index)

    def edit_message(self, index):
        """改一条用户消息，并用它重新提问（这条及其后的消息会被替换）。"""
        thread_id = self.active_thread_id
        history = self.conversations[thread_id]
        if not (0 <= index < len(history)):
            return

        edited, accepted = QInputDialog.getMultiLineText(
            self,
            "编辑并重发",
            "修改后会用新内容重新提问（这条及之后的消息会被替换）：",
            history[index][1],
        )
        if not accepted or not edited.strip():
            return

        del history[index:]
        self.save_conversations()
        self.render_conversation(thread_id)
        self.send_question(edited.strip())

    def regenerate_from(self, index):
        """从选中的回答开始重答（退回它之前那条用户消息）。"""
        thread_id = self.active_thread_id
        history = self.conversations[thread_id]

        question, question_index = question_before(history, index)
        if question is None:
            return

        del history[question_index:]
        self.save_conversations()
        self.render_conversation(thread_id)
        self.send_question(question)

    def delete_message(self, index):
        thread_id = self.active_thread_id
        history = self.conversations[thread_id]
        if not (0 <= index < len(history)):
            return

        del history[index]
        self.save_conversations()
        self.render_conversation(thread_id)
        self.update_attachment_display()
        self.filter_sessions(self.session_search.text())
        self.statusBar().showMessage("已删除一条消息", 3000)

    def truncate_from(self, index):
        """删掉这条及其之后的全部消息。"""
        thread_id = self.active_thread_id
        history = self.conversations[thread_id]

        if truncate_history(history, index) is None:
            return

        self.save_conversations()
        self.render_conversation(thread_id)
        self.update_attachment_display()
        self.filter_sessions(self.session_search.text())
        self.statusBar().showMessage("已截断该消息及其之后的内容", 3000)

    def rename_conversation(self):
        item = self.session_list.currentItem()
        if item is None:
            return
        thread_id = item.data(Qt.ItemDataRole.UserRole)
        title, accepted = QInputDialog.getText(
            self, "重命名对话", "对话名称：", text=self.titles[thread_id]
        )
        if accepted and title.strip():
            title = title.strip()
            self.titles[thread_id] = title
            item.setText(title)
            self.save_conversations()
            self.filter_sessions(self.session_search.text())
            self.update_title_label()

    def delete_conversation(self):
        item = self.session_list.currentItem()
        if item is None:
            return
        thread_id = item.data(Qt.ItemDataRole.UserRole)
        answer = QMessageBox.question(
            self,
            "删除对话",
            f"确定删除“{self.titles[thread_id]}”及其聊天记录吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        del self.conversations[thread_id]
        del self.titles[thread_id]
        self.conversation_providers.pop(thread_id, None)
        del self.pending_files[thread_id]
        self.session_list.takeItem(self.session_list.row(item))
        if self.session_list.count() == 0:
            self.create_conversation()
        else:
            self.session_list.setCurrentRow(0)
        self.save_conversations()
        self.filter_sessions(self.session_search.text())

    def add_files(self):
        if self.active_thread_id is None:
            return
        extensions = " ".join(
            f"*{suffix}" for suffix in sorted(SUPPORTED_EXTENSIONS)
        )
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            "选择要读取的文件",
            "",
            f"支持的文件 ({extensions})",
        )
        selected = self.pending_files[self.active_thread_id]
        for path in paths:
            if path not in selected:
                selected.append(path)
        self.update_attachment_display()

    def clear_files(self):
        if self.active_thread_id is None:
            return
        self.pending_files[self.active_thread_id].clear()
        self.update_attachment_display()

    def update_attachment_display(self):
        files = self.pending_files.get(self.active_thread_id, [])
        if files:
            names = "、".join(Path(path).name for path in files)
            self.attachment_label.setText(f"附件：{names}")
            self.attachment_label.setToolTip("\n".join(files))
        else:
            self.attachment_label.setText("未选择附件")
            self.attachment_label.setToolTip("")

        history = self.conversations.get(self.active_thread_id, [])
        has_answer = any(role == "assistant" for role, _ in history)
        self.clear_files_action.setEnabled(bool(files) and not self.busy)
        self.copy_action.setEnabled(not self.busy and has_answer)
        self.regenerate_action.setEnabled(not self.busy and has_answer)

    def copy_latest_answer(self):
        if self.active_thread_id is None:
            return
        for role, text in reversed(self.conversations[self.active_thread_id]):
            if role == "assistant":
                QApplication.clipboard().setText(text)
                return

    def set_thinking(self, active, thread_id=None):
        if not active:
            self.thinking_timer.stop()
            self.thinking_thread_id = None
            self.thinking_label.clear()
            return
        self.thinking_thread_id = thread_id
        self.thinking_dots = 0
        self.update_thinking_animation()
        self.thinking_timer.start()

    def update_thinking_animation(self):
        self.thinking_dots = self.thinking_dots % 3 + 1
        self.thinking_label.setText("AI 正在思考" + "·" * self.thinking_dots)

    def on_send(self):
        if self.busy:
            self.stop_generation()
            return
        if self.active_thread_id is None:
            return

        question = self.input_box.text().strip()
        file_paths = list(self.pending_files[self.active_thread_id])
        if not question and not file_paths:
            return

        self.input_box.clear()
        self.pending_files[self.active_thread_id].clear()
        self.update_attachment_display()
        self.send_question(question, file_paths)

    def send_question(self, question, file_paths=None):
        """把一个问题发出去；新提问和「重新生成」共用这段逻辑。"""
        if self.active_thread_id is None:
            return

        thread_id = self.active_thread_id
        file_paths = list(file_paths or [])
        provider = self.model_combo.currentText()
        history = self.conversations[thread_id]
        # 本轮之前的对话作为模型上下文，附件正文另外拼在本轮提示里
        prior_history = list(history)
        if not history and self.titles[thread_id] == "新对话":
            title_source = question or (
                Path(file_paths[0]).stem if file_paths else "新对话"
            )
            title = title_source[:24] + ("..." if len(title_source) > 24 else "")
            self.titles[thread_id] = title
            current = self.session_list.currentItem()
            if current is not None:
                current.setText(title)
            self.filter_sessions(self.session_search.text())
            self.update_title_label()

        visible_question = question or "请阅读并总结附件。"
        if file_paths:
            file_names = "、".join(Path(path).name for path in file_paths)
            visible_question += f"\n附件：{file_names}"

        history.append(("user", visible_question))
        self.append_tracked("user", visible_question, len(history) - 1)
        self.save_conversations()
        self.chat_area.append(f"<b style='color:{COLORS['ai_label']}'>AI：</b>")
        # 记下流式内容从哪一块开始，回答结束后整段替换成正式渲染
        self.streaming_block = self.chat_area.document().blockCount() - 1
        self.set_thinking(True, thread_id)
        self.set_busy(True)

        self.worker = AIWorker(question, thread_id, file_paths, provider, prior_history)
        self.worker.chunk_received.connect(self.on_response_chunk)
        self.worker.tool_started.connect(self.on_tool_started)
        self.worker.retrying.connect(self.on_retrying)
        self.worker.response_ready.connect(self.on_response)
        self.worker.start()

    def regenerate_last_answer(self):
        """撤回最后一条回答（及其后的内容），用同一个问题再问一次。"""
        if self.busy or self.active_thread_id is None:
            return

        thread_id = self.active_thread_id
        history = self.conversations[thread_id]
        last_question_index = None
        for index in range(len(history) - 1, -1, -1):
            if history[index][0] == "user":
                last_question_index = index
                break
        if last_question_index is None:
            return

        question = history[last_question_index][1]
        del history[last_question_index:]
        self.save_conversations()
        self.render_conversation(thread_id)
        self.send_question(question)

    def stop_generation(self):
        worker = getattr(self, "worker", None)
        if worker is None or not self.busy:
            return
        worker.cancel()
        self.statusBar().showMessage("正在停止…", 3000)

    def on_response_chunk(self, text, thread_id):
        if thread_id == self.thinking_thread_id:
            self.set_thinking(False)
        self.chat_area.moveCursor(QTextCursor.MoveOperation.End)
        self.chat_area.insertPlainText(text)
        self.chat_area.ensureCursorVisible()

    def on_tool_started(self, tool_name, thread_id):
        """模型开始调用工具时在状态栏提示，长工具链不再像卡死。"""
        self.statusBar().showMessage(f"正在调用工具：{tool_name}…")

    def on_retrying(self, attempt, thread_id):
        """网络抖动时会自动重试一次，让用户知道在等什么。"""
        self.statusBar().showMessage(f"网络异常，正在重试（第 {attempt} 次）…")

    def on_response(self, text, thread_id, streamed_length, tool_events=None):
        if thread_id == self.thinking_thread_id:
            self.set_thinking(False)

        history = self.conversations[thread_id]
        new_entries = [("tool", event) for event in tool_events or []]
        new_entries.append(("assistant", text))
        start_index = len(history)
        history.extend(new_entries)

        if thread_id == self.active_thread_id:
            # 只把新消息追加进去，不再整段重绘（长会话下省很多时间）
            self.drop_streaming_block()
            for offset, (role, content) in enumerate(new_entries):
                self.append_tracked(role, content, start_index + offset)

        self.save_conversations()
        self.set_busy(False)
        self.statusBar().clearMessage()
        self.filter_sessions(self.session_search.text())

    def set_busy(self, busy):
        self.busy = busy
        self.model_combo.setEnabled(not busy)
        self.settings_btn.setEnabled(not busy)
        self.input_box.setEnabled(not busy)
        # 忙时按钮变成「停止」，所以始终可点
        self.send_btn.setText("停止" if busy else "发送")
        self.send_btn.setEnabled(True)
        self.presets_button.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.new_button.setEnabled(not busy)
        self.rename_action.setEnabled(not busy)
        self.delete_action.setEnabled(not busy)
        self.add_files_button.setEnabled(not busy)
        self.update_state_label(busy)

        files = self.pending_files.get(self.active_thread_id, [])
        has_answer = any(
            role == "assistant"
            for role, _ in self.conversations.get(self.active_thread_id, [])
        )
        self.clear_files_action.setEnabled(not busy and bool(files))
        self.copy_action.setEnabled(not busy and has_answer)
        self.regenerate_action.setEnabled(not busy and has_answer)

    def update_state_label(self, busy=None):
        """顶栏状态点：就绪 / 生成中。"""
        busy = self.busy if busy is None else busy
        if busy:
            self.state_label.setText("● 生成中…")
            self.state_label.setStyleSheet(f"color:{COLORS['state_busy']};")
        else:
            self.state_label.setText("● 就绪")
            self.state_label.setStyleSheet(f"color:{COLORS['state_ready']};")

    def update_title_label(self):
        thread_id = self.active_thread_id
        title = self.titles.get(thread_id, "新对话") if thread_id else "新对话"
        self.title_label.setText(title)
        self.title_label.setToolTip(title)

"""设置、插件与插件市场对话框。"""
import os

from dotenv import set_key
from PySide6.QtCore import QThread, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QVBoxLayout,
)

from error_log import log_directory
from ui.theme import COLORS, THEME_LABELS, current_theme

import agent
from plugin_market import (
    ENV_MARKET_URL,
    MarketError,
    fetch_catalog,
    install_plugin,
    market_status,
    market_url,
    uninstall_plugin,
    validate_plugin_source,
)
from providers import (
    ENV_CUSTOM_API_KEY,
    ENV_CUSTOM_BASE_URL,
    ENV_CUSTOM_MODEL,
    ENV_DEEPSEEK_KEY,
    ENV_MAX_TOKENS,
    ENV_OPENAI_KEY,
    ENV_TEMPERATURE,
    custom_config_error,
    env_file_path,
    parse_generation_options,
)
from updater import APP_VERSION, UPDATE_MANIFEST_ENV


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("API 设置")
        self.resize(540, 560)
        layout = QFormLayout(self)

        self.theme_combo = QComboBox()
        for name, label in THEME_LABELS.items():
            self.theme_combo.addItem(label, name)
        theme_index = self.theme_combo.findData(current_theme())
        self.theme_combo.setCurrentIndex(max(theme_index, 0))
        layout.addRow("外观:", self.theme_combo)
        self.theme = current_theme()

        self.deepseek_input = QLineEdit(os.getenv("DEEPSEEK_API_KEY", ""))
        self.deepseek_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.openai_input = QLineEdit(os.getenv("OPENAI_API_KEY", ""))
        self.openai_input.setEchoMode(QLineEdit.EchoMode.Password)

        layout.addRow("DeepSeek Key:", self.deepseek_input)
        layout.addRow("OpenAI Key:", self.openai_input)

        self.search_status = QLabel()
        self.search_status.setWordWrap(True)
        self.refresh_search_status()
        layout.addRow("联网搜索:", self.search_status)

        self.custom_section = QLabel("自定义接口（OpenAI 兼容，可留空）")
        self.custom_section.setStyleSheet(
            f"color: {COLORS['section_title']}; padding-top: 6px;"
        )
        layout.addRow(self.custom_section)

        self.base_url_input = QLineEdit(os.getenv(ENV_CUSTOM_BASE_URL, ""))
        self.base_url_input.setPlaceholderText(
            "https://api.example.com/v1 或 http://localhost:11434/v1"
        )
        layout.addRow("接口地址:", self.base_url_input)

        self.custom_model_input = QLineEdit(os.getenv(ENV_CUSTOM_MODEL, ""))
        self.custom_model_input.setPlaceholderText(
            "该服务暴露的模型名，例如 qwen2.5、gpt-4o-mini"
        )
        layout.addRow("模型名称:", self.custom_model_input)

        self.custom_key_input = QLineEdit(os.getenv(ENV_CUSTOM_API_KEY, ""))
        self.custom_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.custom_key_input.setPlaceholderText("本地服务通常可以留空")
        layout.addRow("接口 Key:", self.custom_key_input)

        layout.addRow("当前版本:", QLabel(APP_VERSION))

        self.generation_section = QLabel("生成参数（留空则用模型默认值）")
        self.generation_section.setStyleSheet(
            f"color: {COLORS['section_title']}; padding-top: 6px;"
        )
        layout.addRow(self.generation_section)

        self.temperature_input = QLineEdit(os.getenv(ENV_TEMPERATURE, ""))
        self.temperature_input.setPlaceholderText("0~2，越低越稳定，例如 0.3")
        layout.addRow("温度:", self.temperature_input)

        self.max_tokens_input = QLineEdit(os.getenv(ENV_MAX_TOKENS, ""))
        self.max_tokens_input.setPlaceholderText("最大输出 token，例如 2048")
        layout.addRow("最大输出 token:", self.max_tokens_input)

        self.market_input = QLineEdit(os.getenv(ENV_MARKET_URL, ""))
        self.market_input.setPlaceholderText("https://example.com/plugins/index.json")
        layout.addRow("插件市场地址:", self.market_input)

        self.update_input = QLineEdit(os.getenv(UPDATE_MANIFEST_ENV, ""))
        self.update_input.setPlaceholderText(
            "https://example.com/updates/manifest.json（可留空）"
        )
        layout.addRow("更新清单地址:", self.update_input)

        self.log_button = QPushButton("打开错误日志目录")
        self.log_button.clicked.connect(self.open_log_directory)
        layout.addRow("错误日志:", self.log_button)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save_settings)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def refresh_search_status(self):
        """联网搜索是可选功能：没配 Key 时明确告诉用户，而不是让应用起不来。"""
        key = os.getenv("TAVILY_API_KEY", "").strip()
        if not key:
            self.search_status.setText(
                "未配置 TAVILY_API_KEY，搜索工具不可用，其余功能正常"
            )
            self.search_status.setStyleSheet(f"color: {COLORS['warning']};")
            return

        if not agent.search_available():
            self.search_status.setText(
                "已填写 Key，但搜索工具初始化失败（原因见错误日志）"
            )
            self.search_status.setStyleSheet(f"color: {COLORS['warning']};")
            return

        self.search_status.setText("已配置（tavily_search 可用）")
        self.search_status.setStyleSheet(f"color: {COLORS['success']};")

    def save_settings(self):
        env_path = env_file_path()
        base_url = self.base_url_input.text().strip()
        custom_model = self.custom_model_input.text().strip()
        config_error = custom_config_error(base_url, custom_model)
        if config_error:
            QMessageBox.warning(self, "自定义接口配置不完整", config_error)
            return

        market_address = self.market_input.text().strip()
        if market_address:
            try:
                validate_plugin_source(market_address, "插件市场地址")
            except MarketError as error:
                QMessageBox.warning(self, "插件市场地址不合法", str(error))
                return

        update_address = self.update_input.text().strip()
        if update_address:
            try:
                validate_plugin_source(update_address, "更新清单地址")
            except MarketError as error:
                QMessageBox.warning(self, "更新清单地址不合法", str(error))
                return

        try:
            parse_generation_options(
                self.temperature_input.text(), self.max_tokens_input.text()
            )
        except ValueError as error:
            QMessageBox.warning(self, "生成参数不合法", str(error))
            return

        self.theme = self.theme_combo.currentData() or self.theme

        api_keys = {
            ENV_DEEPSEEK_KEY: self.deepseek_input.text().strip(),
            ENV_OPENAI_KEY: self.openai_input.text().strip(),
            ENV_CUSTOM_BASE_URL: base_url,
            ENV_CUSTOM_MODEL: custom_model,
            ENV_CUSTOM_API_KEY: self.custom_key_input.text().strip(),
            ENV_MARKET_URL: market_address,
            UPDATE_MANIFEST_ENV: update_address,
            ENV_TEMPERATURE: self.temperature_input.text().strip(),
            ENV_MAX_TOKENS: self.max_tokens_input.text().strip(),
        }
        try:
            for env_name, value in api_keys.items():
                set_key(str(env_path), env_name, value)
                os.environ[env_name] = value
        except OSError as error:
            QMessageBox.critical(self, "保存失败", f"无法保存配置：\n{error}")
            return
        self.accept()

    def open_log_directory(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_directory())))


# ---------- 插件对话框 ----------
class PluginsDialog(QDialog):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("插件")
        self.resize(680, 470)

        layout = QVBoxLayout(self)

        self.directory_label = QLabel()
        self.directory_label.setWordWrap(True)
        self.directory_label.setStyleSheet(f"color: {COLORS['section_title']};")
        self.directory_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.directory_label)

        self.plugin_list = QListWidget()
        self.plugin_list.currentItemChanged.connect(self.on_selection_changed)
        self.plugin_list.itemChanged.connect(self.on_item_changed)
        layout.addWidget(self.plugin_list, 1)

        self.detail_label = QLabel()
        self.detail_label.setWordWrap(True)
        self.detail_label.setMinimumHeight(96)
        self.detail_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.detail_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.detail_label)

        button_layout = QHBoxLayout()
        self.refresh_button = QPushButton("重新扫描")
        self.refresh_button.clicked.connect(self.reload_plugins)
        button_layout.addWidget(self.refresh_button)

        self.folder_button = QPushButton("打开插件目录")
        self.folder_button.clicked.connect(self.open_plugin_directory)
        button_layout.addWidget(self.folder_button)

        self.market_button = QPushButton("浏览插件市场…")
        self.market_button.clicked.connect(self.open_market)
        button_layout.addWidget(self.market_button)
        button_layout.addStretch()

        self.close_button = QPushButton("关闭")
        self.close_button.clicked.connect(self.accept)
        button_layout.addWidget(self.close_button)
        layout.addLayout(button_layout)

        self.reload_plugins()

    def reload_plugins(self):
        self.manager.ensure_dir()
        records = self.manager.scan()
        self.directory_label.setText(
            f"插件目录：{self.manager.plugin_dir}\n"
            "把 .py 文件放进该目录（需定义 register(context) 返回工具），勾选表示启用；"
            "改动在下一次提问时生效。插件是任意 Python 代码，只装你信得过的。"
        )

        self.plugin_list.blockSignals(True)
        self.plugin_list.clear()
        for record in records:
            item = QListWidgetItem(self.describe_record(record))
            item.setData(Qt.ItemDataRole.UserRole, record.key)
            flags = item.flags()
            if record.ok:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            else:
                flags &= ~Qt.ItemFlag.ItemIsUserCheckable
            item.setFlags(flags)
            item.setCheckState(
                Qt.CheckState.Checked
                if record.ok and record.enabled
                else Qt.CheckState.Unchecked
            )
            self.plugin_list.addItem(item)
        self.plugin_list.blockSignals(False)

        if self.plugin_list.count():
            self.plugin_list.setCurrentRow(0)
        else:
            self.detail_label.setText("还没有插件。把 .py 文件放进上面的目录后点「重新扫描」。")

    @staticmethod
    def describe_record(record):
        if record.error:
            return f"⚠ {record.name} — 加载失败"
        version = f" v{record.version}" if record.version else ""
        tool_names = "、".join(tool.name for tool in record.tools) or "无工具"
        return f"{record.name}{version} — {len(record.tools)} 个工具：{tool_names}"

    def find_record(self, key):
        for record in self.manager.records():
            if record.key == key:
                return record
        return None

    def on_selection_changed(self, current, _previous):
        if current is None:
            self.detail_label.clear()
            return
        record = self.find_record(current.data(Qt.ItemDataRole.UserRole))
        if record is None:
            self.detail_label.clear()
            return

        lines = [f"文件：{record.path}"]
        if record.description:
            lines.append(f"说明：{record.description}")
        if record.error:
            lines.append(f"错误：{record.error}")
        else:
            tool_names = "、".join(tool.name for tool in record.tools) or "无"
            lines.append(f"工具：{tool_names}")
        self.detail_label.setText("\n".join(lines))

    def on_item_changed(self, item):
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        record = self.find_record(key)
        if record is None or not record.ok:
            return
        enabled = item.checkState() == Qt.CheckState.Checked
        if not self.manager.set_enabled(key, enabled):
            QMessageBox.warning(
                self,
                "无法保存插件开关",
                "插件状态保存失败，本次修改只在当前运行期间有效。",
            )

    def open_plugin_directory(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.manager.ensure_dir())))

    def open_market(self):
        dialog = MarketDialog(self.manager, self)
        dialog.exec()
        self.reload_plugins()


# ---------- 插件市场对话框 ----------
class MarketFetchWorker(QThread):
    """后台拉取市场索引，避免网络慢时卡住界面。"""

    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, url, parent=None):
        super().__init__(parent)
        self.url = url

    def run(self):
        try:
            plugins = fetch_catalog(self.url)
        except MarketError as error:
            self.failed.emit(str(error))
            return
        except Exception as error:  # 线程里绝不能把异常抛出去
            self.failed.emit(f"{type(error).__name__}: {error}")
            return
        self.finished_ok.emit(plugins)


class MarketDialog(QDialog):
    """列出市场里的插件，支持安装 / 更新 / 卸载。"""

    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.setWindowTitle("插件市场")
        self.resize(780, 540)
        self.market_url = market_url()
        self.plugins = []

        layout = QVBoxLayout(self)

        self.source_label = QLabel()
        self.source_label.setObjectName("mutedLabel")
        self.source_label.setWordWrap(True)
        self.source_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self.source_label)

        self.warning_label = QLabel(
            "安装插件等于允许它在你的电脑上运行代码，请只安装你信任的来源。"
        )
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet(f"color:{COLORS['warning']};")
        layout.addWidget(self.warning_label)

        self.plugin_list = QListWidget()
        self.plugin_list.currentItemChanged.connect(self.on_selection_changed)
        layout.addWidget(self.plugin_list, 1)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        button_layout = QHBoxLayout()
        self.refresh_button = QPushButton("刷新")
        self.refresh_button.clicked.connect(self.reload)
        button_layout.addWidget(self.refresh_button)

        self.install_button = QPushButton("安装 / 更新")
        self.install_button.setObjectName("primaryButton")
        self.install_button.setEnabled(False)
        self.install_button.clicked.connect(self.install_selected)
        button_layout.addWidget(self.install_button)

        self.uninstall_button = QPushButton("卸载")
        self.uninstall_button.setEnabled(False)
        self.uninstall_button.clicked.connect(self.uninstall_selected)
        button_layout.addWidget(self.uninstall_button)

        button_layout.addStretch()
        self.close_button = QPushButton("关闭")
        self.close_button.clicked.connect(self.close)
        button_layout.addWidget(self.close_button)
        layout.addLayout(button_layout)

        self.fetch_worker = None

        if self.market_url:
            self.source_label.setText(f"市场地址：{self.market_url}")
        else:
            self.source_label.setText(
                "还没有配置插件市场地址：在「⚙️ 设置」里填写，"
                "或把 PLUGIN_MARKET_URL 写进 .env。"
            )
            self.refresh_button.setEnabled(False)

        self.reload()

    # ---------- 数据 ----------
    def installed_version(self, plugin):
        for record in self.manager.records():
            if record.key == plugin.file_name:
                return record.version or "未知版本"
        return None

    def selected_plugin(self):
        item = self.plugin_list.currentItem()
        if item is None:
            return None
        plugin_id = item.data(Qt.ItemDataRole.UserRole)
        for plugin in self.plugins:
            if plugin.id == plugin_id:
                return plugin
        return None

    # ---------- 列表 ----------
    def reload(self):
        if not self.market_url:
            self.plugins = []
            self.plugin_list.clear()
            self.status_label.setText("没有市场地址，无法获取插件列表。")
            return

        worker = self.fetch_worker
        if worker is not None and worker.isRunning():
            return

        self.status_label.setText("正在获取插件列表…")
        self.refresh_button.setEnabled(False)
        self.install_button.setEnabled(False)
        self.uninstall_button.setEnabled(False)

        worker = MarketFetchWorker(self.market_url, self)
        worker.finished_ok.connect(self.on_catalog_ready)
        worker.failed.connect(self.on_catalog_failed)
        worker.finished.connect(worker.deleteLater)
        self.fetch_worker = worker
        worker.start()

    def on_catalog_ready(self, plugins):
        self.plugins = list(plugins)
        self.refresh_button.setEnabled(True)
        self.populate()
        self.status_label.setText(f"共 {len(self.plugins)} 个插件")

    def on_catalog_failed(self, message):
        self.plugins = []
        self.plugin_list.clear()
        self.refresh_button.setEnabled(True)
        self.status_label.setText(f"获取失败：{message}")

    def closeEvent(self, event):
        worker = self.fetch_worker
        if worker is not None and worker.isRunning():
            self.status_label.setText("正在获取插件列表，完成后再关闭。")
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self):
        worker = self.fetch_worker
        if worker is not None and worker.isRunning():
            self.status_label.setText("正在获取插件列表，完成后再关闭。")
            return
        super().reject()

    def populate(self):
        self.manager.scan()
        self.plugin_list.blockSignals(True)
        self.plugin_list.clear()
        for plugin in self.plugins:
            installed = self.installed_version(plugin)
            head = f"{plugin.name}  v{plugin.version}"
            if plugin.description:
                head += f" — {plugin.description}"
            status = market_status(plugin, installed)
            if plugin.requires_newer_app():
                status += f"；需要应用 ≥ {plugin.min_app_version}"
            item = QListWidgetItem(f"{head}    [{status}]")
            item.setData(Qt.ItemDataRole.UserRole, plugin.id)
            self.plugin_list.addItem(item)
        self.plugin_list.blockSignals(False)

        if self.plugin_list.count():
            self.plugin_list.setCurrentRow(0)
        else:
            self.status_label.setText("市场里还没有插件")

    def on_selection_changed(self, current, _previous):
        plugin = self.selected_plugin()
        if plugin is None:
            self.install_button.setEnabled(False)
            self.uninstall_button.setEnabled(False)
            return
        self.install_button.setEnabled(not plugin.requires_newer_app())
        self.uninstall_button.setEnabled(self.installed_version(plugin) is not None)

    # ---------- 操作 ----------
    def install_selected(self):
        plugin = self.selected_plugin()
        if plugin is None:
            return
        if plugin.requires_newer_app():
            QMessageBox.warning(
                self,
                "应用版本过低",
                f"该插件要求应用版本不低于 {plugin.min_app_version}，"
                f"当前是 {APP_VERSION}。",
            )
            return

        answer = QMessageBox.question(
            self,
            "确认安装",
            f"要安装「{plugin.name}」v{plugin.version} 吗？\n\n"
            f"作者：{plugin.author or '未提供'}\n"
            f"来源：{plugin.url}\n\n"
            "安装后它会在本机运行代码，只安装你信任的来源。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.status_label.setText("正在下载并校验…")
        QApplication.processEvents()
        try:
            path = install_plugin(plugin, self.manager.plugin_dir)
        except MarketError as error:
            QMessageBox.critical(self, "安装失败", str(error))
            self.status_label.setText(f"安装失败：{error}")
            return

        self.manager.scan()
        self.manager.set_enabled(plugin.file_name, True)
        self.populate()
        self.on_selection_changed(self.plugin_list.currentItem(), None)
        self.status_label.setText(f"已安装：{path}")

    def uninstall_selected(self):
        plugin = self.selected_plugin()
        if plugin is None:
            return

        answer = QMessageBox.question(
            self,
            "卸载插件",
            f"确定删除「{plugin.name}」吗？\n文件：{plugin.file_name}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            removed = uninstall_plugin(plugin.id, self.manager.plugin_dir)
        except (MarketError, OSError) as error:
            QMessageBox.critical(self, "卸载失败", str(error))
            return

        self.manager.scan()
        self.populate()
        self.on_selection_changed(self.plugin_list.currentItem(), None)
        self.status_label.setText("已卸载" if removed else "文件不存在，已刷新列表")


# ---------- 主窗口 ----------

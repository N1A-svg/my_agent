"""应用入口：创建 QApplication、套主题、设置图标、打开主窗口。

所有导入都放进 main()，这样「导入期崩溃」也能被兜底记录下来——之前就出现过
缺 TAVILY_API_KEY 导致启动直接弹英文错误框、没有任何线索的情况。
"""
import sys


def _report_startup_failure(error, show_dialog=True, log_path=None):
    """启动失败时写下日志，并尽量给用户一个看得懂的提示。"""
    detail = f"{type(error).__name__}: {error}"
    location = ""

    try:
        from error_log import record_error

        path = record_error("startup", error, log_path)
        if path is not None:
            location = f"\n\n错误日志：{path}"
    except Exception:
        pass

    if not show_dialog:
        print(detail + location, file=sys.stderr)
        return

    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication.instance() or QApplication([])
        QMessageBox.critical(
            None, "启动失败", f"应用启动时出错：\n\n{detail}{location}"
        )
    except Exception:
        print(detail + location, file=sys.stderr)


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication

        from ui.icon import app_icon
        from ui.main_window import MainWindow
        from ui.theme import apply_theme

        app = QApplication(sys.argv)
        apply_theme(app)
        app.setWindowIcon(app_icon())
        window = MainWindow()
        window.show()
        return app.exec()
    except Exception as error:
        _report_startup_failure(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())

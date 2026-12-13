"""错误日志：把运行期异常写到本地文件，方便事后排查。

打包版存 `%APPDATA%\\DataScope\\error.log`，开发时存项目根 `error.log`。
超过 1 MB 滚动成 `error.log.1`（只保留一份历史）。
"""
from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path

import app_info

LOG_FILE_NAME = "error.log"
MAX_LOG_BYTES = 1024 * 1024


def default_log_path() -> Path:
    """打包后放 %APPDATA%，开发时放项目根（和 memory.json 等一致）。"""
    return app_info.storage_dir() / LOG_FILE_NAME


def log_directory() -> Path:
    return default_log_path().parent


def record_error(context: str, error: BaseException, path: Path | None = None) -> Path | None:
    """追加一条错误记录；写盘失败返回 None，绝不让记日志本身再抛错。"""
    target = Path(path) if path else default_log_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.stat().st_size > MAX_LOG_BYTES:
            rotated = target.with_name(target.name + ".1")
            rotated.unlink(missing_ok=True)
            target.replace(rotated)

        timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S%z")
        details = "".join(
            traceback.format_exception(type(error), error, error.__traceback__)
        )
        with target.open("a", encoding="utf-8") as log_file:
            log_file.write(f"\n[{timestamp}] {context}\n{details}")
    except OSError:
        return None
    return target

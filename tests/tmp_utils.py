"""测试用临时目录。

不用 tempfile.TemporaryDirectory：它会创建带严格 DACL 的目录，在受限沙箱里
连自己新建的文件都写不进去，导致测试出现与代码无关的 PermissionError。
"""
from __future__ import annotations

import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def temp_dir(prefix: str = "dsh-test"):
    """给出一段测试专用的临时目录，退出时尽力清理。"""
    base = Path(tempfile.gettempdir()) / f"{prefix}-{uuid.uuid4().hex}"
    base.mkdir(parents=True, exist_ok=False)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)

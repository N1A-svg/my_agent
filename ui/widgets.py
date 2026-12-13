"""输入框：Ctrl+V 时如果剪贴板是图片，就存成临时 PNG 当附件。"""
from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QLineEdit

PASTE_DIR_NAME = "dsh-pasted"


def pasted_image_path(directory: Path | None = None) -> Path:
    """给粘贴的图片生成一个唯一路径（不落盘）。"""
    base = Path(directory) if directory else Path(tempfile.gettempdir()) / PASTE_DIR_NAME
    return base / f"paste-{uuid4().hex}.png"


class InputBox(QLineEdit):
    """普通单行输入框，额外支持把剪贴板图片转成附件。"""

    image_pasted = Signal(str)

    def canInsertFromMimeData(self, source) -> bool:
        if source.hasImage():
            return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:
        if source.hasImage():
            image = source.imageData()
            # 不同平台/来源可能给 QImage 或 QPixmap
            if isinstance(image, QPixmap):
                image = image.toImage()
            if isinstance(image, QImage) and not image.isNull():
                target = pasted_image_path()
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    saved = image.save(str(target), "PNG")
                except OSError:
                    saved = False
                if saved:
                    self.image_pasted.emit(str(target))
                    return
        super().insertFromMimeData(source)

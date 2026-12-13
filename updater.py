from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal

import app_info


APP_VERSION = "2.1.2"
UPDATE_MANIFEST_ENV = "DEEPSEEK_ASSISTANT_UPDATE_MANIFEST_URL"
APP_EXECUTABLE = app_info.APP_EXE
MAX_MANIFEST_SIZE = 1024 * 1024
MAX_PACKAGE_SIZE = 2 * 1024 * 1024 * 1024
MAX_PACKAGE_FILES = 100_000


def update_manifest_url() -> str:
    """当前配置的更新清单地址。

    每次调用都重新读环境变量——在设置里改完不用重启应用（清单本身仍只在启动时检查）。
    """
    return os.getenv(UPDATE_MANIFEST_ENV, "").strip()


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    sha256: str
    notes: str = ""


def _https_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("更新地址必须使用 HTTPS")
    return value


def _version_key(value: str) -> tuple[int, int, int, int]:
    if not re.fullmatch(r"v?\d+(?:\.\d+){1,3}", value):
        raise ValueError("版本号必须是数字格式，例如 1.2.3")
    parts = value.removeprefix("v").split(".")
    return tuple(int(part) for part in (parts + ["0"] * 4)[:4])


def get_update_info(manifest_url: str | None = None) -> UpdateInfo | None:
    if manifest_url is None:
        manifest_url = update_manifest_url()
    if not manifest_url:
        return None

    request = Request(_https_url(manifest_url), headers={"User-Agent": app_info.USER_AGENT})
    with urlopen(request, timeout=10) as response:
        _https_url(response.geturl())
        raw_manifest = response.read(MAX_MANIFEST_SIZE + 1)
    if len(raw_manifest) > MAX_MANIFEST_SIZE:
        raise ValueError("更新清单超过大小限制")

    manifest = json.loads(raw_manifest.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("更新清单必须是 JSON 对象")
    version = manifest.get("version")
    package_url = manifest.get("url")
    digest = manifest.get("sha256")
    if not all(isinstance(value, str) for value in (version, package_url, digest)):
        raise ValueError("更新清单字段格式错误")
    package_url = _https_url(package_url)
    digest = digest.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("更新清单中的 SHA-256 格式错误")
    if _version_key(version) <= _version_key(APP_VERSION):
        return None

    notes = manifest.get("notes", "")
    if not isinstance(notes, str):
        raise ValueError("更新说明必须是字符串")
    return UpdateInfo(version, package_url, digest, notes)


def _validate_archive(archive: zipfile.ZipFile, app_directory_name: str) -> int:
    entries = archive.infolist()
    if not entries or len(entries) > MAX_PACKAGE_FILES:
        raise ValueError("更新包文件数量不合法")

    expanded_size = 0
    for entry in entries:
        name = entry.filename
        posix_path = PurePosixPath(name)
        windows_path = PureWindowsPath(name)
        if (
            not name
            or "\\" in name
            or posix_path.is_absolute()
            or windows_path.is_absolute()
            or windows_path.drive
            or any(part in ("", ".", "..") or ":" in part for part in posix_path.parts)
            or not posix_path.parts
            or posix_path.parts[0] != app_directory_name
        ):
            raise ValueError("更新包包含不安全或不匹配的路径")
        if stat.S_ISLNK(entry.external_attr >> 16):
            raise ValueError("更新包不允许包含符号链接")
        expanded_size += entry.file_size
        if expanded_size > MAX_PACKAGE_SIZE:
            raise ValueError("更新包解压后超过大小限制")

    return expanded_size


def stage_update(
    info: UpdateInfo,
    installation_directory: Path,
    executable_name: str = APP_EXECUTABLE,
) -> tuple[Path, Path]:
    installation_directory = installation_directory.resolve()
    installation_directory.parent.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(
        prefix=f".{installation_directory.name}.update-",
        dir=installation_directory.parent,
    ))
    archive_path = staging_root / "update.zip"
    extraction_root = staging_root / "extracted"
    extraction_root.mkdir()

    try:
        digest = hashlib.sha256()
        total_size = 0
        request = Request(_https_url(info.url), headers={"User-Agent": app_info.USER_AGENT})
        with urlopen(request, timeout=30) as response, archive_path.open("wb") as package_file:
            _https_url(response.geturl())
            while chunk := response.read(1024 * 1024):
                total_size += len(chunk)
                if total_size > MAX_PACKAGE_SIZE:
                    raise ValueError("更新包下载超过大小限制")
                digest.update(chunk)
                package_file.write(chunk)

        if not hmac.compare_digest(digest.hexdigest(), info.sha256.lower()):
            raise ValueError("更新包 SHA-256 校验失败")

        with zipfile.ZipFile(archive_path) as archive:
            _validate_archive(archive, installation_directory.name)
            archive.extractall(extraction_root)

        staged_application = extraction_root / installation_directory.name
        if not (staged_application / executable_name).is_file():
            raise ValueError("更新包缺少应用程序 EXE")
        if not (staged_application / "_internal").is_dir():
            raise ValueError("更新包缺少应用运行依赖目录")
        archive_path.unlink()
        return staged_application, staging_root
    except Exception:
        shutil.rmtree(staging_root, ignore_errors=True)
        raise


_UPDATER_SCRIPT = r"""
param([int]$ProcessId, [string]$InstallDir, [string]$StagedDir, [string]$StagingRoot, [string]$ExecutableName)
$ErrorActionPreference = 'Stop'
$backupDir = "$InstallDir.backup-$([guid]::NewGuid().ToString('N'))"
while (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 300 }
try {
    Move-Item -LiteralPath $InstallDir -Destination $backupDir
    try {
        Move-Item -LiteralPath $StagedDir -Destination $InstallDir
        Start-Process -FilePath (Join-Path $InstallDir $ExecutableName) -WorkingDirectory $InstallDir
    } catch {
        if (Test-Path -LiteralPath $InstallDir) { Remove-Item -LiteralPath $InstallDir -Recurse -Force }
        Move-Item -LiteralPath $backupDir -Destination $InstallDir
        Start-Process -FilePath (Join-Path $InstallDir $ExecutableName) -WorkingDirectory $InstallDir
        throw
    }
    Remove-Item -LiteralPath $backupDir -Recurse -Force
} catch {
    $logPath = Join-Path $env:TEMP 'DataScope-update-error.log'
    [System.IO.File]::WriteAllText($logPath, ($_ | Out-String))
} finally {
    if (Test-Path -LiteralPath $StagingRoot) { Remove-Item -LiteralPath $StagingRoot -Recurse -Force }
    if (Test-Path -LiteralPath $PSCommandPath) { Remove-Item -LiteralPath $PSCommandPath -Force }
}
"""


def launch_update_helper(staged_directory: Path, staging_root: Path) -> None:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        raise RuntimeError("自动替换仅支持 Windows 打包版本")
    powershell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    if not powershell:
        raise RuntimeError("未找到 PowerShell，无法完成更新")

    install_directory = Path(sys.executable).resolve().parent
    script_descriptor, script_name = tempfile.mkstemp(suffix=".ps1")
    os.close(script_descriptor)
    script_path = Path(script_name)
    try:
        script_path.write_text(_UPDATER_SCRIPT, encoding="utf-8")
        subprocess.Popen(
            [
                powershell,
                "-NoLogo",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                str(os.getpid()),
                str(install_directory),
                str(staged_directory),
                str(staging_root),
                Path(sys.executable).name,
            ],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            close_fds=True,
        )
    except Exception:
        script_path.unlink(missing_ok=True)
        raise


class UpdateCheckWorker(QThread):
    update_available = Signal(object)

    def run(self) -> None:
        try:
            update = get_update_info()
        except Exception:
            return
        if update is not None:
            self.update_available.emit(update)


class UpdateInstallWorker(QThread):
    ready = Signal(str, str)
    failed = Signal(str)

    def __init__(self, info: UpdateInfo, installation_directory: Path, parent=None):
        super().__init__(parent)
        self.info = info
        self.installation_directory = installation_directory

    def run(self) -> None:
        try:
            staged_directory, staging_root = stage_update(
                self.info,
                self.installation_directory,
                Path(sys.executable).name,
            )
        except Exception as error:
            self.failed.emit(str(error))
            return
        self.ready.emit(str(staged_directory), str(staging_root))
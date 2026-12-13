<#
.SYNOPSIS
    安装/卸载 git 钩子（pre-push 自动跑密钥自检）。

.DESCRIPTION
    把 scripts\pre-push 复制到 .git\hooks\pre-push。之后每次 git push 都会先跑
    scripts\check_before_push.ps1，发现问题就中断推送。
    临时跳过检查：git push --no-verify 或 SKIP_PUSH_CHECK=1 git push

.PARAMETER Uninstall
    删除已安装的钩子。

.PARAMETER RepoRoot
    仓库根目录，默认是本脚本的上一级（用于测试）。

.EXAMPLE
    git init -b main
    powershell -ExecutionPolicy Bypass -File scripts\install_hooks.ps1
#>
[CmdletBinding()]
param(
    [switch]$Uninstall,
    [string]$RepoRoot = ''
)

$ErrorActionPreference = 'Stop'

if (-not $RepoRoot) { $RepoRoot = Split-Path -Parent $PSScriptRoot }
$gitDir = Join-Path $RepoRoot '.git'
$hooksDir = Join-Path $gitDir 'hooks'
$hookTarget = Join-Path $hooksDir 'pre-push'
$hookSource = Join-Path $PSScriptRoot 'pre-push'

if (-not (Test-Path $gitDir)) {
    Write-Host '还没有 git 仓库：先执行 git init -b main，再运行本脚本。' -ForegroundColor Yellow
    exit 1
}

if ($Uninstall) {
    if (Test-Path $hookTarget) {
        Remove-Item $hookTarget -Force
        Write-Host "已移除钩子：$hookTarget" -ForegroundColor Green
    } else {
        Write-Host '钩子本来就没装。' -ForegroundColor Yellow
    }
    exit 0
}

if (-not (Test-Path $hookSource)) {
    Write-Host "找不到钩子源文件：$hookSource" -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path $hooksDir | Out-Null

# 用字节复制，保证 LF 换行（Git Bash 需要），不走 PowerShell 的文本转换
[System.IO.File]::Copy($hookSource, $hookTarget, $true)

Write-Host "已安装 pre-push 钩子：$hookTarget" -ForegroundColor Green
Write-Host '之后每次 git push 都会先检查密钥；临时跳过用 git push --no-verify'

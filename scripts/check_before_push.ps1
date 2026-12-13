<#
.SYNOPSIS
    推送前自检：确认不会把密钥、日志、打包产物提交到 GitHub。

.DESCRIPTION
    四种检查模式（按优先级自动选择）：
      -Range A..B   检查某个提交区间新增的内容（pre-push 钩子用这个）
      -All          检查 HEAD 的完整内容（首次推送、新分支用这个）
      （默认）       没有 git 仓库时按 .gitignore 估算工作区；有 git 时检查暂存区
      -Worktree     强制扫描工作区

    检查四类问题：
      1. 不该提交的文件：.env、会话/记忆/插件状态、日志、本地文档、打包产物、压缩包、exe
      2. 真实密钥值：从 .env 读出实际值逐字比对（比正则可靠）
      3. 常见密钥格式：sk-、tvly-、GitHub token、AWS Key、私钥头
      4. 大文件：默认超过 5 MB 提示

    退出码：0 = 通过；1 = 发现问题（pre-push 钩子会因此中断推送）。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1 -Worktree
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\check_before_push.ps1 -Range "origin/main..HEAD"
#>
[CmdletBinding()]
param(
    [switch]$Worktree,
    [switch]$All,
    [string]$Range = '',
    [double]$MaxFileMB = 5
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $repoRoot

$EMPTY_TREE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'

$issues = @()
$warnings = @()

$forbiddenPatterns = @(
    '^\.env$',
    '^\.env\.(?!example$)',
    '(^|/)conversations\.json$',
    '(^|/)memory\.json$',
    '(^|/)plugins\.json$',
    '(^|/)error\.log',
    '^build/(dist|release|build|work)/',
    '^local-docs/',
    '\.zip$',
    '\.exe$'
)

$secretPatterns = @(
    'sk-[A-Za-z0-9_-]{20,}',
    'tvly-[A-Za-z0-9_-]{20,}',
    'ghp_[A-Za-z0-9]{30,}',
    'AKIA[0-9A-Z]{16}',
    '-----BEGIN [A-Z ]*PRIVATE KEY-----',
    'DEEPSEEK_API_KEY\s*=\s*[^\s"''#]{16,}',
    'TAVILY_API_KEY\s*=\s*[^\s"''#]{16,}',
    'OPENAI_API_KEY\s*=\s*[^\s"''#]{16,}'
)

$textExtensions = @(
    '.py', '.md', '.json', '.txt', '.ps1', '.spec', '.example',
    '.csv', '.yml', '.yaml', '.gitignore', '.gitattributes'
)

# ---------- 真实密钥值（最可靠的一层） ----------
$secrets = @()
$envFile = Join-Path $repoRoot '.env'
if (Test-Path $envFile) {
    foreach ($line in Get-Content $envFile -Encoding utf8) {
        if ($line -match '^\s*[A-Z_]+\s*=\s*(.+)$') {
            $value = $Matches[1].Trim().Trim('"').Trim("'")
            if ($value.Length -ge 12) { $secrets += $value }
        }
    }
}

# ---------- 选择模式 ----------
$git = Get-Command git -ErrorAction SilentlyContinue
$hasRepo = Test-Path (Join-Path $repoRoot '.git')
$mode = ''
$diffText = ''
$files = @()

if ($git -and $hasRepo -and $All) {
    $mode = 'all'
    $Range = "$EMPTY_TREE..HEAD"
} elseif ($git -and $hasRepo -and $Range) {
    $mode = 'range'
} elseif (-not $Worktree -and $git -and $hasRepo) {
    $mode = 'staged'
} else {
    if ($All -or $Range) {
        $warnings += '没有可用的 git 仓库，-All / -Range 无法生效，已改为扫描工作区'
    }
    $mode = 'worktree'
}

switch ($mode) {
    'all' {
        Write-Host ('== 检查模式：HEAD 全量（{0}）' -f $Range) -ForegroundColor Cyan
        $files = @(git -C $repoRoot diff --name-only --diff-filter=ACMR $Range 2>$null) | Where-Object { $_ }
        $diffText = (git -C $repoRoot diff $Range -U0 2>$null) -join "`n"
    }
    'range' {
        Write-Host ('== 检查模式：提交区间 {0}' -f $Range) -ForegroundColor Cyan
        $files = @(git -C $repoRoot diff --name-only --diff-filter=ACMR $Range 2>$null) | Where-Object { $_ }
        $diffText = (git -C $repoRoot diff $Range -U0 2>$null) -join "`n"
    }
    'staged' {
        Write-Host '== 检查模式：暂存区（git diff --cached）' -ForegroundColor Cyan
        $files = @(git -C $repoRoot diff --cached --name-only --diff-filter=ACMR 2>$null) | Where-Object { $_ }
        $diffText = (git -C $repoRoot diff --cached -U0 2>$null) -join "`n"
    }
    default {
        Write-Host '== 检查模式：工作区（按 .gitignore 估算会提交哪些文件）' -ForegroundColor Cyan
        $skip = @(
            '.venv', 'build\dist', 'build\release', 'build\build', 'build\work',
            '__pycache__', 'local-docs', '.git', '.tmp-doc', '.tmp-ui-preview',
            'DeepSeekDesktopAssistant', 'DataScope'
        )
        $skipFiles = @('.env', 'conversations.json', 'memory.json', 'plugins.json', 'error.log', 'error.log.1')
        $selfRelative = 'scripts\check_before_push.ps1'
        $files = Get-ChildItem $repoRoot -Recurse -File -Force -ErrorAction SilentlyContinue |
            Where-Object {
                $relative = $_.FullName.Substring($repoRoot.Length + 1)
                foreach ($pattern in $skip) { if ($relative -like "$pattern*") { return $false } }
                if ($skipFiles -contains $_.Name) { return $false }
                if ($relative -eq $selfRelative) { return $false }
                if ($_.Name -match '\.pyc$') { return $false }
                return $true
            } |
            ForEach-Object { $_.FullName.Substring($repoRoot.Length + 1) }
    }
}

if ($mode -ne 'worktree' -and $files.Count -eq 0) {
    Write-Host '没有需要检查的改动。' -ForegroundColor Yellow
    exit 0
}
if ($files.Count -eq 0) {
    Write-Host '没有需要检查的文件。' -ForegroundColor Yellow
    exit 0
}
Write-Host ("共 {0} 个文件待检查" -f $files.Count)

# ---------- 1. 禁止提交的文件 ----------
foreach ($file in $files) {
    $normalized = $file -replace '\\', '/'
    if ($normalized -match '^\.env\.example$') { continue }
    foreach ($pattern in $forbiddenPatterns) {
        if ($normalized -match $pattern) {
            $issues += "不该提交的文件: $file"
            break
        }
    }
}

# ---------- 2. 真实密钥值 ----------
if ($secrets.Count -gt 0) {
    if ($mode -eq 'worktree') {
        foreach ($secret in $secrets) {
            $hits = $files | ForEach-Object { Join-Path $repoRoot $_ } |
                Select-String -SimpleMatch -Pattern $secret -ErrorAction SilentlyContinue
            foreach ($hit in $hits) {
                if ($hit.Path -notmatch '\\\.env$') {
                    $issues += "发现真实密钥：$($hit.Path.Replace($repoRoot + '\', '')):$($hit.LineNumber)"
                }
            }
        }
    } else {
        foreach ($secret in $secrets) {
            $hit = git -C $repoRoot grep --cached -n -F -e $secret 2>$null
            if ($mode -ne 'staged') {
                $hit = git -C $repoRoot grep -n -F -e $secret HEAD 2>$null
            }
            if ($hit) { $issues += "发现真实密钥：$($hit -join '; ')" }
        }
    }
} else {
    $warnings += '本地没有 .env（或没有可识别的 Key），跳过"真实密钥值"比对'
}

# ---------- 3. 常见密钥格式 ----------
if ($diffText) {
    foreach ($line in ($diffText -split "`n")) {
        if ($line -notmatch '^\+') { continue }
        foreach ($pattern in $secretPatterns) {
            if ($line -match $pattern) {
                $trimmed = $line.Trim()
                if ($trimmed.Length -gt 120) { $trimmed = $trimmed.Substring(0, 120) }
                $issues += "疑似密钥（$pattern）：$trimmed"
            }
        }
    }
} else {
    $textFiles = $files | Where-Object {
        $textExtensions -contains [IO.Path]::GetExtension($_) -or $_ -match '(^|\\)\.git(ignore|attributes)$'
    }
    foreach ($file in $textFiles) {
        $full = Join-Path $repoRoot $file
        if (-not (Test-Path $full)) { continue }
        $hits = Select-String -Path $full -Pattern $secretPatterns -ErrorAction SilentlyContinue
        foreach ($hit in $hits) {
            if ($hit.Path -match '\.env\.example$') { continue }
            $issues += "疑似密钥（$($hit.Pattern)）：$file`:$($hit.LineNumber)"
        }
    }
}

# ---------- 4. 大文件 ----------
foreach ($file in $files) {
    $full = Join-Path $repoRoot $file
    if (-not (Test-Path $full)) { continue }
    $sizeMB = (Get-Item $full).Length / 1MB
    if ($sizeMB -gt $MaxFileMB) {
        $warnings += ("大文件 {0:N1} MB：{1}" -f $sizeMB, $file)
    }
}

# ---------- 汇总 ----------
Write-Host ''
if ($warnings.Count -gt 0) {
    Write-Host '提示：' -ForegroundColor Yellow
    foreach ($warning in $warnings) { Write-Host "  - $warning" -ForegroundColor Yellow }
}

if ($issues.Count -gt 0) {
    Write-Host ''
    Write-Host ("发现 {0} 个问题，先处理再推送：" -f $issues.Count) -ForegroundColor Red
    foreach ($issue in $issues) { Write-Host "  ✗ $issue" -ForegroundColor Red }
    Write-Host ''
    Write-Host '参考：' -ForegroundColor Red
    Write-Host '  1. .env / 日志 / 会话文件请保持被 .gitignore 忽略，不要用 git add -f'
    Write-Host '  2. 已提交的密钥要立刻去平台吊销并更换，再清理 git 历史'
    exit 1
}

Write-Host ''
Write-Host '✓ 检查通过：没有发现密钥、敏感文件或超大文件。' -ForegroundColor Green
exit 0

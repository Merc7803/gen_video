$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Linter = Join-Path $ProjectRoot "scripts\lint.ps1"
$TempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("gen-video-lint-" + [guid]::NewGuid())
$Failures = 0
$UnicodeMarkdownFile = "ghi-ch" + [char]0x00FA + ".md"

function Assert-Equal {
    param(
        [string]$Name,
        [int]$Expected,
        [int]$Actual,
        [string[]]$Output
    )

    if ($Expected -eq $Actual) {
        Write-Host "[PASS] $Name" -ForegroundColor Green
        return
    }

    $script:Failures += 1
    Write-Host "[FAIL] $Name" -ForegroundColor Red
    Write-Host "  Expected exit code: $Expected"
    Write-Host "  Actual exit code:   $Actual"
    if ($Output) {
        Write-Host "  Output:"
        $Output | ForEach-Object { Write-Host "    $_" }
    }
}

function New-FixtureRepo {
    param([string]$Name)

    $Repo = Join-Path $TempRoot $Name
    New-Item -ItemType Directory -Path $Repo -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $Repo "node_modules\.bin") -Force | Out-Null
    & git -C $Repo init --quiet
    & git -C $Repo config user.email "test@example.com"
    & git -C $Repo config user.name "Lint Test"
    & git -C $Repo config core.quotepath true
    Set-Content -LiteralPath (Join-Path $Repo ".gitignore") -Value @("node_modules/", "ignored.md")
    Set-Content -LiteralPath (Join-Path $Repo "clean.md") -Value "# Clean"
    & git -C $Repo add .gitignore clean.md
    & git -C $Repo commit --quiet -m "fixture"

    foreach ($Tool in @("eslint", "prettier")) {
        Set-Content -LiteralPath (Join-Path $Repo "node_modules\.bin\$Tool.cmd") -Value "@exit /b 0"
    }
    Set-Content -LiteralPath (Join-Path $Repo "node_modules\.bin\markdownlint-cli2.cmd") -Value @"
@powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0markdownlint-cli2.ps1" %*
"@
    Set-Content -LiteralPath (Join-Path $Repo "node_modules\.bin\markdownlint-cli2.ps1") -Value @'
param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Files)

if ($Files.Count -gt 1) {
    exit 1
}
exit 0
'@

    return $Repo
}

function Invoke-Linter {
    param([string]$Repo)

    $PreviousErrorActionPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $Output = @(
            & powershell -NoProfile -ExecutionPolicy Bypass -File $Linter -ProjectRoot $Repo 2>&1 |
                ForEach-Object { "$_" }
        )
    } finally {
        $ErrorActionPreference = $PreviousErrorActionPreference
    }
    return @{
        ExitCode = $LASTEXITCODE
        Output = $Output
    }
}

try {
    New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null

    $Repo = New-FixtureRepo "unicode"
    Set-Content -LiteralPath (Join-Path $Repo $UnicodeMarkdownFile) -Value "# Unicode"
    & git -C $Repo add -- $UnicodeMarkdownFile
    & git -C $Repo commit --quiet -m "unicode file"
    $Result = Invoke-Linter $Repo
    Assert-Equal "tracked Unicode Markdown files are linted" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "untracked"
    Set-Content -LiteralPath (Join-Path $Repo "draft.md") -Value "# Draft"
    $Result = Invoke-Linter $Repo
    Assert-Equal "untracked non-ignored Markdown files are linted" 1 $Result.ExitCode $Result.Output

    $Repo = New-FixtureRepo "ignored"
    Set-Content -LiteralPath (Join-Path $Repo "ignored.md") -Value "# Ignored"
    $Result = Invoke-Linter $Repo
    Assert-Equal "ignored Markdown files do not affect lint" 0 $Result.ExitCode $Result.Output
} finally {
    if (Test-Path -LiteralPath $TempRoot) {
        $ResolvedTempRoot = (Resolve-Path -LiteralPath $TempRoot).Path
        $SystemTempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath())
        if (-not $ResolvedTempRoot.StartsWith($SystemTempRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove test fixture outside temp directory: $ResolvedTempRoot"
        }
        Remove-Item -LiteralPath $ResolvedTempRoot -Recurse -Force
    }
}

if ($Failures -gt 0) {
    Write-Host "$Failures test(s) failed." -ForegroundColor Red
    exit 1
}

Write-Host "All lint tests passed." -ForegroundColor Green

param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [ValidateSet("All", "Python", "TypeScript", "Json", "Markdown")]
    [string]$Group = "All"
)

$ErrorActionPreference = "Stop"
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $Utf8NoBom
$OutputEncoding = $Utf8NoBom

function Get-RepoFiles {
    param([string[]]$Extensions)

    $Files = @(& git -C $ProjectRoot -c core.quotepath=false ls-files)
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to list tracked files in $ProjectRoot"
    }
    $Files += @(& git -C $ProjectRoot -c core.quotepath=false ls-files --others --exclude-standard)
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to list untracked files in $ProjectRoot"
    }

    return @(
        $Files |
            Sort-Object -Unique |
            Where-Object {
                $Extension = [System.IO.Path]::GetExtension($_).ToLowerInvariant()
                $Extensions -contains $Extension
            }
    )
}

function Invoke-LintTool {
    param(
        [string]$Name,
        [string]$Command,
        [string[]]$Arguments
    )

    Write-Host "Running: $Name" -ForegroundColor Cyan
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Name failed with exit code $LASTEXITCODE"
    }
}

$NodeBin = Join-Path $ProjectRoot "node_modules\.bin"
$PythonFiles = @(Get-RepoFiles @(".py"))
$TypeScriptFiles = @(Get-RepoFiles @(".ts", ".tsx"))
$JsonFiles = @(Get-RepoFiles @(".json"))
$MarkdownFiles = @(Get-RepoFiles @(".md"))

Push-Location $ProjectRoot
try {
    if ($Group -in @("All", "Python") -and $PythonFiles.Count -gt 0) {
        $RuffCommand = (Get-Command "ruff" -ErrorAction SilentlyContinue).Source
        if (-not $RuffCommand) {
            $RuffCommand = Join-Path $ProjectRoot "venv\Scripts\ruff.exe"
        }
        if (-not (Test-Path -LiteralPath $RuffCommand -PathType Leaf)) {
            throw "ruff is not installed. Install Python development dependencies first."
        }
        Invoke-LintTool "ruff check" $RuffCommand (@("check") + $PythonFiles)
    }
    if ($Group -in @("All", "TypeScript") -and $TypeScriptFiles.Count -gt 0) {
        $EslintCommand = Join-Path $NodeBin "eslint.cmd"
        if (-not (Test-Path -LiteralPath $EslintCommand -PathType Leaf)) {
            throw "Node lint dependencies are missing. Run npm install first."
        }
        Invoke-LintTool "eslint" $EslintCommand $TypeScriptFiles
    } elseif ($Group -in @("All", "TypeScript")) {
        Write-Host "Skipping: eslint (no TypeScript files)" -ForegroundColor DarkGray
    }
    if ($Group -in @("All", "Json") -and $JsonFiles.Count -gt 0) {
        $PrettierCommand = Join-Path $NodeBin "prettier.cmd"
        if (-not (Test-Path -LiteralPath $PrettierCommand -PathType Leaf)) {
            throw "Node lint dependencies are missing. Run npm install first."
        }
        Invoke-LintTool "prettier --check JSON" $PrettierCommand (@("--check") + $JsonFiles)
    }
    if ($Group -in @("All", "Markdown") -and $MarkdownFiles.Count -gt 0) {
        $MarkdownlintCommand = Join-Path $NodeBin "markdownlint-cli2.cmd"
        if (-not (Test-Path -LiteralPath $MarkdownlintCommand -PathType Leaf)) {
            throw "Node lint dependencies are missing. Run npm install first."
        }
        Invoke-LintTool "markdownlint-cli2" $MarkdownlintCommand $MarkdownFiles
    }
} finally {
    Pop-Location
}

Write-Host "Lint checks passed." -ForegroundColor Green

param(
    [int]$Limit = 20
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python at $VenvPython. Run setup first."
}

Write-Host "[extract-articles] Extracting pending articles with limit=$Limit..." -ForegroundColor Cyan
Write-Host "[extract-articles] Python: $VenvPython" -ForegroundColor DarkCyan
& $VenvPython -m crawling_agent.extraction --limit $Limit

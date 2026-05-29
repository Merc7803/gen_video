param(
    [switch]$Once
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"
$ModeArgs = @()

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python at $VenvPython. Run setup first."
}

if ($Once) {
    $ModeArgs += "--once"
    Write-Host "[run-worker] Running one crawl cycle and exiting..." -ForegroundColor Cyan
} else {
    Write-Host "[run-worker] Running worker forever. Press Ctrl+C to stop." -ForegroundColor Cyan
}

Write-Host "[run-worker] Python: $VenvPython" -ForegroundColor DarkCyan
& $VenvPython -m crawling_agent.worker @ModeArgs

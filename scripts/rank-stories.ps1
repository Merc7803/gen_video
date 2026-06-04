param(
    [int]$Limit = 50,
    [int]$Top = 3,
    [string]$Output = "data/ranked-stories/latest.json"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python at $VenvPython. Run setup first."
}

Write-Host "[rank-stories] Ranking top $Top stories from $Limit articles..." -ForegroundColor Cyan
Write-Host "[rank-stories] Python: $VenvPython" -ForegroundColor DarkCyan
& $VenvPython -m crawling_agent.ranking --limit $Limit --top $Top --output $Output

param(
    [string]$Sources = "config\sources.yaml",
    [string]$Output = "data\discovery-reports\latest.json"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python at $VenvPython. Run setup first."
}

Write-Host "[run-discovery] Sources: $Sources" -ForegroundColor Cyan
Write-Host "[run-discovery] Output: $Output" -ForegroundColor Cyan
Write-Host "[run-discovery] Python: $VenvPython" -ForegroundColor DarkCyan

& $VenvPython -m crawling_agent.ingestion.discovery_cli --sources $Sources --output $Output

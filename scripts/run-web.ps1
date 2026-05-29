param(
    [int]$Port = 8000,
    [string]$HostAddress = "127.0.0.1"
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    throw "Missing venv Python at $VenvPython. Run setup first."
}

function Test-PortInUse {
    param([int]$CandidatePort)
    $matches = netstat -ano | Select-String ":$CandidatePort\s+.*LISTENING"
    return $null -ne $matches
}

$SelectedPort = $Port
while (Test-PortInUse -CandidatePort $SelectedPort) {
    Write-Host "[run-web] Port $SelectedPort is already in use. Trying $($SelectedPort + 1)..." -ForegroundColor Yellow
    $SelectedPort += 1
}

Write-Host "[run-web] Python: $VenvPython" -ForegroundColor DarkCyan
Write-Host "[run-web] Starting web UI at http://$HostAddress`:$SelectedPort" -ForegroundColor Cyan

& $VenvPython -m uvicorn crawling_agent.api.app:create_app --factory --reload --host $HostAddress --port $SelectedPort

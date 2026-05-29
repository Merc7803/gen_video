$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $ProjectRoot "venv\Scripts\python.exe"

Write-Host "Project root: $ProjectRoot"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Missing venv Python: $VenvPython" -ForegroundColor Red
    Write-Host "Create the environment with a full Python path, for example:"
    Write-Host '  & "C:\Path\To\python.exe" -m venv venv'
    exit 1
}

try {
    $Version = & $VenvPython --version 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw $Version
    }
    Write-Host "Venv Python: $Version" -ForegroundColor Green
} catch {
    Write-Host "The venv exists, but its Python executable cannot run." -ForegroundColor Red
    Write-Host "This usually means the venv points to a Python install that moved, was removed, or is blocked."
    Write-Host "Current venv config:"
    Get-Content (Join-Path $ProjectRoot "venv\pyvenv.cfg") -ErrorAction SilentlyContinue
    Write-Host ""
    Write-Host "Fix by recreating the venv with an accessible Python executable:"
    Write-Host "  Rename-Item venv venv.broken"
    Write-Host '  & "C:\Path\To\python.exe" -m venv venv'
    Write-Host "  .\venv\Scripts\python.exe -m pip install -r requirements.txt"
    Write-Host "  .\venv\Scripts\python.exe -m pip install -e ."
    exit 1
}

& $VenvPython -c "import sys; print('Executable:', sys.executable); print('Version:', sys.version)"
& $VenvPython -c "import crawling_agent; print('Package:', crawling_agent.__version__)"

Write-Host "Python environment is ready." -ForegroundColor Green

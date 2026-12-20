$ErrorActionPreference = "Stop"

$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$BackendPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $BackendPython)) {
    Write-Error "Backend virtual environment not found at $BackendPython. Create backend\.venv and install backend\requirements.txt first."
    exit 1
}

# Stop any stale listeners on ports 8000 (FastAPI) or 3000 (Next.js)
$stalePids = Get-NetTCPConnection -LocalPort 8000,3000 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty OwningProcess -Unique |
    Where-Object { $_ -and $_ -ne 0 }

foreach ($procId in $stalePids) {
    Write-Host "Stopping stale process on port 8000/3000 (PID $procId)..." -ForegroundColor Yellow
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
}
if ($stalePids) {
    Start-Sleep -Milliseconds 600
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "Installing frontend dependencies (frontend/node_modules missing)..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    try {
        npm install
        if ($LASTEXITCODE -ne 0) {
            exit $LASTEXITCODE
        }
    }
    finally {
        Pop-Location
    }
}

Write-Host "Starting FastAPI backend on http://localhost:8000 in a new window..." -ForegroundColor Cyan
Start-Process -FilePath $BackendPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000" `
    -WorkingDirectory $BackendDir

Write-Host "Open http://localhost:3000" -ForegroundColor Green
Push-Location $FrontendDir
try {
    npm run dev
}
finally {
    Pop-Location
}

[CmdletBinding()]
param(
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$NoBrowser,
    # Example: redis://127.0.0.1:6379/0. When set, jobs run in a separate Celery worker window
    # instead of inside the API process. Leave it empty for the zero-setup default.
    [string]$BrokerUrl = '',
    # Use another port when 8000 is taken by a different program.
    [int]$BackendPort = 8000
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$backendPath = Join-Path $root 'backend'
$frontendPath = Join-Path $root 'frontend'

if (-not (Test-Path $backendPath)) {
    throw "Backend directory not found: $backendPath"
}

if (-not (Test-Path $frontendPath)) {
    throw "Frontend directory not found: $frontendPath"
}

function Get-PythonExe {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return 'py'
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return 'python'
    }
    throw 'Python launcher not found. Install Python or ensure py/python is on PATH.'
}

$pyExe = Get-PythonExe

# Stop early, with a clear message, when a port we need is already in use by something else.
function Assert-PortFree([int]$Port, [string]$What) {
    # Try to open the port. This works without admin rights and without reading the system socket table.
    $probe = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
    try {
        $probe.Start()
    } catch {
        throw "Port $Port ($What) is already in use by another program. Stop it, or choose another backend port with -BackendPort."
    } finally {
        try { $probe.Stop() } catch { }
    }
}
if (-not $FrontendOnly) { Assert-PortFree $BackendPort 'backend' }
if (-not $BackendOnly) { Assert-PortFree 3000 'frontend' }
$apiUrl = "http://127.0.0.1:$BackendPort"

# Check backend packages (migrations, workers and C2PA need them). Install them when something is missing.
if (-not $FrontendOnly) {
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'   # a failed import writes to stderr; do not stop on that
    & $pyExe -c 'import fastapi, alembic, celery, c2pa, PIL, cv2' *> $null
    $depsOk = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $previousPreference
    if (-not $depsOk) {
        Write-Host 'Backend packages missing. Installing requirements-dev.txt ...' -ForegroundColor Yellow
        Push-Location $backendPath
        try {
            & $pyExe -m pip install -r requirements-dev.txt
            if ($LASTEXITCODE -ne 0) { throw 'pip install failed. See the output above.' }
        } finally {
            Pop-Location
        }
    }
}

# Check frontend node_modules
if (-not $BackendOnly -and -not (Test-Path (Join-Path $frontendPath 'node_modules'))) {
    Write-Host 'Frontend node_modules not detected. Installing dependencies...' -ForegroundColor Yellow
    Push-Location $frontendPath
    try {
        npm install
    } finally {
        Pop-Location
    }
}

# Environment for the backend and worker windows. Only set when asked, so your own settings stay in charge.
$brokerEnv = ''
if ($BrokerUrl) {
    $brokerEnv = "`$env:CELERY_BROKER_URL = '$BrokerUrl'; "
}

# Launch Backend (the API applies database migrations at startup)
if (-not $FrontendOnly) {
    Write-Host "Starting AuthentiTrace Backend on $apiUrl ..." -ForegroundColor Cyan
    $backendStartup = "`$host.UI.RawUI.WindowTitle = 'AuthentiTrace Backend (Port $BackendPort)'; `$env:PYTHONPATH = '$backendPath'; ${brokerEnv}Set-Location '$backendPath'; $pyExe -m uvicorn app.main:app --host 127.0.0.1 --port $BackendPort --reload"
    Start-Process powershell -ArgumentList @('-NoExit', '-Command', $backendStartup)

    if ($BrokerUrl) {
        # -P solo: Celery's default pool does not work on Windows
        Write-Host "Starting Celery worker (broker $BrokerUrl) ..." -ForegroundColor Cyan
        $workerStartup = "`$host.UI.RawUI.WindowTitle = 'AuthentiTrace Worker'; `$env:PYTHONPATH = '$backendPath'; ${brokerEnv}Set-Location '$backendPath'; $pyExe -m celery -A app.celery_app worker -l info -P solo"
        Start-Process powershell -ArgumentList @('-NoExit', '-Command', $workerStartup)
    }

    # Wait until the API answers its public health check (up to 40 seconds)
    $healthy = $false
    for ($i = 0; $i -lt 20 -and -not $healthy; $i++) {
        Start-Sleep -Seconds 2
        try {
            $healthy = (Invoke-WebRequest -Uri "$apiUrl/api/v1/health" -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200
        } catch {
            $healthy = $false
        }
    }
    if ($healthy) {
        Write-Host 'Backend is healthy.' -ForegroundColor Green
    } else {
        Write-Warning "Backend did not answer $apiUrl/api/v1/health within 40 seconds. Check the backend window for errors."
    }
}

# Launch Frontend
if (-not $BackendOnly) {
    Write-Host 'Starting AuthentiTrace Frontend on http://localhost:3000 ...' -ForegroundColor Green
    $frontendStartup = "`$host.UI.RawUI.WindowTitle = 'AuthentiTrace Frontend (Port 3000)'; `$env:NEXT_PUBLIC_API_URL = '$apiUrl'; Set-Location '$frontendPath'; npm run dev"
    Start-Process powershell -ArgumentList @('-NoExit', '-Command', $frontendStartup)
    Start-Sleep -Seconds 4
}

# Open Browser
if (-not $NoBrowser -and -not $BackendOnly) {
    Write-Host 'Opening AuthentiTrace in browser at http://localhost:3000 ...' -ForegroundColor Magenta
    Start-Process 'http://localhost:3000'
}

Write-Host 'AuthentiTrace startup complete.' -ForegroundColor Green

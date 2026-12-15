param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000,
    [ValidateRange(1024, 65535)]
    [int]$ApiPort = 8001,
    [switch]$DatabaseReady,
    [ValidateRange(15, 180)]
    [int]$HealthTimeoutSeconds = 90
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot

# Load operator integrations (SMTP/Paystack/USSD/EVM) from .env when present
# so the native path honours the same configuration as Timescale/Compose.
if (Test-Path -LiteralPath '.env') {
    foreach ($line in Get-Content -LiteralPath '.env' -Encoding utf8) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith('#') -or -not $trimmed.Contains('=')) { continue }
        $parts = $trimmed.Split('=', 2)
        $key = $parts[0].Trim()
        $value = $parts[1].Trim().Trim('"').Trim("'")
        if ($key -and -not (Test-Path -Path ("Env:\" + $key))) {
            Set-Item -Path ("Env:\" + $key) -Value $value
        }
    }
}

if ($Port -eq $ApiPort) { throw 'The Go gateway and FastAPI service must use different ports.' }

$timescaleData = Join-Path $projectRoot 'data\timescale\pgdata\PG_VERSION'
$hasTimescale = (Test-Path -LiteralPath $timescaleData) -and (Test-Path -LiteralPath '.env')
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    Write-Host 'Creating the local Python environment…' -ForegroundColor Cyan
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the local Python environment.' }
}

if ($hasTimescale -and -not $DatabaseReady) {
    Write-Host 'Preparing the loopback-only TimescaleDB server independently of the API.' -ForegroundColor Cyan
    & (Join-Path $projectRoot 'start-timescale.ps1') -DatabaseOnly
    if ($LASTEXITCODE -ne 0) { throw 'TimescaleDB was not ready; the app services were not started.' }
}

if (-not $hasTimescale) {
    & (Join-Path $projectRoot 'scripts\secure_local_data.ps1') -DataDirectory (Join-Path $projectRoot 'data')
    if ($LASTEXITCODE -ne 0) { throw 'Could not secure the local Witness World data directory.' }
}

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$hasFastApi = & $python -c "import fastapi, uvicorn, sqlalchemy, psycopg" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Installing the API dependencies…' -ForegroundColor Cyan
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the Python dependencies.' }
}

if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
    throw 'The React build is missing. Run .\build.ps1 first.'
}
if (-not (Test-Path -LiteralPath 'frontend\dist\assets\trion_core.wasm')) {
    throw 'The Rust integrity module is missing. Run .\build.ps1 first.'
}
if (-not (Test-Path -LiteralPath 'runtime\trion_core.dll')) {
    throw 'The native Rust integrity core is missing. Run .\build.ps1 first.'
}
if (-not (Test-Path -LiteralPath 'runtime\trion_signal_processing.dll')) {
    throw 'The native C++ signal-processing library is missing. Run .\build.ps1 first.'
}

$gatewayExecutable = Join-Path $projectRoot 'gateway\bin\witness-world-gateway.exe'
if (-not (Test-Path -LiteralPath $gatewayExecutable)) {
    $go = Get-Command go.exe -ErrorAction SilentlyContinue
    if (-not $go) { throw 'The Go gateway build is missing and Go is not installed. Install Go and run .\build.ps1.' }
    Write-Host 'Building the Go API gateway…' -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $gatewayExecutable) | Out-Null
    Push-Location -LiteralPath (Join-Path $projectRoot 'gateway')
    try {
        & $go.Source build -trimpath -ldflags '-s -w' -o $gatewayExecutable .
        if ($LASTEXITCODE -ne 0) { throw 'The Go API gateway build failed.' }
    } finally { Pop-Location }
}

$dataDirectory = Join-Path $projectRoot 'data'
$logDirectory = Join-Path $dataDirectory 'logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $logDirectory /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $currentSid) | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict access to the Witness World server logs.' }

function Assert-PortAvailable([int]$CandidatePort) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $CandidatePort)
    try { $listener.Start() }
    catch { throw "Port $CandidatePort is already in use. No app service was started." }
    finally { $listener.Stop() }
}

Assert-PortAvailable $Port
Assert-PortAvailable $ApiPort

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$apiStdout = Join-Path $logDirectory "api-$stamp.stdout.log"
$apiStderr = Join-Path $logDirectory "api-$stamp.stderr.log"
$gatewayStdout = Join-Path $logDirectory "gateway-$stamp.stdout.log"
$gatewayStderr = Join-Path $logDirectory "gateway-$stamp.stderr.log"
$healthTimeout = [TimeSpan]::FromSeconds($HealthTimeoutSeconds)
$apiProcess = $null
$gatewayProcess = $null

try {
    $apiArguments = @(
        '-m', 'uvicorn', 'backend.main:app',
        '--host', '127.0.0.1',
        '--port', $ApiPort.ToString(),
        '--proxy-headers',
        '--forwarded-allow-ips=127.0.0.1'
    )
    $apiProcess = Start-Process `
        -FilePath $python `
        -ArgumentList $apiArguments `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $apiStdout `
        -RedirectStandardError $apiStderr `
        -PassThru

    $apiHealthy = $false
    $deadline = (Get-Date).Add($healthTimeout)
    while ((Get-Date) -lt $deadline) {
        $apiProcess.Refresh()
        if ($apiProcess.HasExited) { break }
        try {
            $apiHealth = Invoke-RestMethod -Uri "http://127.0.0.1:$ApiPort/api/health" -TimeoutSec 3
            if ($apiHealth.status -eq 'ok' -and $apiHealth.app -eq 'witness-world') {
                $apiHealthy = $true
                break
            }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $apiHealthy) {
        $diagnostic = if (Test-Path -LiteralPath $apiStderr) { (Get-Content -LiteralPath $apiStderr -Tail 30) -join "`n" } else { 'No API diagnostic output was produced.' }
        throw "FastAPI did not become healthy. $diagnostic"
    }

    $gatewayArguments = @(
        '-listen', "127.0.0.1:$Port",
        '-upstream', "http://127.0.0.1:$ApiPort"
    )
    $gatewayProcess = Start-Process `
        -FilePath $gatewayExecutable `
        -ArgumentList $gatewayArguments `
        -WorkingDirectory $projectRoot `
        -WindowStyle Hidden `
        -RedirectStandardOutput $gatewayStdout `
        -RedirectStandardError $gatewayStderr `
        -PassThru

    $appHealthy = $false
    $deadline = (Get-Date).Add($healthTimeout)
    while ((Get-Date) -lt $deadline) {
        $apiProcess.Refresh()
        $gatewayProcess.Refresh()
        if ($apiProcess.HasExited -or $gatewayProcess.HasExited) { break }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 3
            $page = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$Port/" -TimeoutSec 3
            if ($health.status -eq 'ok' -and $health.app -eq 'witness-world' -and $page.StatusCode -eq 200) {
                $appHealthy = $true
                break
            }
        } catch { Start-Sleep -Milliseconds 500 }
    }
    if (-not $appHealthy) {
        $diagnostic = if (Test-Path -LiteralPath $gatewayStderr) { (Get-Content -LiteralPath $gatewayStderr -Tail 30) -join "`n" } else { 'No gateway diagnostic output was produced.' }
        throw "The Go gateway did not serve the healthy app. $diagnostic"
    }

    Write-Host "Witness World is ready at http://127.0.0.1:$Port" -ForegroundColor Green
    Write-Host "Go gateway: 127.0.0.1:$Port → FastAPI: 127.0.0.1:$ApiPort" -ForegroundColor DarkGray
    Write-Host 'Both app services and TimescaleDB remain bound to loopback.' -ForegroundColor DarkGray
    Write-Host "Restricted server logs: $logDirectory" -ForegroundColor DarkGray
    Write-Host 'Press Ctrl+C here to stop the app services. Stop TimescaleDB separately with .\stop-timescale.ps1.' -ForegroundColor DarkGray

    while ($true) {
        $apiProcess.Refresh()
        $gatewayProcess.Refresh()
        if ($apiProcess.HasExited) { throw "FastAPI exited with code $($apiProcess.ExitCode)." }
        if ($gatewayProcess.HasExited) { throw "The Go gateway exited with code $($gatewayProcess.ExitCode)." }
        Start-Sleep -Seconds 1
    }
}
finally {
    foreach ($process in @($gatewayProcess, $apiProcess)) {
        if ($null -ne $process) {
            $process.Refresh()
            if (-not $process.HasExited) { Stop-Process -Id $process.Id -Force -ErrorAction SilentlyContinue }
        }
    }
}

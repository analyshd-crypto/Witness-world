param(
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000,
    [ValidateRange(1024, 65535)]
    [int]$ApiPort = 8001,
    [ValidateRange(15, 180)]
    [int]$HealthTimeoutSeconds = 90
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$entryScript = Join-Path $projectRoot 'start.ps1'
$dataDir = Join-Path $projectRoot 'data'
$logDir = Join-Path $dataDir 'logs'
$pidFile = Join-Path $dataDir 'witness-world-api.pid.json'
$healthUrl = "http://127.0.0.1:$Port/api/health"

if (-not (Test-Path -LiteralPath $entryScript)) {
    throw 'The Witness World startup script is missing.'
}

try {
    $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
    if ($health.status -eq 'ok' -and $health.app -eq 'witness-world') {
        Write-Host "Witness World is already running at http://127.0.0.1:$Port" -ForegroundColor Green
        exit 0
    }
} catch {
    # An unavailable health route means the app is not ready yet.
}

$timescaleData = Join-Path $projectRoot 'data\timescale\pgdata\PG_VERSION'
$timescaleScript = Join-Path $projectRoot 'start-timescale.ps1'
if ((Test-Path -LiteralPath $timescaleData) -and (Test-Path -LiteralPath (Join-Path $projectRoot '.env'))) {
    # Detach PostgreSQL startup from the API process tree so stopping/restarting
    # the API cannot terminate the database's Windows child processes.
    & $timescaleScript -DatabaseOnly
}

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
try {
    $listener.Start()
} catch {
    throw "Port $Port is already in use by another process. No server was started."
} finally {
    $listener.Stop()
}

New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $logDir /inheritance:r /grant:r ("*{0}:(OI)(CI)F" -f $currentSid) | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Could not restrict access to the Witness World server logs.'
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stdoutPath = Join-Path $logDir "api-$stamp.stdout.log"
$stderrPath = Join-Path $logDir "api-$stamp.stderr.log"
$powershellPath = (Get-Process -Id $PID).Path
$quotedScript = '"' + $entryScript + '"'
$arguments = "-NoLogo -NoProfile -ExecutionPolicy Bypass -File $quotedScript -Port $Port -ApiPort $ApiPort -DatabaseReady"
$child = Start-Process `
    -FilePath $powershellPath `
    -ArgumentList $arguments `
    -WorkingDirectory $projectRoot `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutPath `
    -RedirectStandardError $stderrPath `
    -PassThru

$pidRecord = [ordered]@{
    process_id = $child.Id
    port = $Port
    api_port = $ApiPort
    started_at = (Get-Date).ToUniversalTime().ToString('o')
    entry_script = $entryScript
}
$pidRecord | ConvertTo-Json | Set-Content -LiteralPath $pidFile -Encoding utf8

$ready = $false
$deadline = (Get-Date).AddSeconds($HealthTimeoutSeconds)
while ((Get-Date) -lt $deadline) {
    $child.Refresh()
    if ($child.HasExited) { break }
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
        if ($health.status -eq 'ok' -and $health.app -eq 'witness-world') {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 500
    }
}

if (-not $ready) {
    if (-not $child.HasExited) {
        & taskkill.exe /PID $child.Id /T /F *> $null
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    throw "Witness World did not become healthy. Review the private logs in $logDir."
}

Write-Host "Witness World is ready at http://127.0.0.1:$Port" -ForegroundColor Green
Write-Host 'The API and database remain bound to loopback.' -ForegroundColor DarkGray
Write-Host "Server logs: $logDir" -ForegroundColor DarkGray
Write-Host 'Stop the API with .\stop-background.ps1; stop TimescaleDB separately with .\stop-timescale.ps1.' -ForegroundColor DarkGray

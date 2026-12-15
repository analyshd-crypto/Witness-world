param(
    [int]$Port = 8000,
    [int]$ApiPort = 8001,
    [switch]$DatabaseOnly
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$secureDataScript = Join-Path $projectRoot 'scripts\secure_local_data.ps1'
& $secureDataScript -DataDirectory (Join-Path $projectRoot 'data')
if ($LASTEXITCODE -ne 0) { throw 'Could not secure the local Witness World data directory.' }

$runtimeRoot = Join-Path $projectRoot 'runtime\postgresql-17.12\pgsql'
$pgData = Join-Path $projectRoot 'data\timescale\pgdata'
$pgCtl = Join-Path $runtimeRoot 'bin\pg_ctl.exe'
$logPath = Join-Path $projectRoot 'data\timescale\postgres.log'
$envPath = Join-Path $projectRoot '.env'

if (-not (Test-Path -LiteralPath $envPath)) {
    throw 'TimescaleDB has not been initialized. Run .\setup-timescale.ps1 first.'
}
if (-not (Test-Path -LiteralPath $pgCtl)) {
    throw 'The local PostgreSQL 17.12 runtime is missing. Run .\setup-timescale.ps1.'
}
if (-not (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    throw 'The TimescaleDB data directory is missing. Run .\setup-timescale.ps1.'
}

foreach ($line in Get-Content -LiteralPath $envPath -Encoding utf8) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
    if ($matches[1] -eq 'TRION_DATABASE_URL') {
        $env:TRION_DATABASE_URL = $matches[2]
    }
    if ($matches[1] -eq 'TRION_SEED_DEMO_DATA') {
        $env:TRION_SEED_DEMO_DATA = $matches[2]
    }
    if ($matches[1] -eq 'TRION_MEDIA_DIR') {
        $env:TRION_MEDIA_DIR = $matches[2]
    }
    if ($matches[1] -in @(
        'TRION_EVM_RPC_URL',
        'TRION_EVM_CHAIN_ID',
        'TRION_EVM_ADDRESSES',
        'TRION_EVM_START_BLOCK',
        'TRION_EVM_FINALITY_TAG',
        'TRION_EVM_POLL_SECONDS',
        'TRION_EVM_BLOCK_RANGE',
        'TRION_EVM_MAX_REORG_DEPTH',
        'TRION_EVM_RPC_TIMEOUT_SECONDS',
        'TRION_SMTP_HOST',
        'TRION_SMTP_PORT',
        'TRION_SMTP_FROM',
        'TRION_SMTP_USERNAME',
        'TRION_SMTP_PASSWORD',
        'TRION_SMTP_USE_SSL',
        'TRION_SMTP_TIMEOUT_SECONDS',
        'TRION_PUBLIC_BASE_URL',
        'TRION_GATEWAY_ALLOWED_HOSTS',
        'TRION_PAYSTACK_SECRET_KEY',
        'TRION_PAYSTACK_WEBHOOK_SECRET',
        'TRION_PAYSTACK_CURRENCY',
        'TRION_USSD_SIMULATOR_ENABLED',
        'TRION_USSD_CALLBACK_SECRET',
        'TRION_DATA_DIR'
    )) {
        Set-Item -Path ("Env:\" + $matches[1]) -Value $matches[2]
    }
}
if (-not $env:TRION_DATABASE_URL) {
    throw '.env does not contain TRION_DATABASE_URL.'
}

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'The Python environment is missing. Run .\start.ps1 once or create .venv and install requirements.txt.'
}
if (-not (Test-Path -LiteralPath 'frontend\dist\index.html')) {
    throw 'The React build is missing. Run .\build.ps1 first.'
}
if (-not (Test-Path -LiteralPath 'frontend\dist\assets\trion_core.wasm')) {
    throw 'The Rust integrity module is missing. Run .\build.ps1 first.'
}

& $pgCtl status -D $pgData *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Starting the loopback-only TimescaleDB instance…' -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $logPath) | Out-Null
    & $pgCtl start -D $pgData -l $logPath -w -t 60
    if ($LASTEXITCODE -ne 0) { throw "TimescaleDB did not start. Inspect $logPath." }
}

& $python (Join-Path $projectRoot 'scripts\migrate_timescale_schema.py')
if ($LASTEXITCODE -ne 0) { throw 'The restricted Timescale schema migration failed; the API was not started.' }

if ($DatabaseOnly) {
    Write-Host 'TimescaleDB is ready independently of the API process.' -ForegroundColor Green
    return
}

Write-Host "TimescaleDB is listening on 127.0.0.1:55432." -ForegroundColor Green
& (Join-Path $projectRoot 'start.ps1') -Port $Port -ApiPort $ApiPort -DatabaseReady
exit $LASTEXITCODE

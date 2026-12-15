$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidFile = Join-Path $projectRoot 'data\witness-world-api.pid.json'

if (-not (Test-Path -LiteralPath $pidFile)) {
    Write-Host 'No Witness World background API process is registered.'
    exit 0
}

$record = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
$processId = [int]$record.process_id
$expectedScript = [System.IO.Path]::GetFullPath((Join-Path $projectRoot 'start.ps1'))
$process = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue

if ($null -eq $process) {
    Remove-Item -LiteralPath $pidFile -Force
    Write-Host 'The registered API process has already stopped.'
    exit 0
}

$commandLine = [string]$process.CommandLine
if ($commandLine.IndexOf($expectedScript, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
    throw 'The saved process ID no longer belongs to the Witness World startup script. No process was stopped.'
}

& taskkill.exe /PID $processId /T /F
if ($LASTEXITCODE -ne 0) {
    throw 'Could not stop the registered Witness World process tree.'
}

$deadline = (Get-Date).AddSeconds(10)
while ((Get-Date) -lt $deadline) {
    $stillRunning = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
    if ($null -eq $stillRunning) { break }
    Start-Sleep -Milliseconds 250
}
if ($null -ne $stillRunning) {
    throw 'The Witness World startup process is still running.'
}

Remove-Item -LiteralPath $pidFile -Force
Write-Host 'Witness World app services stopped. TimescaleDB remains available.' -ForegroundColor Green

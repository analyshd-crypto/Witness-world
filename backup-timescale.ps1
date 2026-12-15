param(
    [int]$KeepDays = 14
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $projectRoot 'scripts\secure_local_data.ps1') -DataDirectory (Join-Path $projectRoot 'data')
if ($LASTEXITCODE -ne 0) { throw 'Could not secure the local Witness World data directory.' }
$envPath = Join-Path $projectRoot '.env'
$runtimeRoot = Join-Path $projectRoot 'runtime\postgresql-17.12\pgsql'
$backupRoot = Join-Path $projectRoot 'data\timescale\backups'
if ($KeepDays -lt 1) { throw 'KeepDays must be at least one.' }
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Database credentials are missing. Run .\setup-timescale.ps1.' }

$environment = @{}
foreach ($line in Get-Content -LiteralPath $envPath -Encoding utf8) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
    $environment[$matches[1]] = $matches[2]
}
if (-not $environment['TRION_DB_ADMIN_PASSWORD']) { throw 'PostgreSQL admin credential is missing.' }

$pgCtl = Join-Path $runtimeRoot 'bin\pg_ctl.exe'
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$pgData = Join-Path $projectRoot 'data\timescale\pgdata'
& $pgCtl status -D $pgData *> $null
if ($LASTEXITCODE -ne 0) {
    throw 'TimescaleDB is stopped. Run .\start-timescale.ps1 before creating a backup.'
}
if (-not (Test-Path -LiteralPath $python)) { throw 'The Python environment is missing.' }

New-Item -ItemType Directory -Force -Path $backupRoot | Out-Null
$currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $backupRoot /inheritance:r /grant:r ("*{0}:(OI)(CI)(F)" -f $currentSid) | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict access to database backups.' }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$backupFile = Join-Path $backupRoot "witness-world-$stamp.dump"
$mediaBackup = Join-Path $backupRoot "witness-world-media-$stamp.tar.gz"
& $python (Join-Path $projectRoot 'scripts\create_timescale_backup.py') --database-output $backupFile --media-output $mediaBackup
if ($LASTEXITCODE -ne 0) { throw 'The consistent Timescale database and media backup failed.' }

Get-ChildItem -LiteralPath $backupRoot -Filter 'witness-world-*.dump' -File |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) |
    Remove-Item -Force
Get-ChildItem -LiteralPath $backupRoot -Filter 'witness-world-media-*.tar.gz' -File |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) |
    Remove-Item -Force
Write-Host "Verified database and media backup set created: $backupFile and $mediaBackup" -ForegroundColor Green

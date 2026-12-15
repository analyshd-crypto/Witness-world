$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pgCtl = Join-Path $projectRoot 'runtime\postgresql-17.12\pgsql\bin\pg_ctl.exe'
$pgData = Join-Path $projectRoot 'data\timescale\pgdata'
if (-not (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
    Write-Host 'TimescaleDB is not initialized.'
    exit 0
}
& $pgCtl status -D $pgData *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'TimescaleDB is already stopped.'
    exit 0
}
& $pgCtl stop -D $pgData -m fast -w -t 60
if ($LASTEXITCODE -ne 0) { throw 'TimescaleDB did not stop cleanly.' }
Write-Host 'TimescaleDB stopped cleanly.'

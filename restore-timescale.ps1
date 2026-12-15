param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,
    [string]$MediaBackupFile = '',
    [string]$TargetDatabase = '',
    [switch]$MakeActive,
    [switch]$DiscardAfterValidation
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $projectRoot 'scripts\secure_local_data.ps1') -DataDirectory (Join-Path $projectRoot 'data')
if ($LASTEXITCODE -ne 0) { throw 'Could not secure the local Witness World data directory.' }
$envPath = Join-Path $projectRoot '.env'
$runtimeRoot = Join-Path $projectRoot 'runtime\postgresql-17.12\pgsql'
$pgData = Join-Path $projectRoot 'data\timescale\pgdata'
$previousDatabaseUrl = $env:TRION_DATABASE_URL
$previousMediaDirectory = $env:TRION_MEDIA_DIR
if (-not (Test-Path -LiteralPath $envPath)) { throw 'Database credentials are missing. Run .\setup-timescale.ps1.' }
if (-not (Test-Path -LiteralPath $BackupFile -PathType Leaf)) { throw 'Backup archive does not exist.' }

$backup = (Resolve-Path -LiteralPath $BackupFile).Path
$backupName = Split-Path -Leaf $backup
if (-not $MediaBackupFile) {
    if ($backupName -notmatch '^witness-world-(\d{8}-\d{6})\.dump$') {
        throw 'Provide -MediaBackupFile when the database archive does not use the standard paired name.'
    }
    $MediaBackupFile = Join-Path (Split-Path -Parent $backup) "witness-world-media-$($Matches[1]).tar.gz"
}
if (-not (Test-Path -LiteralPath $MediaBackupFile -PathType Leaf)) {
    throw 'The matching media backup archive is missing; the database and media must be restored together.'
}
$mediaBackup = (Resolve-Path -LiteralPath $MediaBackupFile).Path
$environment = @{}
foreach ($line in Get-Content -LiteralPath $envPath -Encoding utf8) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
    $environment[$matches[1]] = $matches[2]
}
if (-not $environment['TRION_DB_ADMIN_PASSWORD'] -or -not $environment['TRION_DB_PASSWORD']) {
    throw 'PostgreSQL credentials are incomplete.'
}

if (-not $TargetDatabase) {
    $TargetDatabase = 'witness_world_restore_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
}
if ($TargetDatabase -notmatch '^witness_world_restore_[a-zA-Z0-9_]{1,40}$') {
    throw 'TargetDatabase must use the safe witness_world_restore_ prefix.'
}
if ($MakeActive -and $DiscardAfterValidation) {
    throw 'MakeActive and DiscardAfterValidation cannot be used together.'
}

$pgCtl = Join-Path $runtimeRoot 'bin\pg_ctl.exe'
$psql = Join-Path $runtimeRoot 'bin\psql.exe'
$pgRestore = Join-Path $runtimeRoot 'bin\pg_restore.exe'
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$mediaRestoreScript = Join-Path $projectRoot 'scripts\restore_media_archive.py'
$restoreVerifier = Join-Path $projectRoot 'scripts\verify_timescale_restore.py'
$mediaRestoreDirectory = Join-Path $projectRoot ("data\timescale\restored-media\$TargetDatabase")
& $pgCtl status -D $pgData *> $null
if ($LASTEXITCODE -ne 0) { throw 'TimescaleDB is stopped. Run .\start-timescale.ps1 first.' }
if (-not (Test-Path -LiteralPath $python)) { throw 'The Python environment is missing.' }
if (-not (Test-Path -LiteralPath $mediaRestoreScript) -or -not (Test-Path -LiteralPath $restoreVerifier)) {
    throw 'The safe media restore or restored-instance verifier is missing.'
}
& $pgRestore --list $backup *> $null
if ($LASTEXITCODE -ne 0) { throw 'The archive is not a valid PostgreSQL custom-format backup.' }

$env:PGPASSWORD = $environment['TRION_DB_ADMIN_PASSWORD']
$created = $false
$createdMedia = $false
try {
    $existing = & $psql -X -h 127.0.0.1 -p 55432 -U postgres -d postgres -At -c "SELECT 1 FROM pg_database WHERE datname='$TargetDatabase'"
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect PostgreSQL databases.' }
    if (([string]($existing -join '')).Trim()) {
        throw "Target database already exists; no data was changed: $TargetDatabase"
    }
    if (Test-Path -LiteralPath $mediaRestoreDirectory) {
        throw "Target media directory already exists; no files were changed: $mediaRestoreDirectory"
    }

    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55432 -U postgres -d postgres -c "CREATE DATABASE $TargetDatabase OWNER postgres"
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the new restore database.' }
    $created = $true

    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55432 -U postgres -d $TargetDatabase -c 'CREATE EXTENSION timescaledb'
    if ($LASTEXITCODE -ne 0) { throw 'Could not install TimescaleDB in the restore database.' }

    & $pgRestore --exit-on-error --no-owner --no-comments --host=127.0.0.1 --port=55432 --username=postgres --dbname=$TargetDatabase $backup
    if ($LASTEXITCODE -ne 0) { throw 'Database restore failed; the incomplete new database will be removed.' }

    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55432 -U postgres -d $TargetDatabase -c @"
REVOKE ALL ON DATABASE $TargetDatabase FROM PUBLIC;
GRANT CONNECT ON DATABASE $TargetDatabase TO witness_world_app;
GRANT USAGE ON SCHEMA public TO witness_world_app;
REVOKE CREATE ON SCHEMA public FROM witness_world_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO witness_world_app;
REVOKE UPDATE, DELETE ON TABLE audit_log, commons_ledger FROM witness_world_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO witness_world_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO witness_world_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO witness_world_app;
"@
    if ($LASTEXITCODE -ne 0) { throw 'Could not apply restricted application privileges to restored database.' }

    $databaseUrl = 'postgresql+psycopg://witness_world_app:{0}@127.0.0.1:55432/{1}' -f $environment['TRION_DB_PASSWORD'], $TargetDatabase
    $env:TRION_DATABASE_URL = $databaseUrl
    $env:TRION_MEDIA_DIR = $mediaRestoreDirectory
    & $python $mediaRestoreScript --archive $mediaBackup --target $mediaRestoreDirectory
    if ($LASTEXITCODE -ne 0) { throw 'The media archive could not be safely extracted to its isolated restore directory.' }
    $createdMedia = $true

    $currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    & icacls.exe $mediaRestoreDirectory /inheritance:r /grant:r ("*{0}:(OI)(CI)(F)" -f $currentSid) | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict access to the restored media directory.' }

    & $python (Join-Path $projectRoot 'scripts\migrate_timescale_schema.py')
    if ($LASTEXITCODE -ne 0) { throw 'The restored database schema migration failed.' }

    & $python $restoreVerifier
    if ($LASTEXITCODE -ne 0) { throw 'The restored app, audit chain, or media manifest failed validation.' }

    if ($DiscardAfterValidation) {
        Write-Host 'Restore validation passed; removing the disposable restored database and media directory.' -ForegroundColor Green
        return
    }

    if ($MakeActive) {
        $updated = @()
        $foundUrl = $false
        foreach ($line in Get-Content -LiteralPath $envPath -Encoding utf8) {
            if ($line -match '^TRION_DATABASE_URL=') {
                $updated += "TRION_DATABASE_URL=$databaseUrl"
                $foundUrl = $true
            }
            elseif ($line -match '^TRION_MEDIA_DIR=') {
                $updated += "TRION_MEDIA_DIR=$mediaRestoreDirectory"
            }
            else { $updated += $line }
        }
        if (-not $foundUrl) { $updated += "TRION_DATABASE_URL=$databaseUrl" }
        if (-not ($updated | Where-Object { $_ -match '^TRION_MEDIA_DIR=' })) {
            $updated += "TRION_MEDIA_DIR=$mediaRestoreDirectory"
        }
        [System.IO.File]::WriteAllLines($envPath, $updated, [System.Text.UTF8Encoding]::new($false))
    }

    $created = $false
    Write-Host "Restore verified in new database: $TargetDatabase" -ForegroundColor Green
    if ($MakeActive) {
        Write-Host 'This database and its isolated media directory are selected for the next app launch; restart the current API to switch them.' -ForegroundColor Green
    }
    else {
        Write-Host "The current database remains active. Restored media is at $mediaRestoreDirectory. Use -MakeActive during restore to select both for the next app launch." -ForegroundColor Green
    }
    $createdMedia = $false
}
finally {
    if ($created) {
        $env:PGPASSWORD = $environment['TRION_DB_ADMIN_PASSWORD']
        & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 55432 -U postgres -d postgres -c "DROP DATABASE $TargetDatabase WITH (FORCE)" | Out-Null
        if ($LASTEXITCODE -ne 0) { Write-Error "Could not remove the incomplete restore database $TargetDatabase." }
    }
    if ($createdMedia) {
        Remove-Item -LiteralPath $mediaRestoreDirectory -Recurse -Force -ErrorAction SilentlyContinue
    }
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    if ($null -ne $previousDatabaseUrl) {
        $env:TRION_DATABASE_URL = $previousDatabaseUrl
    }
    else {
        Remove-Item Env:\TRION_DATABASE_URL -ErrorAction SilentlyContinue
    }
    if ($null -ne $previousMediaDirectory) {
        $env:TRION_MEDIA_DIR = $previousMediaDirectory
    }
    else {
        Remove-Item Env:\TRION_MEDIA_DIR -ErrorAction SilentlyContinue
    }
}

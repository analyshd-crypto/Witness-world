$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $projectRoot
$secureDataScript = Join-Path $projectRoot 'scripts\secure_local_data.ps1'
& $secureDataScript -DataDirectory (Join-Path $projectRoot 'data')
if ($LASTEXITCODE -ne 0) { throw 'Could not secure the local Witness World data directory.' }

$runtime = Join-Path $projectRoot 'runtime'
$pgArchive = Join-Path $projectRoot 'tmp\postgresql-17.12-3-windows-x64-binaries.zip'
$tsArchive = Join-Path $projectRoot 'tmp\timescaledb-postgresql-17-windows-amd64.zip'
$pgExtract = Join-Path $runtime 'postgresql-17.12'
$tsExtract = Join-Path $runtime 'timescaledb-2.32.2'
$pgRoot = Join-Path $pgExtract 'pgsql'
$tsRoot = Join-Path $tsExtract 'timescaledb'
$pgData = Join-Path $projectRoot 'data\timescale\pgdata'
$envPath = Join-Path $projectRoot '.env'
$port = 55432
$dbName = 'witness_world'
$dbUser = 'witness_world_app'

$pgUrl = 'https://get.enterprisedb.com/postgresql/postgresql-17.12-3-windows-x64-binaries.zip'
$pgSha256 = '6ae2465747d38647b156ad2465b16a3e463e88e4b22bd8e154333144c7b04ef4'
$tsUrl = 'https://github.com/timescale/timescaledb/releases/download/2.32.2/timescaledb-postgresql-17-windows-amd64.zip'
$tsSha256 = '5720fe928d8a5b4750e5a25c35e641a9d5f46117629b8bbb77ad31c5e65949c4'

function New-RandomHex {
    $bytes = [byte[]]::new(32)
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToHexString($bytes).ToLowerInvariant()
}

function Get-EnvironmentValues([string]$Path) {
    $values = @{}
    if (Test-Path -LiteralPath $Path) {
        foreach ($line in Get-Content -LiteralPath $Path -Encoding utf8) {
            if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') { continue }
            $values[$matches[1]] = $matches[2]
        }
    }
    return $values
}

function Ensure-Archive([string]$Url, [string]$Path, [string]$ExpectedHash) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Path) | Out-Null
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "Downloading $(Split-Path -Leaf $Path) from its official release source…" -ForegroundColor Cyan
        & curl.exe --fail --location --retry 3 --output $Path $Url
        if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
    }
    $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $ExpectedHash) {
        throw "Checksum mismatch for $(Split-Path -Leaf $Path). The archive was not installed."
    }
}

$pgDataExists = Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION')
$hadEnvironmentFile = Test-Path -LiteralPath $envPath
if ($pgDataExists -and -not $hadEnvironmentFile) {
    throw "A PostgreSQL cluster exists without its credential file; preserving it: $pgData"
}
$values = Get-EnvironmentValues $envPath
if ($pgDataExists -and -not $values['TRION_DB_ADMIN_PASSWORD']) {
    throw 'The local PostgreSQL admin credential is missing; no database was changed.'
}

$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $pythonCommand) { throw 'Python 3 is required to extract the verified database archives.' }
    $python = $pythonCommand.Source
}

Ensure-Archive $pgUrl $pgArchive $pgSha256
Ensure-Archive $tsUrl $tsArchive $tsSha256

if (-not (Test-Path -LiteralPath (Join-Path $pgRoot 'bin\postgres.exe'))) {
    if (Test-Path -LiteralPath $pgExtract) {
        throw "The PostgreSQL extraction directory already exists but is incomplete: $pgExtract"
    }
    & $python (Join-Path $projectRoot 'scripts\extract_verified_zip.py') $pgArchive $pgExtract $pgSha256
    if ($LASTEXITCODE -ne 0) { throw 'Verified PostgreSQL extraction failed.' }
}
if (-not (Test-Path -LiteralPath (Join-Path $tsRoot 'timescaledb.control'))) {
    if (Test-Path -LiteralPath $tsExtract) {
        throw "The TimescaleDB extraction directory already exists but is incomplete: $tsExtract"
    }
    & $python (Join-Path $projectRoot 'scripts\extract_verified_zip.py') $tsArchive $tsExtract $tsSha256
    if ($LASTEXITCODE -ne 0) { throw 'Verified TimescaleDB extraction failed.' }
}

$pgLib = Join-Path $pgRoot 'lib'
$pgExtensions = Join-Path $pgRoot 'share\extension'
New-Item -ItemType Directory -Force -Path $pgLib,$pgExtensions | Out-Null
$pgCtl = Join-Path $pgRoot 'bin\pg_ctl.exe'
$pgServerRunning = $false
if ($pgDataExists) {
    & $pgCtl status -D $pgData *> $null
    $pgServerRunning = $LASTEXITCODE -eq 0
}
$extensionFiles = Get-ChildItem -LiteralPath $tsRoot -File | Where-Object {
    $_.Name -eq 'timescaledb.dll' -or
    $_.Name -match '^timescaledb.*\.dll$' -or
    $_.Name -eq 'timescaledb.control' -or
    $_.Name -like 'timescaledb--*.sql'
}
foreach ($file in $extensionFiles) {
    $targetDirectory = if ($file.Extension -eq '.dll') { $pgLib } else { $pgExtensions }
    $targetFile = Join-Path $targetDirectory $file.Name
    if (Test-Path -LiteralPath $targetFile) {
        $sourceHash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        $targetHash = (Get-FileHash -LiteralPath $targetFile -Algorithm SHA256).Hash
        if ($sourceHash -eq $targetHash) { continue }
        if ($pgServerRunning) {
            throw "TimescaleDB file $targetFile differs from the pinned release; stop the server before replacing it."
        }
    }
    Copy-Item -LiteralPath $file.FullName -Destination $targetDirectory -Force
}

$dbPassword = $values['TRION_DB_PASSWORD']
if (-not $dbPassword) { $dbPassword = New-RandomHex }
$adminPassword = $values['TRION_DB_ADMIN_PASSWORD']
if (-not $adminPassword) { $adminPassword = New-RandomHex }
$dockerAppPassword = $values['TRION_DOCKER_APP_PASSWORD']
if (-not $dockerAppPassword) { $dockerAppPassword = New-RandomHex }
$databaseUrl = 'postgresql+psycopg://{0}:{1}@127.0.0.1:{2}/{3}' -f $dbUser,$dbPassword,$port,$dbName
$lines = @(
    "TRION_DATABASE_URL=$databaseUrl",
    "TRION_DB_PASSWORD=$dbPassword",
    "TRION_DB_ADMIN_PASSWORD=$adminPassword",
    "TRION_DOCKER_APP_PASSWORD=$dockerAppPassword",
    'TRION_SEED_DEMO_DATA=false'
)
foreach ($key in @(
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
    'TRION_PAYSTACK_SECRET_KEY',
    'TRION_PAYSTACK_WEBHOOK_SECRET',
    'TRION_PAYSTACK_CURRENCY',
    'TRION_USSD_SIMULATOR_ENABLED',
    'TRION_USSD_CALLBACK_SECRET',
    'TRION_GATEWAY_ALLOWED_HOSTS',
    'TRION_DATA_DIR',
    'TRION_MEDIA_DIR'
)) {
    if ($values.ContainsKey($key) -and -not [string]::IsNullOrWhiteSpace($values[$key])) {
        $lines += "$key=$($values[$key])"
    }
}
# Preserve any other operator TRION_* settings already in .env (payments,
# gateway, data locations, ...) instead of silently dropping them on re-run.
$writtenKeys = @('TRION_DATABASE_URL', 'TRION_DB_PASSWORD', 'TRION_DB_ADMIN_PASSWORD', 'TRION_DOCKER_APP_PASSWORD', 'TRION_SEED_DEMO_DATA')
foreach ($line in $lines) {
    if ($line -match '^([^=]+)=') { $writtenKeys += $matches[1] }
}
foreach ($key in $values.Keys) {
    if ($writtenKeys -notcontains $key -and $key.StartsWith('TRION_') -and -not [string]::IsNullOrWhiteSpace($values[$key])) {
        $lines += "$key=$($values[$key])"
    }
}
[System.IO.File]::WriteAllLines($envPath, $lines, [System.Text.UTF8Encoding]::new($false))
$currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $envPath /inheritance:r /grant:r ("*{0}:(F)" -f $currentSid) | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict access to the local database credentials file.' }

if ((Test-Path -LiteralPath $pgData) -and -not $pgDataExists) {
    throw "The PostgreSQL data directory exists but is not initialized. Preserving it: $pgData"
}
if (-not $pgDataExists) {
    New-Item -ItemType Directory -Force -Path $pgData,(Join-Path $projectRoot 'data\timescale\log') | Out-Null
    $passwordFile = Join-Path $env:TEMP ("witness-world-admin-" + [guid]::NewGuid().ToString('N') + '.txt')
    [System.IO.File]::WriteAllText($passwordFile, $adminPassword, [System.Text.Encoding]::ASCII)
    try {
        & (Join-Path $pgRoot 'bin\initdb.exe') -D $pgData -U postgres --encoding=UTF8 --auth-local=scram-sha-256 --auth-host=scram-sha-256 --pwfile=$passwordFile
        if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL initdb failed.' }
    }
    finally {
        Remove-Item -LiteralPath $passwordFile -Force -ErrorAction SilentlyContinue
    }

    @(
        '',
        "listen_addresses = '127.0.0.1'",
        "port = $port",
        "shared_preload_libraries = 'timescaledb'",
        "password_encryption = 'scram-sha-256'",
        "shared_buffers = '512MB'",
        "max_connections = 50",
        "logging_collector = on",
        "log_directory = 'log'",
        "log_filename = 'postgresql-%Y-%m-%d_%H%M%S.log'",
        "log_rotation_age = '1d'"
    ) | Add-Content -LiteralPath (Join-Path $pgData 'postgresql.conf') -Encoding ascii
    @(
        'local all all scram-sha-256',
        'host all all 127.0.0.1/32 scram-sha-256'
    ) | Set-Content -LiteralPath (Join-Path $pgData 'pg_hba.conf') -Encoding ascii
}

& $pgCtl status -D $pgData *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Starting the private TimescaleDB server on loopback…' -ForegroundColor Cyan
    & $pgCtl start -D $pgData -l (Join-Path $projectRoot 'data\timescale\postgres.log') -w -t 60
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL did not start. Check data\timescale\postgres.log.' }
}

$env:PGPASSWORD = $adminPassword
$psql = Join-Path $pgRoot 'bin\psql.exe'
try {
    $roleQuery = & $psql -X -h 127.0.0.1 -p $port -U postgres -d postgres -At -c "SELECT 1 FROM pg_roles WHERE rolname='$dbUser'"
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect PostgreSQL roles.' }
    $rolePresent = ([string]($roleQuery -join '')).Trim()
    if (-not $rolePresent) {
        "CREATE ROLE $dbUser LOGIN PASSWORD '$dbPassword' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;" |
            & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $port -U postgres -d postgres
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the restricted application database role.' }
    }
    $databaseQuery = & $psql -X -h 127.0.0.1 -p $port -U postgres -d postgres -At -c "SELECT 1 FROM pg_database WHERE datname='$dbName'"
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect PostgreSQL databases.' }
    $databasePresent = ([string]($databaseQuery -join '')).Trim()
    if (-not $databasePresent) {
        & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $port -U postgres -d postgres -c "CREATE DATABASE $dbName OWNER $dbUser;"
        if ($LASTEXITCODE -ne 0) { throw 'Could not create the Witness World database.' }
    }
    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $port -U postgres -d $dbName -c 'CREATE EXTENSION IF NOT EXISTS timescaledb;'
    if ($LASTEXITCODE -ne 0) { throw 'Could not initialize the TimescaleDB extension.' }
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

$previousDatabaseUrl = $env:TRION_DATABASE_URL
$adminDatabaseUrl = 'postgresql+psycopg://postgres:{0}@127.0.0.1:{1}/{2}' -f $adminPassword,$port,$dbName
try {
    # Migrations and append-only trigger ownership belong to the administrator role.
    $env:TRION_DATABASE_URL = $adminDatabaseUrl
    & $python -c 'from backend.database import initialize_timescale; initialize_timescale()'
    if ($LASTEXITCODE -ne 0) { throw 'Witness World schema initialization failed on TimescaleDB.' }

    $sqlitePath = Join-Path $projectRoot 'data\trion.sqlite3'
    if (Test-Path -LiteralPath $sqlitePath) {
        & $python (Join-Path $projectRoot 'scripts\migrate_sqlite_to_timescale.py') --source $sqlitePath
        if ($LASTEXITCODE -ne 0) { throw 'SQLite data migration failed. The original SQLite database remains intact.' }
    }
}
finally {
    if ($null -ne $previousDatabaseUrl) {
        $env:TRION_DATABASE_URL = $previousDatabaseUrl
    }
    else {
        Remove-Item Env:\TRION_DATABASE_URL -ErrorAction SilentlyContinue
    }
}

$env:PGPASSWORD = $adminPassword
$psql = Join-Path $pgRoot 'bin\psql.exe'
try {
    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $port -U postgres -d postgres -c "ALTER DATABASE $dbName OWNER TO postgres;"
    if ($LASTEXITCODE -ne 0) { throw 'Could not transfer database ownership to the administrator role.' }
    & $psql -X -v ON_ERROR_STOP=1 -h 127.0.0.1 -p $port -U postgres -d $dbName -c @"
REASSIGN OWNED BY $dbUser TO postgres;
REVOKE ALL ON DATABASE $dbName FROM PUBLIC;
GRANT CONNECT ON DATABASE $dbName TO $dbUser;
REVOKE CREATE ON SCHEMA public FROM $dbUser;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO $dbUser;
REVOKE UPDATE, DELETE ON TABLE audit_log, commons_ledger, evm_reorgs FROM $dbUser;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO $dbUser;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO $dbUser;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO $dbUser;
"@
    if ($LASTEXITCODE -ne 0) { throw 'Could not restrict TimescaleDB application privileges.' }
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

Write-Host 'TimescaleDB 2.32.2 is initialized with a loopback-only PostgreSQL 17.12 instance.' -ForegroundColor Green
Write-Host 'Application tables are administrator-owned; the app role has data access but cannot alter schema or append-only triggers.' -ForegroundColor Green
Write-Host 'Existing local records were copied into TimescaleDB; the SQLite database remains unchanged.' -ForegroundColor Green
Write-Host 'Run .\start-timescale.ps1 to start the Go gateway and React/FastAPI app on this database.' -ForegroundColor Green

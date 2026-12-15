param(
    [Parameter(Mandatory = $true)]
    [string]$DataDirectory
)

$ErrorActionPreference = 'Stop'
$dataPath = [System.IO.Path]::GetFullPath($DataDirectory)
if (-not (Test-Path -LiteralPath $dataPath -PathType Container)) {
    New-Item -ItemType Directory -Force -Path $dataPath | Out-Null
}

$currentSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $dataPath /inheritance:r /C /Q *> $null
if ($LASTEXITCODE -ne 0) { throw 'Could not disable inherited access on the local data directory.' }

& icacls.exe $dataPath /grant:r ("*{0}:(OI)(CI)F" -f $currentSid) '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /C /Q *> $null
if ($LASTEXITCODE -ne 0) { throw 'Could not grant local data access to the current account and Windows administrators.' }

# Reset every child to inherit from the now protected root. This also removes
# broader inherited ACEs from the PostgreSQL cluster, SQLite recovery copy,
# uploaded media, logs, backups, and restore staging directories.
& icacls.exe (Join-Path $dataPath '*') /reset /T /C /Q *> $null
if ($LASTEXITCODE -ne 0) { throw 'Could not apply the protected data ACL to all local application files.' }

$auditOutput = & icacls.exe $dataPath /T /C /Q 2>&1
if ($LASTEXITCODE -ne 0) { throw 'Could not verify the local data ACL.' }
$auditIssues = @(
    $auditOutput | ForEach-Object { [string]$_ } | Where-Object {
        $_ -match 'CodexSandboxUsers|Access is denied|Failed processing [1-9][0-9]* files'
    }
)
if ($auditIssues.Count -gt 0) {
    throw 'The local data ACL audit found an unexpected broad group or inaccessible file.'
}

Write-Host 'Local Witness World data is restricted to the current account, SYSTEM, and local administrators.' -ForegroundColor Green

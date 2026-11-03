# Restores a backup made by RetailManagement.exe. Close the shop system first.
#
# Test a backup (restore drill; do this once a month). Restores into a scratch
# database, runs the integrity check on it, then removes it:
#
#   .\scripts\restore_backup.ps1 -Dump C:\RMS\backups\rms_rms_2026-10-26_175745.dump
#
# Make a backup the live database (after a disaster, or on a new PC after
# install_production.ps1). The current database is kept, renamed to
# rms_before_restore_<date>, never deleted:
#
#   .\scripts\restore_backup.ps1 -Dump E:\RMS-backups\rms_rms_....dump -Replace

param(
    [Parameter(Mandatory)] [string] $Dump,
    [switch] $Replace,
    [string] $Target = "C:\RMS"
)

$ErrorActionPreference = "Stop"
$app = Join-Path $Target "app"
$pgBin = Join-Path $Target "pgsql\bin"
$pgData = Join-Path $Target "pgdata"
$python = Join-Path $app ".venv\Scripts\python.exe"

function Native([string] $what, [scriptblock] $command) {
    $ErrorActionPreference = "Continue"
    & $command 2>&1 | ForEach-Object { "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" }
}

function Invoke-Superuser([string] $sql, [string] $database = "postgres") {
    Native "psql" { & "$pgBin\psql.exe" -U postgres -h localhost -p $port -d $database -q -v ON_ERROR_STOP=1 -c $sql }
}

$dotenv = @{}
foreach ($line in Get-Content (Join-Path $app ".env")) {
    if ($line -match "^\s*([A-Z_]+)\s*=\s*(.*)$") { $dotenv[$Matches[1]] = $Matches[2].Trim() }
}
$port = $dotenv["DB_PORT"]
$live = $dotenv["DB_NAME"]
$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$scratch = "${live}_restore_$stamp"

$Dump = (Resolve-Path $Dump).Path
# launcher_state.json exists while the launcher runs (from the desktop shortcut or the old exe).
if ((Test-Path (Join-Path $app "logs\launcher_state.json")) -or (Get-Process RetailManagement -ErrorAction SilentlyContinue)) {
    throw "The shop system is running. Close its window and wait for the backup to finish. (If it is closed, the last session crashed: open and close it once.)"
}

$startedPostgres = $false
& "$pgBin\pg_isready.exe" -h localhost -p $port | Out-Null
if ($LASTEXITCODE -ne 0) {
    $pgctl = Start-Process "$pgBin\pg_ctl.exe" -PassThru -WindowStyle Hidden -ArgumentList @(
        "start", "-w", "-t", "60", "-D", "`"$pgData`"", "-l", "`"$app\logs\postgres.log`""
    )
    $pgctl.WaitForExit()
    if ($pgctl.ExitCode -ne 0) { throw "PostgreSQL did not start, see $app\logs\postgres.log" }
    $startedPostgres = $true
}

try {
    $env:PGPASSWORD = (Get-Content (Join-Path $Target "secrets\postgres-superuser-password.txt") -Raw).Trim()
    Write-Host "Restoring $Dump into new database $scratch ..."
    Invoke-Superuser "CREATE DATABASE $scratch OWNER rms_owner ENCODING 'UTF8' TEMPLATE template0;"
    Invoke-Superuser "REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT USAGE ON SCHEMA public TO rms_app;" $scratch

    # As rms_owner, like the original. Triggers are created after the data is
    # loaded, so the rows (and their hash chain) come back exactly as saved.
    $env:PGPASSWORD = $dotenv["DB_PASSWORD"]
    Native "pg_restore" {
        & "$pgBin\pg_restore.exe" -h localhost -p $port -U $dotenv["DB_USER"] -d $scratch --exit-on-error --single-transaction $Dump
    }

    Write-Host "Checking the restored data ..."
    $env:DB_NAME = $scratch
    Push-Location $app
    try {
        Native "Integrity check of the restored database" { & $python manage.py verify_integrity }
    } finally {
        Pop-Location
        Remove-Item Env:DB_NAME
    }

    $env:PGPASSWORD = (Get-Content (Join-Path $Target "secrets\postgres-superuser-password.txt") -Raw).Trim()
    if ($Replace) {
        $kept = "${live}_before_restore_$stamp"
        Invoke-Superuser "ALTER DATABASE $live RENAME TO $kept;"
        Invoke-Superuser "ALTER DATABASE $scratch RENAME TO $live;"
        Write-Host ""
        Write-Host "Restored. The backup is now the live database. The previous one is kept as $kept."
    } else {
        Invoke-Superuser "DROP DATABASE $scratch;"
        Write-Host ""
        Write-Host "Restore drill passed: the backup is complete and its records are consistent."
    }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    if ($startedPostgres) { Native "Stopping PostgreSQL" { & "$pgBin\pg_ctl.exe" stop -w -m fast -D $pgData } }
}

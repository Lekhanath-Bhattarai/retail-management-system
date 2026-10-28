# Installs or updates the shop's production copy (default C:\RMS).
#
#   .\scripts\install_production.ps1
#
# First run: copies the app and PostgreSQL, creates a new database cluster
# (data checksums, random passwords), the owner login and the desktop shortcut.
# Later runs: update the app code and the exe only. The database and backups
# are never touched; new migrations run the next time the app starts.
#
#   C:\RMS\RetailManagement.exe    double-click to open the system
#   C:\RMS\app                     code, .venv, .env, logs
#   C:\RMS\pgsql  C:\RMS\pgdata    PostgreSQL 18 and the shop's data
#   C:\RMS\backups                 automatic backups
#   C:\RMS\secrets                 passwords (only this Windows user can read)
#
# Needs: Python 3.12, internet for the first package install, the launcher
# exe built (scripts\build_launcher.ps1) and static\css\app.css built
# (scripts\build_css.ps1). See D15 in PROJECT_NOTES.md.

param(
    [string] $Target = "C:\RMS",
    [string] $PgSource = "C:\rms-dev\pgsql",
    [int] $DbPort = 5433,
    [int] $AppPort = 80,  # phones get an address without a number; the app falls back to 8765 if 80 is taken
    [string] $OwnerUsername = "owner",
    [switch] $NoShortcut,
    [switch] $AllowUncommitted  # ship edits that are not committed (normally refused)
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..").Path
$app = Join-Path $Target "app"
$pgBin = Join-Path $Target "pgsql\bin"
$pgData = Join-Path $Target "pgdata"
$secrets = Join-Path $Target "secrets"
$envFile = Join-Path $app ".env"
$python = Join-Path $app ".venv\Scripts\python.exe"
$builtExe = Join-Path $root "launcher\dist\RetailManagement.exe"

# Native tools log progress to stderr; judge them by exit code, not by output.
function Native([string] $what, [scriptblock] $command) {
    $ErrorActionPreference = "Continue"
    & $command 2>&1 | ForEach-Object { "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" }
}

function Copy-Folder([string] $from, [string] $to, [string[]] $options) {
    $ErrorActionPreference = "Continue"
    robocopy $from $to @options /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copying $from to $to failed (robocopy exit code $LASTEXITCODE)" }
}

function Test-PortOpen([int] $port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.ConnectAsync("127.0.0.1", $port).Wait(500) -and $client.Connected } catch { $false } finally { $client.Dispose() }
}

function New-Secret([int] $bytes = 24) {
    $buffer = New-Object byte[] $bytes
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    [Convert]::ToBase64String($buffer) -replace "[+/=]", ""
}

# Easy to type at the counter: no 0/O, 1/l/I.
function New-LoginPassword {
    $alphabet = "abcdefghjkmnpqrstuvwxyzACDEFGHJKLMNPQRSTUVWXYZ23456789"
    $buffer = New-Object byte[] 12
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($buffer)
    $chars = $buffer | ForEach-Object { $alphabet[$_ % $alphabet.Length] }
    (-join $chars[0..3]) + "-" + (-join $chars[4..7]) + "-" + (-join $chars[8..11])
}

# Only this Windows user, SYSTEM and Administrators may read it.
function Set-PrivateAccess([string] $path) {
    $ErrorActionPreference = "Continue"
    $rights = if (Test-Path $path -PathType Container) { "(OI)(CI)F" } else { "F" }
    icacls $path /inheritance:r /grant:r "${env:USERDOMAIN}\${env:USERNAME}:$rights" "*S-1-5-18:$rights" "*S-1-5-32-544:$rights" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not restrict access to $path" }
}

function Write-Utf8([string] $path, [string] $text) {
    [IO.File]::WriteAllText($path, $text, (New-Object System.Text.UTF8Encoding $false))
}

function Wait-Postgres {
    foreach ($i in 1..60) {
        & "$pgBin\pg_isready.exe" -h localhost -p $DbPort | Out-Null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep 1
    }
    throw "PostgreSQL did not start, see $Target\setup-postgres.log"
}

# --- Checks ------------------------------------------------------------------

if (-not (Test-Path $builtExe)) { throw "Build the launcher first: .\scripts\build_launcher.ps1" }
$cssMissing = -not (Test-Path (Join-Path $root "static\css\app.css"))
if ($cssMissing) {
    Write-Warning "static\css\app.css is missing: screens will be unstyled. Run .\scripts\build_css.ps1, then this script again."
}
# The shop gets exactly one commit, so RELEASE.txt says what it runs.
$ErrorActionPreference = "Continue"
$commit = git -C $root rev-parse --short HEAD 2>$null
$branch = git -C $root rev-parse --abbrev-ref HEAD 2>$null
$uncommitted = git -C $root status --porcelain 2>$null
$ErrorActionPreference = "Stop"
if (-not $commit) { $commit = "unknown (no git)"; $branch = "" }
if ($uncommitted -and -not $AllowUncommitted) {
    throw "There are uncommitted changes (git status). Commit them, or add -AllowUncommitted to ship them anyway."
}
if ((Get-Process RetailManagement -ErrorAction SilentlyContinue) -or (Test-PortOpen $DbPort)) {
    throw "The shop system is running. Close its window, wait for the backup to finish, then run this again."
}
$firstInstall = -not (Test-Path $pgData)
if ($firstInstall -and (Test-Path $envFile)) {
    throw "$envFile exists but there is no database at $pgData. Stopping so nothing is overwritten."
}

# --- Code, PostgreSQL, Python packages ----------------------------------------

Write-Host "Copying the app to $app ..."
New-Item -ItemType Directory -Force $app | Out-Null
Copy-Folder $root $app @(
    "/MIR", "/XD", ".git", ".venv", "logs", "tools", "build", "staticfiles", "__pycache__", (Join-Path $root "launcher\dist"),
    "/XF", ".env", "*.pyc", "*.log", "*.dump"
)
Copy-Item $builtExe (Join-Path $Target "RetailManagement.exe") -Force
Write-Utf8 (Join-Path $app "RELEASE.txt") (@(
    "Commit:    $commit $(if ($uncommitted) { '+ uncommitted changes' })"
    "Branch:    $branch"
    "Installed: $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
) -join "`r`n")

if (-not (Test-Path $pgBin)) {
    Write-Host "Copying PostgreSQL from $PgSource ..."
    Copy-Folder $PgSource (Join-Path $Target "pgsql") @("/E", "/XD", "pgAdmin 4", "symbols", "doc")
}

if (-not (Test-Path $python)) {
    $basePython = ((Get-Content (Join-Path $root ".venv\pyvenv.cfg")) -match "^executable\s*=") -replace "^executable\s*=\s*", ""
    Write-Host "Creating the Python environment with $basePython ..."
    Native "Creating .venv" { & $basePython -m venv (Join-Path $app ".venv") }
}
Write-Host "Installing Python packages ..."
Native "pip install" { & $python -m pip install -q --disable-pip-version-check -r (Join-Path $app "requirements.txt") }

# --- First install: database cluster, roles, settings, owner login -----------

if ($firstInstall) {
    New-Item -ItemType Directory -Force $secrets | Out-Null
    Set-PrivateAccess $secrets
    $superPassword = New-Secret
    $ownerDbPassword = New-Secret
    $appDbPassword = New-Secret
    $loginPassword = New-LoginPassword
    $superFile = Join-Path $secrets "postgres-superuser-password.txt"
    Write-Utf8 $superFile $superPassword

    Write-Host "Creating the database cluster in $pgData ..."
    # builtin C.UTF-8: sort order does not depend on Windows updates (no collation drift).
    Native "initdb" {
        & "$pgBin\initdb.exe" -D $pgData -U postgres "--pwfile=$superFile" --auth=scram-sha-256 -E UTF8 `
            --locale=C --locale-provider=builtin --builtin-locale=C.UTF-8 --data-checksums
    }
    Add-Content (Join-Path $pgData "postgresql.conf") "`n# Retail Management System`nport = $DbPort`nlisten_addresses = 'localhost'`n" -Encoding ascii

    Write-Utf8 $envFile (@(
        "# Production settings, written by scripts\install_production.ps1. Never share or commit."
        "DJANGO_SECRET_KEY=$(New-Secret 48)"
        "DJANGO_DEBUG=False"
        "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1"
        ""
        "DB_NAME=rms"
        "DB_HOST=localhost"
        "DB_PORT=$DbPort"
        "DB_USER=rms_owner"
        "DB_PASSWORD=$ownerDbPassword"
        "DB_APP_USER=rms_app"
        "DB_APP_PASSWORD=$appDbPassword"
    ) -join "`r`n")
    Set-PrivateAccess $envFile

    # pg_ctl leaves the server running in the background; do not wait on its children.
    $pgctl = Start-Process "$pgBin\pg_ctl.exe" -PassThru -WindowStyle Hidden -ArgumentList @(
        "start", "-w", "-t", "60", "-D", "`"$pgData`"", "-l", "`"$Target\setup-postgres.log`""
    )
    $pgctl.WaitForExit()
    try {
        Wait-Postgres
        Write-Host "Creating the database and its roles ..."
        $env:PGPASSWORD = $superPassword
        Native "create_roles.sql" {
            & "$pgBin\psql.exe" -U postgres -h localhost -p $DbPort -q -v db_name=rms `
                -v "owner_password=$ownerDbPassword" -v "app_password=$appDbPassword" -f (Join-Path $app "scripts\db\create_roles.sql")
        }
        Remove-Item Env:PGPASSWORD

        Push-Location $app
        try {
            Write-Host "Creating tables ..."
            Native "migrate" { & $python manage.py migrate --noinput -v 0 }
            Native "ensure_fiscal_year" { & $python manage.py ensure_fiscal_year --next }
            $env:DJANGO_SUPERUSER_PASSWORD = $loginPassword
            Native "createsuperuser" { & $python manage.py createsuperuser --noinput --username $OwnerUsername --email "$OwnerUsername@shop.invalid" }
            Remove-Item Env:DJANGO_SUPERUSER_PASSWORD
            Native "verify_integrity" { & $python manage.py verify_integrity }
        } finally {
            Pop-Location
        }
    } finally {
        Remove-Item Env:PGPASSWORD, Env:DJANGO_SUPERUSER_PASSWORD -ErrorAction SilentlyContinue
        Native "Stopping PostgreSQL" { & "$pgBin\pg_ctl.exe" stop -w -m fast -D $pgData }
    }

    Write-Utf8 (Join-Path $secrets "owner-login.txt") (@(
        "Retail Management System - first login"
        "Username: $OwnerUsername"
        "Password: $loginPassword"
        ""
        "Change it after the first login: Admin > Change password (top right of the admin page)."
    ) -join "`r`n")

    Write-Utf8 (Join-Path $Target "rms_launcher.json") (@{
        project_dir = "app"
        postgres_bin = "pgsql\bin"
        postgres_data = "pgdata"
        manage_postgres = $true
        host = "127.0.0.1"
        port = $AppPort
        fallback_port = 8765
        backup_dir = "backups"
        extra_backup_dirs = @("E:\RMS-backups")
        browser = ""
        kiosk_printing = $false
        keep_daily_days = 30
        keep_monthly_days = 730
        backup_every_hours = 2
        mobile_access = $true
    } | ConvertTo-Json)
}

# Double-click helper for the firewall rule that lets phones connect (D18).
Write-Utf8 (Join-Path $Target "Allow Phones (run once).cmd") (@(
    "@echo off"
    "rem Lets phones on the shop Wi-Fi open the system. Windows asks for administrator rights."
    "powershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0app\scripts\allow_mobile_firewall.ps1`""
) -join "`r`n")

if (-not $NoShortcut) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Retail Management.lnk"))
    $link.TargetPath = Join-Path $Target "RetailManagement.exe"
    $link.WorkingDirectory = $Target
    $link.Description = "Open the shop system (closing it backs up and shuts down)"
    $link.Save()
}

Write-Host ""
if ($cssMissing) { Write-Warning "Screens are unstyled until you run .\scripts\build_css.ps1 and this script again." }
if ($firstInstall) {
    Write-Host "Installed. Double-click 'Retail Management' on the desktop."
    Write-Host "First login: $OwnerUsername / $loginPassword  (also in $secrets\owner-login.txt)"
} else {
    Write-Host "Updated to $commit. Database and backups untouched; changes apply the next time the app opens."
}

# Installs or updates the shop's copy of the system (default C:\RMS).
# Normally started by double-clicking "Install Retail Management.cmd" in the
# downloaded folder (INSTALL-WINDOWS.md); or:
#
#   powershell -ExecutionPolicy Bypass -File .\scripts\install_production.ps1
#
# Needs only Windows 10/11 (64-bit) and internet. No administrator account, no
# git, no VS Code. It downloads what is missing (checked against fixed SHA-256
# sums) and keeps it private to C:\RMS:
#
#   C:\RMS\python                  Python 3.12 (not on PATH, nothing else uses it)
#   C:\RMS\pgsql  C:\RMS\pgdata    PostgreSQL 18 and the shop's data
#   C:\RMS\app                     code, .venv, .env, logs
#   C:\RMS\backups                 automatic backups
#   C:\RMS\secrets                 passwords (only this Windows user can read)
#   C:\RMS\Retail Management.pyw   what the desktop shortcut opens
#
# First run: also the database (data checksums, random passwords), all products
# from the price lists, the owner and cashier accounts (each chooses a password
# at the first sign-in, D33; with -Developer also a Super Admin account, D36), the desktop shortcut. Later runs (a newer download):
# update the code and packages only. The database and backups are never touched;
# new migrations run the next time the app opens. See D15 and D35.

param(
    [string] $Target = "C:\RMS",
    [string] $PgSource = "",  # a PostgreSQL folder (with bin\) to copy instead of downloading
    [int] $DbPort = 5433,
    [int] $AppPort = 80,  # phones get an address without a number; the app falls back to 8765 if 80 is taken
    [string] $Owner = "samrachana",
    [string] $Cashier = "cashier",
    [string] $Developer = "",  # first install: also a Super Admin account for the developer (D36), e.g. -Developer aash
    [switch] $NoShortcut,
    [switch] $AllowUncommitted  # from a git checkout: ship edits that are not committed (normally refused)
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # the progress bar makes downloads in Windows PowerShell 10x slower
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = (Resolve-Path "$PSScriptRoot\..").Path
$app = Join-Path $Target "app"
$pyHome = Join-Path $Target "python"
$pgBin = Join-Path $Target "pgsql\bin"
$pgData = Join-Path $Target "pgdata"
$secrets = Join-Path $Target "secrets"
$downloads = Join-Path $Target "downloads"
$envFile = Join-Path $app ".env"
$launcherConfig = Join-Path $Target "rms_launcher.json"
$python = Join-Path $app ".venv\Scripts\python.exe"

# Pinned downloads. To move to a newer version: download it, put its SHA-256 here.
$PythonUrl = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"  # last 3.12 with a Windows installer
$PythonSha256 = "67b5635e80ea51072b87941312d00ec8927c4db9ba18938f7ad2d27b328b95fb"
$PostgresUrl = "https://get.enterprisedb.com/postgresql/postgresql-18.6-1-windows-x64-binaries.zip"
$PostgresSha256 = "fbe23da234ee31547bf8a36d29dfd81e82b849df2d2b78d2eecb43d360252f8c"
$VcRedistUrl = "https://aka.ms/vs/17/release/vc_redist.x64.exe"  # always the newest; checked by Microsoft's signature

function Step([string] $text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }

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

function Read-DotEnv([string] $path) {
    $values = @{}
    foreach ($line in Get-Content $path) {
        if ($line -match "^\s*([A-Z_]+)\s*=\s*(.*)$") { $values[$Matches[1]] = $Matches[2].Trim() }
    }
    $values
}

# Downloads once into C:\RMS\downloads; a file that does not match its sum is deleted.
function Get-Download([string] $url, [string] $name, [string] $sha256) {
    New-Item -ItemType Directory -Force $downloads | Out-Null
    $file = Join-Path $downloads $name
    if (-not (Test-Path $file)) {
        Write-Host "  Downloading $name ..."
        Invoke-WebRequest -Uri $url -OutFile "$file.partial" -UseBasicParsing
        Move-Item "$file.partial" $file -Force
    }
    if ($sha256 -and (Get-FileHash $file -Algorithm SHA256).Hash -ne $sha256.ToUpper()) {
        Remove-Item $file -Force
        throw "$name is not the expected file (checksum differs). Run the installer again; if it repeats, the download site changed it."
    }
    $file
}

# --- Checks ------------------------------------------------------------------

if (-not [Environment]::Is64BitOperatingSystem) { throw "This needs 64-bit Windows 10 or 11." }
if ((Test-PortOpen $DbPort) -or (Get-Process RetailManagement -ErrorAction SilentlyContinue)) {
    throw "The shop system is running. Close its window, wait for the backup to finish, then run this again."
}
# rms_launcher.json is written last: a first install that stopped part-way (no internet,
# a closed window) is finished by the next run, each step skipping what is done.
$clusterExists = Test-Path $pgData
$firstInstall = -not (Test-Path $launcherConfig)
if (-not $clusterExists -and (Test-Path $envFile)) {
    throw "$envFile exists but there is no database at $pgData. Stopping so nothing is overwritten."
}
if ($clusterExists -and $firstInstall -and -not (Test-Path $envFile)) {
    throw "An earlier install stopped while creating the database. Delete the folder $pgData, then run this again."
}
if (-not (Test-Path (Join-Path $root "static\css\app.css"))) { throw "static\css\app.css is missing from this download." }

# A git checkout says which commit the shop runs; a GitHub ZIP download has no git.
$commit = "downloaded copy (no git)"; $branch = ""; $uncommitted = $null
if ((Test-Path (Join-Path $root ".git")) -and (Get-Command git -ErrorAction SilentlyContinue)) {
    $ErrorActionPreference = "Continue"
    $commit = git -C $root rev-parse --short HEAD 2>$null
    $branch = git -C $root rev-parse --abbrev-ref HEAD 2>$null
    $uncommitted = git -C $root status --porcelain 2>$null
    $ErrorActionPreference = "Stop"
    if ($uncommitted -and -not $AllowUncommitted) {
        throw "There are uncommitted changes (git status). Commit them, or add -AllowUncommitted to ship them anyway."
    }
}

# Files from a ZIP downloaded from the internet carry a "from the internet" mark.
Get-ChildItem $root -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue

if ($firstInstall) {
    Write-Host "Installing the Retail Management System into $Target."
    Write-Host "This takes 10 to 20 minutes (about 600 MB is downloaded)."
    if (-not $clusterExists) {
        $shopPhone = Read-Host "Shop phone number(s) to print on bills, e.g. 9869265318, 9860762404 (Enter to skip)"
    }
} else {
    Write-Host "Updating the Retail Management System in $Target. The data and backups are not touched."
}

# --- Python, Visual C++ runtime, PostgreSQL ----------------------------------

if (-not (Test-Path (Join-Path $pyHome "python.exe"))) {
    Step "Python 3.12"
    $installer = Get-Download $PythonUrl "python-3.12.10-amd64.exe" $PythonSha256
    # Just for this user, into C:\RMS\python: no administrator, not on PATH, no file associations.
    $p = Start-Process $installer -Wait -PassThru -ArgumentList @(
        "/quiet", "InstallAllUsers=0", "TargetDir=`"$pyHome`"", "PrependPath=0", "Include_launcher=0",
        "Include_test=0", "Include_doc=0", "Include_tcltk=0", "Shortcuts=0", "AssociateFiles=0"
    )
    if ($p.ExitCode -ne 0 -or -not (Test-Path (Join-Path $pyHome "python.exe"))) {
        # The installer only "modifies" a Python 3.12.10 that this user already has, ignoring TargetDir.
        throw "Python did not install into $pyHome (exit code $($p.ExitCode)). If Python 3.12.10 is already installed on this PC, uninstall it in Settings > Apps, then run this again."
    }
}

# PostgreSQL's Windows build needs Microsoft's Visual C++ runtime; most PCs have it already.
$system32 = Join-Path $env:WINDIR "System32"
if (-not ((Test-Path "$system32\msvcp140.dll") -and (Test-Path "$system32\vcruntime140.dll") -and (Test-Path "$system32\vcruntime140_1.dll"))) {
    Step "Microsoft Visual C++ runtime (Windows asks for permission: click Yes)"
    $redist = Get-Download $VcRedistUrl "vc_redist.x64.exe" ""
    $signature = Get-AuthenticodeSignature $redist
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") {
        Remove-Item $redist -Force
        throw "The Visual C++ runtime download is not signed by Microsoft. Run the installer again."
    }
    $p = Start-Process $redist -Verb RunAs -Wait -PassThru -ArgumentList "/install", "/quiet", "/norestart"
    if ($p.ExitCode -notin 0, 1638, 3010) { throw "The Visual C++ runtime did not install (exit code $($p.ExitCode))." }
}

if (-not (Test-Path $pgBin)) {
    Step "PostgreSQL 18"
    if ($PgSource) {
        Copy-Folder $PgSource (Join-Path $Target "pgsql") @("/E", "/XD", "pgAdmin 4", "pgAdmin", "symbols", "doc", "StackBuilder")
    } else {
        $zip = Get-Download $PostgresUrl "postgresql-18.6-1-windows-x64-binaries.zip" $PostgresSha256
        Write-Host "  Unpacking ..."
        # Windows' own tar is much faster than Expand-Archive; the admin tool and docs are left out.
        Native "Unpacking PostgreSQL" {
            & "$system32\tar.exe" -xf $zip -C $Target --exclude "pgsql/pgAdmin*" --exclude "pgsql/doc" --exclude "pgsql/symbols" --exclude "pgsql/StackBuilder"
        }
    }
    if (-not (Test-Path "$pgBin\postgres.exe")) { throw "PostgreSQL was not unpacked to $pgBin." }
}

# --- The app -----------------------------------------------------------------

Step "The app"
if ($root -ne $app) {
    New-Item -ItemType Directory -Force $app | Out-Null
    Copy-Folder $root $app @(
        "/MIR", "/XD", ".git", ".venv", "logs", "tools", "build", "staticfiles", "__pycache__", "price-list", "price-lists",
        (Join-Path $root "launcher\dist"), "/XF", ".env", "*.pyc", "*.log", "*.dump", "*.pdf"
    )
}
Write-Utf8 (Join-Path $app "RELEASE.txt") (@(
    "Commit:    $commit $(if ($uncommitted) { '+ uncommitted changes' })"
    "Branch:    $branch"
    "Installed: $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
) -join "`r`n")

if (-not (Test-Path $python)) {
    Native "Creating .venv" { & (Join-Path $pyHome "python.exe") -m venv (Join-Path $app ".venv") }
}
Step "Python packages (the longest step)"
Native "pip install" { & $python -m pip install -q --disable-pip-version-check -r (Join-Path $app "requirements.txt") }

# --- First install: database, settings, products, accounts --------------------

if ($firstInstall) {
    Step "Database"
    $superFile = Join-Path $secrets "postgres-superuser-password.txt"
    if (-not $clusterExists) {
        New-Item -ItemType Directory -Force $secrets | Out-Null
        Set-PrivateAccess $secrets
        Write-Utf8 $superFile (New-Secret)

        # builtin C.UTF-8: sort order does not depend on Windows updates (no collation drift).
        Native "initdb" {
            & "$pgBin\initdb.exe" -D $pgData -U postgres "--pwfile=$superFile" --auth=scram-sha-256 -E UTF8 `
                --locale=C --locale-provider=builtin --builtin-locale=C.UTF-8 --data-checksums
        }
        Add-Content (Join-Path $pgData "postgresql.conf") "`n# Retail Management System`nport = $DbPort`nlisten_addresses = 'localhost'`n" -Encoding ascii

        $settings = @(
            "# Production settings, written by scripts\install_production.ps1. Never share or commit."
            "DJANGO_SECRET_KEY=$(New-Secret 48)"
            "DJANGO_DEBUG=False"
            "DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1"
            ""
            "DB_NAME=rms"
            "DB_HOST=localhost"
            "DB_PORT=$DbPort"
            "DB_USER=rms_owner"
            "DB_PASSWORD=$(New-Secret)"
            "DB_APP_USER=rms_app"
            "DB_APP_PASSWORD=$(New-Secret)"
        )
        if ($shopPhone) { $settings += @("", "SHOP_PHONE=$($shopPhone.Trim())") }
        Write-Utf8 $envFile ($settings -join "`r`n")
        Set-PrivateAccess $envFile
    }
    $superPassword = (Get-Content $superFile -Raw).Trim()
    $dotenv = Read-DotEnv $envFile

    # pg_ctl leaves the server running in the background; do not wait on its children.
    $pgctl = Start-Process "$pgBin\pg_ctl.exe" -PassThru -WindowStyle Hidden -ArgumentList @(
        "start", "-w", "-t", "60", "-D", "`"$pgData`"", "-l", "`"$Target\setup-postgres.log`""
    )
    $pgctl.WaitForExit()
    try {
        Wait-Postgres
        $env:PGPASSWORD = $superPassword
        $haveDb = & "$pgBin\psql.exe" -U postgres -h localhost -p $DbPort -tAc "SELECT 1 FROM pg_database WHERE datname = 'rms'"
        if ($haveDb -ne "1") {
            Native "create_roles.sql" {
                & "$pgBin\psql.exe" -U postgres -h localhost -p $DbPort -q -v db_name=rms `
                    -v "owner_password=$($dotenv['DB_PASSWORD'])" -v "app_password=$($dotenv['DB_APP_PASSWORD'])" `
                    -f (Join-Path $app "scripts\db\create_roles.sql")
            }
        }
        Remove-Item Env:PGPASSWORD

        Push-Location $app
        try {
            Write-Host "  Creating tables ..."
            Native "migrate" { & $python manage.py migrate --noinput -v 0 }
            Native "ensure_fiscal_year" { & $python manage.py ensure_fiscal_year --next }
            Step "Products from the price lists"
            Native "load_price_lists" { & $python manage.py load_price_lists }
            Step "Accounts"
            Native "add_staff owner" { & $python manage.py add_staff $Owner --role Owner --skip-existing }
            Native "add_staff cashier" { & $python manage.py add_staff $Cashier --role Cashier --skip-existing }
            if ($Developer) {
                Native "add_staff developer" { & $python manage.py add_staff $Developer --role "Super Admin" --skip-existing }
            }
            Native "verify_integrity" { & $python manage.py verify_integrity }
        } finally {
            Pop-Location
        }
    } finally {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
        Native "Stopping PostgreSQL" { & "$pgBin\pg_ctl.exe" stop -w -m fast -D $pgData }
    }

    Write-Utf8 $launcherConfig (@{
        project_dir = "app"
        postgres_bin = "pgsql\bin"
        postgres_data = "pgdata"
        manage_postgres = $true
        host = "127.0.0.1"
        port = $AppPort
        fallback_port = 8765
        backup_dir = "backups"
        extra_backup_dirs = @()  # USB and cloud folders are added on the Backups page (D32)
        browser = ""
        kiosk_printing = $false
        keep_daily_days = 30
        keep_monthly_days = 730
        backup_every_hours = 2
        mobile_access = $true
    } | ConvertTo-Json)
}

# --- What the desktop shortcut opens ------------------------------------------

# The launcher runs from the code with the app's own Python (no console window),
# so there is no exe to build and nothing for antivirus to flag.
Write-Utf8 (Join-Path $Target "Retail Management.pyw") (@(
    "# Opens the Retail Management System. Written by scripts\install_production.ps1."
    "import os, runpy, sys"
    "here = os.path.dirname(os.path.abspath(__file__))"
    "os.environ['RMS_LAUNCHER_DIR'] = here  # rms_launcher.json, secrets and backups live here"
    "sys.path.insert(0, os.path.join(here, 'app'))"
    "runpy.run_path(os.path.join(here, 'app', 'launcher', 'rms_launcher.py'), run_name='__main__')"
) -join "`r`n")

$icon = Join-Path $Target "app.ico"
Push-Location $app
try {
    # Windows PowerShell turns a program's stderr into an error under "Stop"; the name is only for the icon.
    $ErrorActionPreference = "Continue"
    $shopName = (& $python -c "import os, django; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); django.setup(); from django.conf import settings; print(settings.BARCODES['SHOP_NAME'])" 2>$null) | Select-Object -Last 1
} finally {
    $ErrorActionPreference = "Stop"
    Pop-Location
}
Native "Making the icon" { & $python (Join-Path $app "scripts\make_icon.py") $icon "$shopName" }

# Double-click helper for the firewall rule that lets phones connect (D18).
Write-Utf8 (Join-Path $Target "Allow Phones (run once).cmd") (@(
    "@echo off"
    "rem Lets phones on the shop Wi-Fi open the system. Windows asks for administrator rights."
    "powershell -NoProfile -ExecutionPolicy Bypass -File `"%~dp0app\scripts\allow_mobile_firewall.ps1`""
) -join "`r`n")

if (-not $NoShortcut) {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($place in [Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs")) {  # desktop, Start menu
        $link = $shell.CreateShortcut((Join-Path $place "Retail Management.lnk"))
        $link.TargetPath = Join-Path $app ".venv\Scripts\pythonw.exe"
        $link.Arguments = "`"$(Join-Path $Target 'Retail Management.pyw')`""
        $link.WorkingDirectory = $Target
        $link.IconLocation = $icon
        $link.Description = "Open the shop system (closing it backs up and shuts down)"
        $link.Save()
    }
}

Step "Done"
if ($firstInstall) {
    Write-Host "Installed. Double-click 'Retail Management' on the desktop."
    Write-Host ""
    Write-Host "First sign-in, on this computer: type the username, leave the password EMPTY,"
    Write-Host "click Sign In, then choose a password. Usernames: $Owner (owner), $Cashier."
    Write-Host ""
    $answer = Read-Host "Let phones on the shop Wi-Fi use the system? Windows will ask for permission. (Y/n)"
    if ($answer -notmatch "^[nN]") {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $app "scripts\allow_mobile_firewall.ps1")
    } else {
        Write-Host "Later: double-click '$Target\Allow Phones (run once).cmd'."
    }
} else {
    Write-Host "Updated. Changes apply the next time the app opens."
}

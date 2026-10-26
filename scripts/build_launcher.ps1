# Builds launcher\dist\RetailManagement.exe and its settings file.
#
#   .\scripts\build_launcher.ps1 -PgBin C:\rms-dev\pgsql\bin -PgData C:\rms-dev\pgdata -DesktopShortcut
#
# The exe only starts things; Django runs from this project's .venv, so keep
# the exe inside launcher\dist (or set "project_dir" in rms_launcher.json).

param(
    [string] $PgBin = "C:\Program Files\PostgreSQL\18\bin",
    [string] $PgData = "C:\Program Files\PostgreSQL\18\data",
    [string] $BackupDir = "C:\rms-backups",
    [switch] $DesktopShortcut
)

$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\.."
$python = Join-Path $root ".venv\Scripts\python.exe"
$dist = Join-Path $root "launcher\dist"

# Native tools log progress to stderr; judge them by exit code, not by output.
$ErrorActionPreference = "Continue"
& $python -m pip install -q -r (Join-Path $root "requirements-build.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
& $python -m PyInstaller --noconfirm --clean --onefile --noconsole --name RetailManagement `
    --distpath $dist --workpath (Join-Path $root "build\launcher") --specpath (Join-Path $root "build") `
    (Join-Path $root "launcher\rms_launcher.py") 2>&1 | Out-File (Join-Path $root "build\pyinstaller.log") -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed, see build\pyinstaller.log" }
$ErrorActionPreference = "Stop"

$config = Join-Path $dist "rms_launcher.json"
if (-not (Test-Path $config)) {
    $settings = Get-Content (Join-Path $root "launcher\rms_launcher.example.json") -Raw | ConvertFrom-Json
    $settings.postgres_bin = $PgBin
    $settings.postgres_data = $PgData
    $settings.backup_dir = $BackupDir
    [System.IO.File]::WriteAllText($config, ($settings | ConvertTo-Json), (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Wrote $config"
} else {
    Write-Host "Kept existing $config"
}

if ($DesktopShortcut) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Retail Management.lnk"))
    $link.TargetPath = Join-Path $dist "RetailManagement.exe"
    $link.WorkingDirectory = $dist
    $link.Description = "Open the shop system (closing it backs up and shuts down)"
    $link.Save()
    Write-Host "Desktop shortcut created"
}

Write-Host "Built $(Join-Path $dist 'RetailManagement.exe')"

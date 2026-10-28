# DEVELOPMENT ONLY. Throws away the Docker dev database (compose.yaml) and builds a new
# one with demo data. Your own PostgreSQL install and production (C:\RMS) are not touched.
#
#   .\scripts\dev\reset_docker_db.ps1
#
# Needs Docker Desktop running and .env set up for Docker (README: Development database
# in Docker). Refuses any database not ending in "_dev". With DJANGO_SUPERUSER_PASSWORD
# set, the owner login is created without asking.

param([string] $OwnerUsername = "owner")

$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
$python = Join-Path $root ".venv\Scripts\python.exe"

# Native tools log progress to stderr; judge them by exit code, not by output.
function Native([string] $what, [scriptblock] $command) {
    $ErrorActionPreference = "Continue"
    & $command 2>&1 | ForEach-Object { "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" }
}

$dbName = (Select-String -Path (Join-Path $root ".env") -Pattern '^DB_NAME=(.*)$').Matches.Groups[1].Value.Trim()
if (-not $dbName.EndsWith("_dev")) { throw "Refusing to reset '$dbName': only *_dev databases." }

Push-Location $root
try {
    Native "docker compose down" { docker compose down --volumes }
    Native "docker compose up" { docker compose up -d --wait }
    Native "migrate" { & $python manage.py migrate -v 0 }
    if ($env:DJANGO_SUPERUSER_PASSWORD) {
        Native "createsuperuser" { & $python manage.py createsuperuser --noinput --username $OwnerUsername --email "$OwnerUsername@example.invalid" }
    } else {
        Write-Host "Create the owner login:"
        & $python manage.py createsuperuser --username $OwnerUsername --email "$OwnerUsername@example.invalid"
        if ($LASTEXITCODE -ne 0) { throw "createsuperuser failed" }
    }
    Native "ensure_fiscal_year" { & $python manage.py ensure_fiscal_year --next }
    Native "seed_demo_inventory" { & $python manage.py seed_demo_inventory }
    Native "seed_demo_sales" { & $python manage.py seed_demo_sales }
    Native "verify_integrity" { & $python manage.py verify_integrity }
} finally {
    Pop-Location
}

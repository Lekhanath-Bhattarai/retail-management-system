# DEVELOPMENT ONLY. Drops and rebuilds the dev database, then loads demo data.
# Ledger rows can never be deleted, so a clean start means a new database.
#
#   .\scripts\dev\reset_dev_db.ps1 -PgBin C:\rms-dev\pgsql\bin -SuperuserPasswordFile C:\rms-dev\superuser-password.txt
#
# Refuses to touch any database whose name does not end in "_dev".

param(
    [Parameter(Mandatory)] [string] $PgBin,
    [Parameter(Mandatory)] [string] $SuperuserPasswordFile,
    [string] $DbName = "rms_dev",
    [string] $OwnerUsername = "owner"
)

$ErrorActionPreference = "Stop"
if (-not $DbName.EndsWith("_dev")) { throw "Refusing to reset '$DbName': only *_dev databases." }

$root = Resolve-Path "$PSScriptRoot\..\.."
$python = Join-Path $root ".venv\Scripts\python.exe"
$psql = Join-Path $PgBin "psql.exe"

$env:PGPASSWORD = Get-Content $SuperuserPasswordFile
& $psql -U postgres -h localhost -q -v ON_ERROR_STOP=1 `
    -c "DROP DATABASE IF EXISTS $DbName WITH (FORCE);" `
    -c "CREATE DATABASE $DbName OWNER rms_owner ENCODING 'UTF8' TEMPLATE template0;"
& $psql -U postgres -h localhost -q -v ON_ERROR_STOP=1 -d $DbName `
    -c "REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT USAGE ON SCHEMA public TO rms_app;" `
    -c "ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rms_app;" `
    -c "ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO rms_app;"
Remove-Item Env:PGPASSWORD

Push-Location $root
try {
    & $python manage.py migrate -v 0
    Write-Host "Create the owner login:"
    & $python manage.py createsuperuser --username $OwnerUsername --email "$OwnerUsername@example.invalid"
    & $python manage.py ensure_fiscal_year --next
    & $python manage.py seed_demo_inventory
    & $python manage.py seed_demo_sales
    & $python manage.py verify_integrity
} finally {
    Pop-Location
}

#!/bin/bash
# Mac version of reset_dev_db.ps1. DEVELOPMENT ONLY. Drops and rebuilds the dev
# database, then loads demo data. Ledger rows can never be deleted, so a clean
# start means a new database.
#
#   ./scripts/dev/reset_dev_db.sh [db_name] [owner_username]
#
# Runs psql as the PostgreSQL superuser: PGUSER (Homebrew: your Mac username,
# the default), with PGPASSWORD if it needs one. Needs the rms_owner and rms_app
# roles (scripts/db/create_roles.sql). Refuses any database not ending in "_dev".

set -euo pipefail
db_name="${1:-rms_dev}"
owner_username="${2:-owner}"
case "$db_name" in
    *_dev) ;;
    *) echo "Refusing to reset '$db_name': only *_dev databases." >&2; exit 1 ;;
esac

root="$(cd "$(dirname "$0")/../.." && pwd)"
python="$root/.venv/bin/python"

psql -h localhost -d postgres -q -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS $db_name WITH (FORCE);" \
    -c "CREATE DATABASE $db_name OWNER rms_owner ENCODING 'UTF8' TEMPLATE template0;"
psql -h localhost -d "$db_name" -q -v ON_ERROR_STOP=1 \
    -c "REVOKE ALL ON SCHEMA public FROM PUBLIC; GRANT USAGE ON SCHEMA public TO rms_app;" \
    -c "ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rms_app;" \
    -c "ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO rms_app;"

cd "$root"
"$python" manage.py migrate -v 0
echo "Create the owner login:"
"$python" manage.py createsuperuser --username "$owner_username" --email "$owner_username@example.invalid"
"$python" manage.py ensure_fiscal_year --next
"$python" manage.py seed_demo_inventory
"$python" manage.py seed_demo_sales
"$python" manage.py verify_integrity

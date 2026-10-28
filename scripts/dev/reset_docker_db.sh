#!/bin/bash
# Mac version of reset_docker_db.ps1. DEVELOPMENT ONLY. Throws away the Docker dev
# database (compose.yaml) and builds a new one with demo data. Your own PostgreSQL
# install is not touched.
#
#   ./scripts/dev/reset_docker_db.sh [owner_username]
#
# Needs Docker Desktop running and .env set up for Docker (README: Development database
# in Docker). Refuses any database not ending in "_dev". With DJANGO_SUPERUSER_PASSWORD
# set, the owner login is created without asking.

set -euo pipefail
owner_username="${1:-owner}"

root="$(cd "$(dirname "$0")/../.." && pwd)"
python="$root/.venv/bin/python"

db_name="$(sed -n 's/^DB_NAME=//p' "$root/.env" | tr -d '\r' | head -n 1)"
case "$db_name" in
    *_dev) ;;
    *) echo "Refusing to reset '$db_name': only *_dev databases." >&2; exit 1 ;;
esac

cd "$root"
docker compose down --volumes
docker compose up -d --wait
"$python" manage.py migrate -v 0
if [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
    "$python" manage.py createsuperuser --noinput --username "$owner_username" --email "$owner_username@example.invalid"
else
    echo "Create the owner login:"
    "$python" manage.py createsuperuser --username "$owner_username" --email "$owner_username@example.invalid"
fi
"$python" manage.py ensure_fiscal_year --next
"$python" manage.py seed_demo_inventory
"$python" manage.py seed_demo_sales
"$python" manage.py verify_integrity

#!/bin/bash
# Runs once, when the Docker dev database is first created (compose.yaml): the same
# rms_owner / rms_app roles and database as a real install (scripts/db/create_roles.sql).

psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
    -v db_name="$RMS_DB_NAME" \
    -v owner_password="$RMS_OWNER_PASSWORD" \
    -v app_password="$RMS_APP_PASSWORD" \
    -f /rms/create_roles.sql

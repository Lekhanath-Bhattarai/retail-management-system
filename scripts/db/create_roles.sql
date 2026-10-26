-- One-time database setup. Run as the PostgreSQL superuser:
--
--   psql -U postgres -h localhost -v db_name=rms -v owner_password='...' -v app_password='...' -f scripts/db/create_roles.sql
--
-- rms_owner : owns every table and function; runs migrations only.
-- rms_app   : what the running Django app connects as. It cannot change or
--             delete ledger rows, cannot write current_stock, and cannot alter
--             or disable triggers, because it does not own the tables.
-- See D7 in PROJECT_NOTES.md.

\set ON_ERROR_STOP on

CREATE ROLE rms_owner LOGIN CREATEDB PASSWORD :'owner_password';
CREATE ROLE rms_app LOGIN PASSWORD :'app_password';

CREATE DATABASE :"db_name" OWNER rms_owner ENCODING 'UTF8' TEMPLATE template0;

\connect :"db_name"

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO rms_app;

-- Tables created later by migrations (run as rms_owner) are usable by rms_app.
-- Ledger tables are then narrowed by core_apply_app_privileges() in the
-- migrations, which revokes UPDATE/DELETE on them.
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rms_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO rms_app;

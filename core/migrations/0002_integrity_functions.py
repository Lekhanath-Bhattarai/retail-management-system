"""
Shared integrity machinery, implemented in plain PostgreSQL so it holds no
matter which program touches the database (Django, admin, psql, scripts).

- core_forbid_change(): trigger that makes a table append-only.
- core_row_hash() / core_chain_insert(): SHA-256 hash chain for ledger rows.
- core_verify_chain(): recomputes a chain and reports every broken row.
- core_audit_row(): writes before/after images of changed rows to core_auditlog.

Hashes are computed with timezone fixed to UTC so the JSON text of
timestamps is identical whenever and wherever a row is verified. Null keys
are stripped, so adding a nullable column later keeps old hashes valid.
"""

from django.db import migrations

FUNCTIONS_SQL = r"""
CREATE OR REPLACE FUNCTION core_forbid_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Table % is append-only: % is not allowed. Record a correcting entry instead.',
        TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'restrict_violation';
END
$$;

CREATE OR REPLACE FUNCTION core_row_hash(p_chain text, p_payload jsonb, p_prev text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT encode(sha256(convert_to(p_prev || '|' || p_chain || '|' || p_payload::text, 'UTF8')), 'hex')
$$;

-- BEFORE INSERT trigger. TG_ARGV[0] = chain name (stable forever, independent
-- of the table name); TG_ARGV[1] = timestamp column forced to now().
-- Must be the LAST before-trigger on the table (named zz_chain), so it hashes
-- the final row.
CREATE OR REPLACE FUNCTION core_chain_insert() RETURNS trigger
LANGUAGE plpgsql
SET timezone = 'UTC'
AS $$
DECLARE
    v_chain text := TG_ARGV[0];
    v_last_seq bigint;
    v_last_hash text;
BEGIN
    -- One writer per chain at a time; held until commit.
    PERFORM pg_advisory_xact_lock(hashtextextended('rms:chain:' || v_chain, 0));

    IF TG_NARGS > 1 THEN
        NEW := jsonb_populate_record(NEW, jsonb_build_object(TG_ARGV[1], now()));
    END IF;

    EXECUTE format('SELECT chain_seq, row_hash FROM %I.%I ORDER BY chain_seq DESC LIMIT 1',
                   TG_TABLE_SCHEMA, TG_TABLE_NAME)
        INTO v_last_seq, v_last_hash;

    IF v_last_seq IS NULL THEN
        NEW.chain_seq := 1;
        NEW.prev_hash := repeat('0', 64);
    ELSE
        NEW.chain_seq := v_last_seq + 1;
        NEW.prev_hash := v_last_hash;
    END IF;

    NEW.row_hash := core_row_hash(
        v_chain,
        jsonb_strip_nulls(to_jsonb(NEW) - 'prev_hash' - 'row_hash'),
        NEW.prev_hash
    );
    RETURN NEW;
END
$$;

-- Returns one row per problem found; no rows means the chain is intact.
CREATE OR REPLACE FUNCTION core_verify_chain(p_chain text, p_table regclass)
RETURNS TABLE (out_seq bigint, out_problem text)
LANGUAGE plpgsql STABLE
SET timezone = 'UTC'
AS $$
DECLARE
    r record;
    v_expected_seq bigint := 1;
    v_prev text := repeat('0', 64);
BEGIN
    FOR r IN EXECUTE format(
        'SELECT t.chain_seq AS seq, t.prev_hash AS prev, t.row_hash AS hash, to_jsonb(t) AS j
           FROM %s t ORDER BY t.chain_seq', p_table)
    LOOP
        IF r.seq <> v_expected_seq THEN
            out_seq := r.seq;
            out_problem := format('expected sequence %s but found %s: rows missing', v_expected_seq, r.seq);
            RETURN NEXT;
        END IF;
        IF r.prev <> v_prev THEN
            out_seq := r.seq;
            out_problem := 'link to previous row is broken';
            RETURN NEXT;
        END IF;
        IF core_row_hash(p_chain, jsonb_strip_nulls(r.j - 'prev_hash' - 'row_hash'), r.prev) <> r.hash THEN
            out_seq := r.seq;
            out_problem := 'row content does not match its hash: the row was modified';
            RETURN NEXT;
        END IF;
        v_prev := r.hash;
        v_expected_seq := r.seq + 1;
    END LOOP;
    RETURN;
END
$$;

-- AFTER INSERT/UPDATE/DELETE row trigger. TG_ARGV = column names whose
-- changes alone are not worth logging (e.g. updated_at, last_login).
-- SECURITY DEFINER: the app role cannot write core_auditlog directly.
CREATE OR REPLACE FUNCTION core_audit_row() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
SET timezone = 'UTC'
AS $$
DECLARE
    v_ignore text[] := coalesce(TG_ARGV::text[], ARRAY[]::text[]);
    v_old jsonb;
    v_new jsonb;
BEGIN
    IF TG_OP <> 'INSERT' THEN v_old := to_jsonb(OLD); END IF;
    IF TG_OP <> 'DELETE' THEN v_new := to_jsonb(NEW); END IF;

    IF TG_OP = 'UPDATE' AND (v_old - v_ignore) = (v_new - v_ignore) THEN
        RETURN NULL;
    END IF;

    -- Never copy password hashes into the log; record only that it changed.
    IF v_old ? 'password' OR v_new ? 'password' THEN
        IF TG_OP = 'UPDATE' AND v_old->>'password' IS DISTINCT FROM v_new->>'password' THEN
            v_new := jsonb_set(v_new, '{password}', '"(changed)"');
        ELSIF v_new IS NOT NULL THEN
            v_new := jsonb_set(v_new, '{password}', '"(hidden)"');
        END IF;
        IF v_old IS NOT NULL THEN
            v_old := jsonb_set(v_old, '{password}', '"(hidden)"');
        END IF;
    END IF;

    INSERT INTO core_auditlog (table_name, row_pk, action, old_data, new_data, app_user_id, db_user, txid)
    VALUES (
        TG_TABLE_NAME,
        coalesce(v_new->>'id', v_old->>'id', ''),
        left(TG_OP, 1),
        v_old,
        v_new,
        nullif(current_setting('rms.user_id', true), '')::bigint,
        session_user,
        txid_current()
    );
    RETURN NULL;
END
$$;

CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON core_auditlog
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER zz_chain BEFORE INSERT ON core_auditlog
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('audit_log', 'occurred_at');

CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON core_fiscalyear
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS a_append_only ON core_fiscalyear;
DROP TRIGGER IF EXISTS zz_chain ON core_auditlog;
DROP TRIGGER IF EXISTS a_append_only ON core_auditlog;
DROP FUNCTION IF EXISTS core_audit_row();
DROP FUNCTION IF EXISTS core_verify_chain(text, regclass);
DROP FUNCTION IF EXISTS core_chain_insert();
DROP FUNCTION IF EXISTS core_row_hash(text, jsonb, text);
DROP FUNCTION IF EXISTS core_forbid_change();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(FUNCTIONS_SQL, REVERSE_SQL),
    ]

"""
core_apply_app_privileges() now lets rms_app update every product column
except id, current_stock and created_at, read from the table itself, so a new
product column (such as barcode) needs no change here. Everything else is as
in 0003.
"""

from importlib import import_module

from django.db import migrations

PRIVILEGES_SQL = r"""
CREATE OR REPLACE FUNCTION core_apply_app_privileges(p_role text DEFAULT 'rms_app') RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_columns text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = p_role) THEN
        RETURN;
    END IF;

    -- Ledger and history tables: insert and read only.
    EXECUTE format(
        'REVOKE UPDATE, DELETE, TRUNCATE ON inventory_stockmovement, sales_sale, sales_salelineitem,
                sales_salevoid, sales_payment, core_auditlog, core_fiscalyear FROM %I', p_role);
    -- Written only by SECURITY DEFINER trigger functions.
    EXECUTE format('REVOKE INSERT ON core_auditlog FROM %I', p_role);
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON core_documentsequence FROM %I', p_role);
    -- Products: every column except id / current_stock / created_at.
    -- (Revoking the table privilege also revokes all column privileges.)
    EXECUTE format('REVOKE UPDATE ON inventory_product FROM %I', p_role);
    SELECT string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position) INTO v_columns
      FROM information_schema.columns
     WHERE table_schema = current_schema()
       AND table_name = 'inventory_product'
       AND column_name NOT IN ('id', 'current_stock', 'created_at');
    EXECUTE format('GRANT UPDATE (%s) ON inventory_product TO %I', v_columns, p_role);
END
$$;

SELECT core_apply_app_privileges();
"""

PREVIOUS_SQL = import_module("core.migrations.0003_audit_and_privileges").PRIVILEGES_SQL


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0003_audit_and_privileges"),
        ("inventory", "0004_product_barcode"),
    ]

    operations = [
        migrations.RunSQL(PRIVILEGES_SQL, PREVIOUS_SQL),
    ]

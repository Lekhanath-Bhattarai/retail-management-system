"""
1. Audit triggers on master data, users and permissions: every insert,
   change and delete is copied (old + new values, Django user, DB role,
   transaction id) into the hash-chained core_auditlog.

2. core_apply_app_privileges(): narrows what the runtime role (rms_app) may
   do. It runs here and again after every `migrate` (core/roles.py), so a
   manual GRANT cannot silently widen it. When a new ledger table is added,
   add it to this function in a new migration.
   Roles are created by scripts/db/create_roles.sql. When rms_app does not
   exist (e.g. a developer database) the function does nothing.
"""

from django.db import migrations

AUDITED_TABLES = [
    # (table, columns whose change alone is not logged)
    ("inventory_category", ["updated_at"]),
    ("inventory_product", ["current_stock", "updated_at"]),
    ("sales_customer", ["updated_at"]),
    ("core_fiscalyear", []),
    ("auth_user", ["last_login"]),
    ("auth_group", []),
    ("auth_user_groups", []),
    ("auth_group_permissions", []),
    ("auth_user_user_permissions", []),
]


def _audit_sql():
    statements = []
    for table, ignored in AUDITED_TABLES:
        args = ", ".join(f"'{col}'" for col in ignored)
        statements.append(
            f"CREATE TRIGGER zz_audit AFTER INSERT OR UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION core_audit_row({args});"
        )
    return "\n".join(statements)


def _audit_reverse_sql():
    return "\n".join(f"DROP TRIGGER IF EXISTS zz_audit ON {table};" for table, _ in AUDITED_TABLES)


PRIVILEGES_SQL = r"""
CREATE OR REPLACE FUNCTION core_apply_app_privileges(p_role text DEFAULT 'rms_app') RETURNS void
LANGUAGE plpgsql AS $$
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
    -- Products: every column except current_stock / created_at.
    EXECUTE format('REVOKE UPDATE ON inventory_product FROM %I', p_role);
    EXECUTE format(
        'GRANT UPDATE (name, sku, category_id, brand, model_number, description, unit, cost_price,
                       selling_price, reorder_threshold, is_active, updated_at) ON inventory_product TO %I',
        p_role);
END
$$;

SELECT core_apply_app_privileges();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_integrity_functions"),
        ("inventory", "0003_ledger_triggers"),
        ("sales", "0002_ledger_triggers"),
        ("auth", "0012_alter_user_first_name_max_length"),
    ]

    operations = [
        migrations.RunSQL(_audit_sql(), _audit_reverse_sql()),
        migrations.RunSQL(PRIVILEGES_SQL, "DROP FUNCTION IF EXISTS core_apply_app_privileges(text);"),
    ]

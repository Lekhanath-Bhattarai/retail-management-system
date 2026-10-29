"""
Returns and warranty replacements on a bill (D31).

- sales_salereturn / sales_salereturnline: append-only, hash-chained, numbered
  RET-<FY>-<6 digits> from a gapless per-fiscal-year counter.
- sales_sale_problems() now also checks a bill's returns: written in one
  transaction with their stock movements and refund, never more returned than
  sold, no returns on a voided bill, and the money rules on the bill total less
  what was returned.
- core_apply_app_privileges(): the two new tables are insert and read only.
"""

import django.db.models.deletion
from importlib import import_module
import django.db.models.functions.datetime
from django.conf import settings
from django.db import migrations, models

PREVIOUS_PROBLEMS_SQL = import_module("sales.migrations.0002_ledger_triggers").SQL
PREVIOUS_PRIVILEGES_SQL = import_module("core.migrations.0005_sku_history_privileges").PRIVILEGES_SQL

SQL = r"""
CREATE OR REPLACE FUNCTION sales_salereturn_assign_number() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_code text;
    v_start date;
    v_end date;
    v_today date := (now() AT TIME ZONE 'Asia/Kathmandu')::date;
    v_seq bigint;
BEGIN
    SELECT code, start_date, end_date INTO v_code, v_start, v_end
      FROM core_fiscalyear WHERE id = NEW.fiscal_year_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Fiscal year % does not exist.', NEW.fiscal_year_id USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF v_today < v_start OR v_today > v_end THEN
        RAISE EXCEPTION 'Today (%) is outside fiscal year % (% to %).', v_today, v_code, v_start, v_end
            USING ERRCODE = 'check_violation';
    END IF;

    INSERT INTO core_documentsequence (name, fiscal_year_id, last_value)
        VALUES ('return', NEW.fiscal_year_id, 0)
        ON CONFLICT (name, fiscal_year_id) DO NOTHING;
    UPDATE core_documentsequence SET last_value = last_value + 1
     WHERE name = 'return' AND fiscal_year_id = NEW.fiscal_year_id
     RETURNING last_value INTO v_seq;

    NEW.return_seq := v_seq;
    NEW.return_number := 'RET-' || v_code || '-' || lpad(v_seq::text, 6, '0');
    RETURN NEW;
END
$$;

CREATE TRIGGER a_assign_number BEFORE INSERT ON sales_salereturn
    FOR EACH ROW EXECUTE FUNCTION sales_salereturn_assign_number();

CREATE OR REPLACE FUNCTION sales_sale_problems(p_sale_id bigint) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
    s record;
    v_lines integer;
    v_line_sum numeric;
    v_count integer;
    v_paid numeric;
    v_returned numeric;
    v_net numeric;
    v_voided boolean;
    v_voided_at timestamptz;
BEGIN
    SELECT id, bill_number, subtotal, total_amount, payment_method_at_sale, created_at
      INTO s FROM sales_sale WHERE id = p_sale_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    -- A bill is written in one transaction. Every row in a transaction gets
    -- the same now() (forced by core_chain_insert), so rows added to an old
    -- bill later carry a different timestamp and are rejected.
    IF EXISTS (SELECT 1 FROM sales_salelineitem WHERE sale_id = p_sale_id AND created_at <> s.created_at)
       OR EXISTS (SELECT 1 FROM inventory_stockmovement
                   WHERE sale_id = p_sale_id AND movement_type = 'SALE' AND created_at <> s.created_at)
       OR EXISTS (SELECT 1 FROM sales_payment
                   WHERE sale_id = p_sale_id AND kind = 'SALE' AND received_at <> s.created_at) THEN
        RETURN format('bill %s has lines, stock or counter payment added after it was created', s.bill_number);
    END IF;
    SELECT voided_at INTO v_voided_at FROM sales_salevoid WHERE sale_id = p_sale_id;
    IF EXISTS (SELECT 1 FROM inventory_stockmovement
                WHERE sale_id = p_sale_id AND movement_type = 'REVERSAL'
                  AND created_at IS DISTINCT FROM v_voided_at)
       OR EXISTS (SELECT 1 FROM sales_payment
                   WHERE sale_id = p_sale_id AND kind = 'REFUND' AND received_at IS DISTINCT FROM v_voided_at) THEN
        RETURN format('bill %s has reversals or refunds not written together with its void', s.bill_number);
    END IF;
    -- Each return is written in one transaction with its lines, movements and refund (D31).
    IF EXISTS (SELECT 1 FROM sales_salereturnline rl
                 JOIN sales_salereturn r ON r.id = rl.sale_return_id
                 JOIN inventory_stockmovement m ON m.id = rl.stock_movement_id
                 LEFT JOIN inventory_stockmovement d ON d.id = rl.damage_movement_id
                WHERE r.sale_id = p_sale_id
                  AND (rl.created_at <> r.created_at OR m.created_at <> r.created_at
                       OR (d.id IS NOT NULL AND d.created_at <> r.created_at)))
       OR EXISTS (SELECT 1 FROM sales_payment p
                   WHERE p.sale_id = p_sale_id AND p.kind = 'RETURN'
                     AND NOT EXISTS (SELECT 1 FROM sales_salereturn r
                                      WHERE r.sale_id = p_sale_id AND r.created_at = p.received_at)) THEN
        RETURN format('bill %s has return rows not written together with their return', s.bill_number);
    END IF;

    SELECT count(*), coalesce(sum(line_total), 0) INTO v_lines, v_line_sum
      FROM sales_salelineitem WHERE sale_id = p_sale_id;
    IF v_lines = 0 THEN
        RETURN format('bill %s has no lines', s.bill_number);
    END IF;
    IF v_line_sum <> s.subtotal THEN
        RETURN format('bill %s subtotal %s differs from its lines (%s)', s.bill_number, s.subtotal, v_line_sum);
    END IF;

    -- Each line points to its own SALE movement for the same product and quantity.
    SELECT count(*) INTO v_count
      FROM sales_salelineitem l
      JOIN inventory_stockmovement m ON m.id = l.stock_movement_id
     WHERE l.sale_id = p_sale_id
       AND NOT (m.movement_type = 'SALE' AND m.sale_id = p_sale_id
                AND m.product_id = l.product_id AND m.quantity_change = -l.quantity);
    IF v_count > 0 THEN
        RETURN format('bill %s has %s line(s) whose stock movement does not match', s.bill_number, v_count);
    END IF;
    SELECT count(*) INTO v_count
      FROM inventory_stockmovement WHERE sale_id = p_sale_id AND movement_type = 'SALE';
    IF v_count <> v_lines THEN
        RETURN format('bill %s has %s sale movements for %s lines', s.bill_number, v_count, v_lines);
    END IF;

    -- Reversals: exactly the sold quantities if voided, none otherwise.
    v_voided := EXISTS (SELECT 1 FROM sales_salevoid WHERE sale_id = p_sale_id);
    SELECT count(*) INTO v_count FROM (
        SELECT product_id, sum(sold) AS sold, sum(reversed) AS reversed FROM (
            SELECT product_id, quantity AS sold, 0::numeric AS reversed
              FROM sales_salelineitem WHERE sale_id = p_sale_id
            UNION ALL
            SELECT product_id, 0::numeric, quantity_change
              FROM inventory_stockmovement WHERE sale_id = p_sale_id AND movement_type = 'REVERSAL'
        ) x GROUP BY product_id
    ) y
    WHERE (v_voided AND y.reversed <> y.sold) OR (NOT v_voided AND y.reversed <> 0);
    IF v_count > 0 THEN
        RETURN format('bill %s stock reversals do not match its void status', s.bill_number);
    END IF;

    -- Returns and replacements (D31).
    IF v_voided AND EXISTS (SELECT 1 FROM sales_salereturn WHERE sale_id = p_sale_id) THEN
        RETURN format('voided bill %s has returns or replacements', s.bill_number);
    END IF;
    IF EXISTS (SELECT 1 FROM sales_salereturn r WHERE r.sale_id = p_sale_id
                  AND NOT EXISTS (SELECT 1 FROM sales_salereturnline WHERE sale_return_id = r.id)) THEN
        RETURN format('bill %s has a return with no lines', s.bill_number);
    END IF;
    SELECT count(*) INTO v_count
      FROM sales_salereturnline rl
      JOIN sales_salereturn r ON r.id = rl.sale_return_id
      JOIN sales_salelineitem l ON l.id = rl.sale_line_id
      JOIN inventory_stockmovement m ON m.id = rl.stock_movement_id
      LEFT JOIN inventory_stockmovement d ON d.id = rl.damage_movement_id
     WHERE r.sale_id = p_sale_id
       AND NOT (
            l.sale_id = p_sale_id AND m.sale_id = p_sale_id AND m.product_id = l.product_id
            AND CASE r.kind
                WHEN 'RETURN' THEN
                    m.movement_type = 'SALE_RETURN' AND m.quantity_change = rl.quantity
                    AND rl.condition IN ('GOOD', 'DAMAGED')
                    AND (rl.condition = 'GOOD' OR (d.movement_type = 'DAMAGED' AND d.sale_id IS NULL
                         AND d.product_id = l.product_id AND d.quantity_change = -rl.quantity))
                WHEN 'REPLACEMENT' THEN
                    m.movement_type = 'REPLACEMENT' AND m.quantity_change = -rl.quantity
                    AND rl.condition IN ('CLAIM', 'WRITE_OFF') AND rl.amount = 0 AND rl.quantity <= l.quantity
                ELSE false END);
    IF v_count > 0 THEN
        RETURN format('bill %s has %s return line(s) whose line or stock movement does not match', s.bill_number, v_count);
    END IF;
    SELECT count(*) INTO v_count FROM inventory_stockmovement
     WHERE sale_id = p_sale_id AND movement_type IN ('SALE_RETURN', 'REPLACEMENT');
    IF v_count <> (SELECT count(*) FROM sales_salereturnline rl JOIN sales_salereturn r ON r.id = rl.sale_return_id
                    WHERE r.sale_id = p_sale_id) THEN
        RETURN format('bill %s has return or replacement stock movements without a return line', s.bill_number);
    END IF;
    SELECT count(*) INTO v_count FROM (
        SELECT l.id FROM sales_salelineitem l
          JOIN sales_salereturnline rl ON rl.sale_line_id = l.id
          JOIN sales_salereturn r ON r.id = rl.sale_return_id AND r.kind = 'RETURN'
         WHERE l.sale_id = p_sale_id
         GROUP BY l.id, l.quantity HAVING sum(rl.quantity) > l.quantity
    ) x;
    IF v_count > 0 THEN
        RETURN format('bill %s has more returned than sold on %s line(s)', s.bill_number, v_count);
    END IF;
    IF (SELECT coalesce(sum(refund_amount), 0) FROM sales_salereturn WHERE sale_id = p_sale_id)
       <> (SELECT coalesce(-sum(amount), 0) FROM sales_payment WHERE sale_id = p_sale_id AND kind = 'RETURN') THEN
        RETURN format('bill %s has return refunds that do not match its refund payments', s.bill_number);
    END IF;

    -- Money, on the bill total less what was returned.
    SELECT coalesce(sum(rl.amount), 0) INTO v_returned
      FROM sales_salereturnline rl JOIN sales_salereturn r ON r.id = rl.sale_return_id
     WHERE r.sale_id = p_sale_id;
    v_net := s.total_amount - v_returned;
    IF v_net < 0 THEN
        RETURN format('bill %s has returns (%s) worth more than the bill (%s)', s.bill_number, v_returned, s.total_amount);
    END IF;
    SELECT coalesce(sum(amount), 0) INTO v_paid FROM sales_payment WHERE sale_id = p_sale_id;
    IF v_paid < 0 OR v_paid > v_net THEN
        RETURN format('bill %s payments (%s) are outside 0..%s', s.bill_number, v_paid, v_net);
    END IF;
    IF v_voided AND v_paid <> 0 THEN
        RETURN format('voided bill %s still holds %s that was not refunded', s.bill_number, v_paid);
    END IF;
    IF s.payment_method_at_sale <> 'CREDIT' THEN
        IF NOT v_voided AND v_paid <> v_net THEN
            RETURN format('bill %s paid %s of %s', s.bill_number, v_paid, v_net);
        END IF;
        IF EXISTS (SELECT 1 FROM sales_payment WHERE sale_id = p_sale_id AND kind = 'SETTLEMENT') THEN
            RETURN format('bill %s is not a credit bill but has a settlement', s.bill_number);
        END IF;
    ELSE
        IF EXISTS (SELECT 1 FROM sales_payment WHERE sale_id = p_sale_id AND kind = 'SALE') THEN
            RETURN format('credit bill %s has a counter payment', s.bill_number);
        END IF;
    END IF;
    IF NOT v_voided AND EXISTS (SELECT 1 FROM sales_payment WHERE sale_id = p_sale_id AND kind = 'REFUND') THEN
        RETURN format('bill %s has a refund but is not voided', s.bill_number);
    END IF;

    RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION sales_check_sale_deferred() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    v_sale_id bigint;
    v_problem text;
BEGIN
    IF TG_TABLE_NAME = 'sales_sale' THEN
        v_sale_id := NEW.id;
    ELSIF TG_TABLE_NAME = 'sales_salereturnline' THEN
        SELECT sale_id INTO v_sale_id FROM sales_salereturn WHERE id = NEW.sale_return_id;
    ELSE
        v_sale_id := NEW.sale_id;
    END IF;
    IF v_sale_id IS NULL THEN
        RETURN NULL;
    END IF;
    v_problem := sales_sale_problems(v_sale_id);
    IF v_problem IS NOT NULL THEN
        RAISE EXCEPTION 'Sale integrity check failed: %', v_problem
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NULL;
END
$$;

CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_salereturn
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();
CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_salereturnline
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();

CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_salereturn
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_salereturnline
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();

CREATE TRIGGER zz_chain BEFORE INSERT ON sales_salereturn
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('sale_return', 'created_at');
CREATE TRIGGER zz_chain BEFORE INSERT ON sales_salereturnline
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('sale_return_line', 'created_at');
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS zz_chain ON sales_salereturnline;
DROP TRIGGER IF EXISTS zz_chain ON sales_salereturn;
DROP TRIGGER IF EXISTS a_append_only ON sales_salereturnline;
DROP TRIGGER IF EXISTS a_append_only ON sales_salereturn;
DROP TRIGGER IF EXISTS z_check_sale ON sales_salereturnline;
DROP TRIGGER IF EXISTS z_check_sale ON sales_salereturn;
DROP TRIGGER IF EXISTS a_assign_number ON sales_salereturn;
DROP FUNCTION IF EXISTS sales_salereturn_assign_number();
"""

PRIVILEGES_SQL = PREVIOUS_PRIVILEGES_SQL.replace(
    "sales_salevoid, sales_payment, core_auditlog, core_fiscalyear FROM %I",
    "sales_salevoid, sales_payment, sales_salereturn, sales_salereturnline, core_auditlog, core_fiscalyear FROM %I",
)
assert PRIVILEGES_SQL != PREVIOUS_PRIVILEGES_SQL

# Unapplying puts back the 0002 sales_sale_problems() and sales_check_sale_deferred().
_start = PREVIOUS_PROBLEMS_SQL.index("CREATE OR REPLACE FUNCTION sales_sale_problems")
_end = PREVIOUS_PROBLEMS_SQL.index("CREATE CONSTRAINT TRIGGER z_check_sale")
PREVIOUS_FUNCTIONS_SQL = PREVIOUS_PROBLEMS_SQL[_start:_end]


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0005_sku_history_privileges'),
        ('inventory', '0008_return_movements'),
        ('sales', '0004_flexible_lines'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='SaleReturn',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('chain_seq', models.BigIntegerField(db_default=0, editable=False, unique=True)),
                ('prev_hash', models.CharField(db_default='', editable=False, max_length=64)),
                ('row_hash', models.CharField(db_default='', editable=False, max_length=64)),
                ('return_seq', models.PositiveIntegerField(db_default=0, editable=False)),
                ('return_number', models.CharField(db_default='', editable=False, max_length=64, unique=True)),
                ('kind', models.CharField(choices=[('RETURN', 'Return'), ('REPLACEMENT', 'Warranty replacement')], max_length=12)),
                ('reason', models.CharField(max_length=255)),
                ('refund_amount', models.DecimalField(decimal_places=2, help_text="Money given back with this return. Less than the goods' value when a credit bill still owed it.", max_digits=12)),
                ('refund_method', models.CharField(blank=True, choices=[('CASH', 'Cash'), ('ESEWA', 'eSewa'), ('BANK', 'Bank Transfer / Card')], max_length=10)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now(), editable=False)),
            ],
            options={
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='SaleReturnLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('chain_seq', models.BigIntegerField(db_default=0, editable=False, unique=True)),
                ('prev_hash', models.CharField(db_default='', editable=False, max_length=64)),
                ('row_hash', models.CharField(db_default='', editable=False, max_length=64)),
                ('quantity', models.DecimalField(decimal_places=3, max_digits=12)),
                ('amount', models.DecimalField(decimal_places=2, help_text='Value of the goods returned (0 for a replacement).', max_digits=12)),
                ('condition', models.CharField(choices=[('GOOD', 'Good: back in stock'), ('DAMAGED', 'Damaged: written off'), ('CLAIM', 'Faulty: claim from supplier'), ('WRITE_OFF', 'Faulty: written off')], max_length=10)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now(), editable=False)),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.RemoveConstraint(
            model_name='payment',
            name='sales_payment_sign_matches_kind',
        ),
        migrations.AlterField(
            model_name='payment',
            name='kind',
            field=models.CharField(choices=[('SALE', 'Paid at counter'), ('SETTLEMENT', 'Credit settlement'), ('REFUND', 'Refund on void'), ('RETURN', 'Refund on return')], max_length=12),
        ),
        migrations.AddConstraint(
            model_name='payment',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('amount__lt', 0), ('kind__in', ['REFUND', 'RETURN'])), models.Q(models.Q(('kind__in', ['REFUND', 'RETURN']), _negated=True), ('amount__gt', 0)), _connector='OR'), name='sales_payment_sign_matches_kind_v2'),
        ),
        migrations.AddField(
            model_name='salereturn',
            name='fiscal_year',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sale_returns', to='core.fiscalyear'),
        ),
        migrations.AddField(
            model_name='salereturn',
            name='processed_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sale_returns', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='salereturn',
            name='sale',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='returns', to='sales.sale'),
        ),
        migrations.AddField(
            model_name='salereturnline',
            name='damage_movement',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='damaged_return_line', to='inventory.stockmovement'),
        ),
        migrations.AddField(
            model_name='salereturnline',
            name='sale_line',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='return_lines', to='sales.salelineitem'),
        ),
        migrations.AddField(
            model_name='salereturnline',
            name='sale_return',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='lines', to='sales.salereturn'),
        ),
        migrations.AddField(
            model_name='salereturnline',
            name='stock_movement',
            field=models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='return_line', to='inventory.stockmovement'),
        ),
        migrations.AddConstraint(
            model_name='salereturn',
            constraint=models.UniqueConstraint(fields=('fiscal_year', 'return_seq'), name='sales_return_fy_seq_uniq'),
        ),
        migrations.AddConstraint(
            model_name='salereturn',
            constraint=models.CheckConstraint(condition=models.Q(('reason__regex', '\\S')), name='sales_return_reason_required'),
        ),
        migrations.AddConstraint(
            model_name='salereturn',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('refund_amount', 0), ('refund_method', '')), models.Q(('kind', 'RETURN'), ('refund_amount__gt', 0), ('refund_method__in', ['CASH', 'ESEWA', 'BANK'])), _connector='OR'), name='sales_return_refund_valid'),
        ),
        migrations.AddConstraint(
            model_name='salereturnline',
            constraint=models.CheckConstraint(condition=models.Q(('quantity__gt', 0)), name='sales_return_line_qty_positive'),
        ),
        migrations.AddConstraint(
            model_name='salereturnline',
            constraint=models.CheckConstraint(condition=models.Q(('amount__gte', 0)), name='sales_return_line_amount_non_negative'),
        ),
        migrations.AddConstraint(
            model_name='salereturnline',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('condition', 'DAMAGED'), ('damage_movement__isnull', False)), models.Q(models.Q(('condition', 'DAMAGED'), _negated=True), ('damage_movement__isnull', True)), _connector='OR'), name='sales_return_line_damage_movement'),
        ),
        migrations.RunSQL(SQL, REVERSE_SQL),
        # Back to the 0002 version of sales_sale_problems / sales_check_sale_deferred.
        migrations.RunSQL(migrations.RunSQL.noop, PREVIOUS_FUNCTIONS_SQL),
        migrations.RunSQL(PRIVILEGES_SQL, PREVIOUS_PRIVILEGES_SQL),
    ]

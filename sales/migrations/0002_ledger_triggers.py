"""
Sales ledger rules enforced by PostgreSQL.

- Bill numbers are gapless per fiscal year: BILL-<FY>-<6 digits>, assigned
  by the database from core_documentsequence inside the insert transaction.
- A bill's date must fall inside its fiscal year (database clock, Nepal time).
- sales_sale_problems(id) states every rule a bill must satisfy; deferred
  constraint triggers run it before commit for every bill touched, and
  `manage.py verify_integrity` runs it for all bills.
- Sales, lines, voids and payments are append-only and hash-chained.
"""

from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION sales_sale_assign_number() RETURNS trigger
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
        VALUES ('sale', NEW.fiscal_year_id, 0)
        ON CONFLICT (name, fiscal_year_id) DO NOTHING;
    UPDATE core_documentsequence SET last_value = last_value + 1
     WHERE name = 'sale' AND fiscal_year_id = NEW.fiscal_year_id
     RETURNING last_value INTO v_seq;

    NEW.bill_seq := v_seq;
    NEW.bill_number := 'BILL-' || v_code || '-' || lpad(v_seq::text, 6, '0');
    RETURN NEW;
END
$$;

CREATE TRIGGER a_assign_number BEFORE INSERT ON sales_sale
    FOR EACH ROW EXECUTE FUNCTION sales_sale_assign_number();

-- Every rule a bill must satisfy. Returns NULL when the bill is consistent,
-- otherwise a description of the first problem found.
CREATE OR REPLACE FUNCTION sales_sale_problems(p_sale_id bigint) RETURNS text
LANGUAGE plpgsql STABLE AS $$
DECLARE
    s record;
    v_lines integer;
    v_line_sum numeric;
    v_count integer;
    v_paid numeric;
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

    -- Money.
    SELECT coalesce(sum(amount), 0) INTO v_paid FROM sales_payment WHERE sale_id = p_sale_id;
    IF v_paid < 0 OR v_paid > s.total_amount THEN
        RETURN format('bill %s payments (%s) are outside 0..%s', s.bill_number, v_paid, s.total_amount);
    END IF;
    IF v_voided AND v_paid <> 0 THEN
        RETURN format('voided bill %s still holds %s that was not refunded', s.bill_number, v_paid);
    END IF;
    IF s.payment_method_at_sale <> 'CREDIT' THEN
        IF NOT v_voided AND v_paid <> s.total_amount THEN
            RETURN format('bill %s paid %s of %s', s.bill_number, v_paid, s.total_amount);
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

CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_sale
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();
CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_salelineitem
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();
CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_salevoid
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();
CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON sales_payment
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION sales_check_sale_deferred();
CREATE CONSTRAINT TRIGGER z_check_sale AFTER INSERT ON inventory_stockmovement
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
    WHEN (NEW.sale_id IS NOT NULL) EXECUTE FUNCTION sales_check_sale_deferred();

CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_sale
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_salelineitem
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_salevoid
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON sales_payment
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();

CREATE TRIGGER zz_chain BEFORE INSERT ON sales_sale
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('sale', 'created_at');
CREATE TRIGGER zz_chain BEFORE INSERT ON sales_salelineitem
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('sale_line', 'created_at');
CREATE TRIGGER zz_chain BEFORE INSERT ON sales_salevoid
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('sale_void', 'voided_at');
CREATE TRIGGER zz_chain BEFORE INSERT ON sales_payment
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('payment', 'received_at');
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS zz_chain ON sales_payment;
DROP TRIGGER IF EXISTS zz_chain ON sales_salevoid;
DROP TRIGGER IF EXISTS zz_chain ON sales_salelineitem;
DROP TRIGGER IF EXISTS zz_chain ON sales_sale;
DROP TRIGGER IF EXISTS a_append_only ON sales_payment;
DROP TRIGGER IF EXISTS a_append_only ON sales_salevoid;
DROP TRIGGER IF EXISTS a_append_only ON sales_salelineitem;
DROP TRIGGER IF EXISTS a_append_only ON sales_sale;
DROP TRIGGER IF EXISTS z_check_sale ON inventory_stockmovement;
DROP TRIGGER IF EXISTS z_check_sale ON sales_payment;
DROP TRIGGER IF EXISTS z_check_sale ON sales_salevoid;
DROP TRIGGER IF EXISTS z_check_sale ON sales_salelineitem;
DROP TRIGGER IF EXISTS z_check_sale ON sales_sale;
DROP FUNCTION IF EXISTS sales_check_sale_deferred();
DROP FUNCTION IF EXISTS sales_sale_problems(bigint);
DROP TRIGGER IF EXISTS a_assign_number ON sales_sale;
DROP FUNCTION IF EXISTS sales_sale_assign_number();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("sales", "0001_initial"),
        ("inventory", "0003_ledger_triggers"),
        ("core", "0002_integrity_functions"),
    ]

    operations = [
        migrations.RunSQL(SQL, REVERSE_SQL),
    ]

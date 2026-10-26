"""
Stock ledger rules enforced by PostgreSQL.

- Every stock movement row computes its own previous/new quantity from the
  locked product row and updates Product.current_stock in the same statement.
- current_stock can change only through that trigger.
- New products start at zero; the unit is locked once stock history exists.
- Whole-number units reject fractional quantities.
- Movements are append-only and hash-chained.
"""

from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION inventory_product_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.current_stock <> 0 THEN
            RAISE EXCEPTION 'New products start with zero stock; record an Opening Stock movement instead.'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;

    IF NEW.current_stock IS DISTINCT FROM OLD.current_stock
       AND coalesce(current_setting('rms.stock_write', true), '') <> 'on' THEN
        RAISE EXCEPTION 'current_stock of product % can only change through a stock movement.', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;

    IF NEW.unit IS DISTINCT FROM OLD.unit
       AND EXISTS (SELECT 1 FROM inventory_stockmovement WHERE product_id = OLD.id) THEN
        RAISE EXCEPTION 'The unit of product % cannot change after it has stock history.', OLD.id
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

CREATE TRIGGER a_guard BEFORE INSERT OR UPDATE ON inventory_product
    FOR EACH ROW EXECUTE FUNCTION inventory_product_guard();

-- SECURITY DEFINER: the app role has no UPDATE privilege on current_stock;
-- only this function (owned by the migration role) may write it.
-- The fractional unit list must match Product.FRACTIONAL_UNITS.
CREATE OR REPLACE FUNCTION inventory_movement_apply() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_stock numeric;
    v_unit text;
    v_new numeric;
BEGIN
    SELECT current_stock, unit INTO v_stock, v_unit
      FROM inventory_product WHERE id = NEW.product_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Product % does not exist.', NEW.product_id USING ERRCODE = 'foreign_key_violation';
    END IF;

    IF v_unit NOT IN ('m', 'kg') AND NEW.quantity_change <> trunc(NEW.quantity_change) THEN
        RAISE EXCEPTION 'Product % is counted in whole %; got %.', NEW.product_id, v_unit, NEW.quantity_change
            USING ERRCODE = 'check_violation';
    END IF;

    v_new := v_stock + NEW.quantity_change;
    IF v_new < 0 THEN
        RAISE EXCEPTION 'Insufficient stock for product %: available %, change %.',
            NEW.product_id, v_stock, NEW.quantity_change
            USING ERRCODE = 'check_violation';
    END IF;

    NEW.previous_quantity := v_stock;
    NEW.new_quantity := v_new;

    PERFORM set_config('rms.stock_write', 'on', true);
    UPDATE inventory_product SET current_stock = v_new WHERE id = NEW.product_id;
    PERFORM set_config('rms.stock_write', 'off', true);
    RETURN NEW;
END
$$;

CREATE TRIGGER a_apply_stock BEFORE INSERT ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION inventory_movement_apply();
CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();
CREATE TRIGGER zz_chain BEFORE INSERT ON inventory_stockmovement
    FOR EACH ROW EXECUTE FUNCTION core_chain_insert('stock_movement', 'created_at');
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS zz_chain ON inventory_stockmovement;
DROP TRIGGER IF EXISTS a_append_only ON inventory_stockmovement;
DROP TRIGGER IF EXISTS a_apply_stock ON inventory_stockmovement;
DROP FUNCTION IF EXISTS inventory_movement_apply();
DROP TRIGGER IF EXISTS a_guard ON inventory_product;
DROP FUNCTION IF EXISTS inventory_product_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0002_initial"),
        ("core", "0002_integrity_functions"),
    ]

    operations = [
        migrations.RunSQL(SQL, REVERSE_SQL),
    ]

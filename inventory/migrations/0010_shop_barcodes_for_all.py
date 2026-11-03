"""
Every product has a barcode (D37, owner's request 2026-11-03).

- inventory_shop_barcode(id): the shop's own EAN-13 of a product, 20 + id in 10
  digits + check digit (GS1 20-29 is for in-store use, never on a maker's product).
  Same rule as inventory.services.shop_barcode().
- Products without a barcode get theirs now (audited like any product change);
  a code already in use somewhere is skipped, so this never fails.
- inventory_product_fixed_codes(): a barcode is still fixed once filled in, except
  the product's own shop barcode, which may be replaced once by the maker's barcode
  scanned from the box. The shop barcode then stays an old code of the product, so
  labels already printed keep scanning (D17).
"""

from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION inventory_shop_barcode(p_id bigint) RETURNS text
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    v_first12 text := '20' || lpad(p_id::text, 10, '0');
    v_sum int := 0;
BEGIN
    FOR i IN 1..12 LOOP
        v_sum := v_sum + substr(v_first12, i, 1)::int * CASE WHEN i % 2 = 0 THEN 3 ELSE 1 END;
    END LOOP;
    RETURN v_first12 || ((10 - v_sum % 10) % 10)::text;
END
$$;

CREATE OR REPLACE FUNCTION inventory_product_fixed_codes() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.sku IS DISTINCT FROM OLD.sku THEN
        RAISE EXCEPTION 'The SKU of product "%" is fixed (%); it cannot be changed.', OLD.name, OLD.sku
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.barcode <> '' AND NEW.barcode IS DISTINCT FROM OLD.barcode
       AND NOT (OLD.barcode = inventory_shop_barcode(OLD.id) AND NEW.barcode <> '') THEN
        RAISE EXCEPTION 'The barcode of product "%" is fixed (%); it cannot be changed.', OLD.name, OLD.barcode
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;

-- The shop barcode replaced by the maker's keeps finding the product (printed labels).
CREATE OR REPLACE FUNCTION inventory_product_shop_barcode_replaced() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
    INSERT INTO inventory_productoldcode (product_id, code, created_at)
    SELECT NEW.id, OLD.barcode, now()
     WHERE NOT EXISTS (SELECT 1 FROM inventory_productoldcode
                        WHERE removed_at IS NULL AND upper(code) = upper(OLD.barcode));
    RETURN NULL;
END
$$;

CREATE TRIGGER c_shop_barcode_replaced AFTER UPDATE OF barcode ON inventory_product
    FOR EACH ROW WHEN (OLD.barcode <> '' AND OLD.barcode IS DISTINCT FROM NEW.barcode)
    EXECUTE FUNCTION inventory_product_shop_barcode_replaced();

UPDATE inventory_product p
   SET barcode = inventory_shop_barcode(p.id)
 WHERE p.barcode = ''
   AND NOT EXISTS (SELECT 1 FROM inventory_product o
                    WHERE upper(o.sku) = inventory_shop_barcode(p.id) OR o.barcode = inventory_shop_barcode(p.id))
   AND NOT EXISTS (SELECT 1 FROM inventory_productoldcode c
                    WHERE c.removed_at IS NULL AND upper(c.code) = inventory_shop_barcode(p.id));
"""

PREVIOUS_FIXED_CODES = r"""
DROP TRIGGER IF EXISTS c_shop_barcode_replaced ON inventory_product;
DROP FUNCTION IF EXISTS inventory_product_shop_barcode_replaced();
CREATE OR REPLACE FUNCTION inventory_product_fixed_codes() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.sku IS DISTINCT FROM OLD.sku THEN
        RAISE EXCEPTION 'The SKU of product "%" is fixed (%); it cannot be changed.', OLD.name, OLD.sku
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.barcode <> '' AND NEW.barcode IS DISTINCT FROM OLD.barcode THEN
        RAISE EXCEPTION 'The barcode of product "%" is fixed (%); it cannot be changed.', OLD.name, OLD.barcode
            USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END
$$;
DROP FUNCTION IF EXISTS inventory_shop_barcode(bigint);
"""


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0009_label_barcode_permissions'),
    ]

    # The barcodes given stay when unapplied: a barcode is fixed once filled in (D28).
    operations = [
        migrations.RunSQL(SQL, PREVIOUS_FIXED_CODES),
    ]

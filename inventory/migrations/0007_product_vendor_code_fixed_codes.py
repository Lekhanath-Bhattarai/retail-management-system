"""
Fixed product codes and a vendor code (D28).

- inventory_product_fixed_codes(): a product's SKU never changes once saved, and its
  barcode never changes once filled in (an empty barcode may be filled in once).
  Enforced for every writer, also outside the app. The SKU log and old codes of
  D17 stay for changes made before this.
- Product.vendor_code: the supplier's own code, optional, not unique, searchable.
  core_apply_app_privileges() is run again so rms_app may update the new column.
"""

from django.db import migrations, models

SQL = r"""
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

CREATE TRIGGER a_fixed_codes BEFORE UPDATE OF sku, barcode ON inventory_product
    FOR EACH ROW EXECUTE FUNCTION inventory_product_fixed_codes();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS a_fixed_codes ON inventory_product;
DROP FUNCTION IF EXISTS inventory_product_fixed_codes();
"""


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0006_product_packs'),
        ('core', '0005_sku_history_privileges'),  # core_apply_app_privileges()
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='vendor_code',
            field=models.CharField(blank=True, default='', help_text="The supplier's own code for this item, found by search. Optional; may repeat.", max_length=64, verbose_name='Vendor code'),
        ),
        migrations.AlterField(
            model_name='product',
            name='barcode',
            field=models.CharField(blank=True, default='', help_text='Barcode printed on the product (EAN/UPC). Leave empty if none; labels then use the SKU. Fixed once filled in (D28).', max_length=64),
        ),
        migrations.AlterField(
            model_name='product',
            name='sku',
            field=models.CharField(help_text='Unique product code: a name part and a running number, e.g. RIJALCO-1012. Fixed once saved (D28).', max_length=64, unique=True, verbose_name='SKU / Product Code'),
        ),
        migrations.RunSQL(SQL, REVERSE_SQL),
        migrations.RunSQL("SELECT core_apply_app_privileges();", migrations.RunSQL.noop),
    ]

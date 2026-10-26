"""
Product codes (D17): one code, one product.

A product answers to its SKU, its barcode and its active old codes (former SKUs
still on printed labels). Enforced here, in the database:

- inventory_product_codes_check(): a SKU or barcode may not be another
  product's SKU, barcode or active old code (case-insensitive). Code changes are
  serialized with an advisory lock, so two counters cannot claim one code at once.
- inventory_product_sku_change(): when a SKU changes, log it in
  inventory_productskuhistory (append-only, with the Django user) and keep the
  old SKU as an active old code. Taking back one of its own old codes removes
  that old code.
- inventory_productoldcode: never deleted; the only change allowed is removing
  an active old code once (a manager frees the code). Audited.
- inventory_product_sku_seq: running number for SKUs made from the product name
  when none is typed (PHILIPS-1001); never hands out a number twice.
"""

import django.db.models.deletion
import django.db.models.functions.datetime
import django.db.models.functions.text
from django.conf import settings
from django.db import migrations, models

SQL = r"""
CREATE SEQUENCE inventory_product_sku_seq START 1001;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rms_app') THEN
        GRANT USAGE, SELECT ON SEQUENCE inventory_product_sku_seq TO rms_app;
    END IF;
END
$$;

CREATE OR REPLACE FUNCTION inventory_product_codes_check() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_code  text;
    v_owner text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('inventory_product_codes'));

    FOREACH v_code IN ARRAY ARRAY[NEW.sku, nullif(NEW.barcode, '')] LOOP
        CONTINUE WHEN v_code IS NULL;
        SELECT p.name INTO v_owner
          FROM inventory_product p
         WHERE p.id <> NEW.id
           AND (upper(p.sku) = upper(v_code) OR (p.barcode <> '' AND upper(p.barcode) = upper(v_code)))
         LIMIT 1;
        IF v_owner IS NULL THEN
            SELECT p.name INTO v_owner
              FROM inventory_productoldcode o JOIN inventory_product p ON p.id = o.product_id
             WHERE o.product_id <> NEW.id AND o.removed_at IS NULL AND upper(o.code) = upper(v_code)
             LIMIT 1;
        END IF;
        IF v_owner IS NOT NULL THEN
            RAISE EXCEPTION 'Code % already belongs to product "%".', v_code, v_owner
                USING ERRCODE = 'unique_violation';
        END IF;
    END LOOP;
    RETURN NEW;
END
$$;

CREATE TRIGGER b_codes BEFORE INSERT OR UPDATE OF sku, barcode ON inventory_product
    FOR EACH ROW EXECUTE FUNCTION inventory_product_codes_check();

-- SECURITY DEFINER: rms_app may not write these tables itself.
CREATE OR REPLACE FUNCTION inventory_product_sku_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    v_user bigint := nullif(current_setting('rms.user_id', true), '')::bigint;
BEGIN
    INSERT INTO inventory_productskuhistory (product_id, old_sku, new_sku, changed_at, changed_by_id)
    VALUES (NEW.id, OLD.sku, NEW.sku, now(), v_user);

    -- Took back one of its own old codes: it is the SKU again.
    UPDATE inventory_productoldcode SET removed_at = now(), removed_by_id = v_user
     WHERE product_id = NEW.id AND removed_at IS NULL AND upper(code) = upper(NEW.sku);

    -- The old SKU keeps finding this product (printed labels).
    INSERT INTO inventory_productoldcode (product_id, code, created_at)
    SELECT NEW.id, OLD.sku, now()
     WHERE NOT EXISTS (SELECT 1 FROM inventory_productoldcode
                        WHERE removed_at IS NULL AND upper(code) = upper(OLD.sku));
    RETURN NULL;
END
$$;

CREATE TRIGGER c_sku_change AFTER UPDATE OF sku ON inventory_product
    FOR EACH ROW WHEN (OLD.sku IS DISTINCT FROM NEW.sku)
    EXECUTE FUNCTION inventory_product_sku_change();

CREATE TRIGGER a_append_only BEFORE UPDATE OR DELETE ON inventory_productskuhistory
    FOR EACH ROW EXECUTE FUNCTION core_forbid_change();

CREATE OR REPLACE FUNCTION inventory_oldcode_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Old product codes are never deleted; remove them instead.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.removed_at IS NOT NULL OR NEW.removed_at IS NULL
       OR NEW.product_id <> OLD.product_id OR NEW.code <> OLD.code OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'An old product code can only be removed, and only once.'
            USING ERRCODE = 'restrict_violation';
    END IF;
    NEW.removed_at := now();
    RETURN NEW;
END
$$;

CREATE TRIGGER a_guard BEFORE UPDATE OR DELETE ON inventory_productoldcode
    FOR EACH ROW EXECUTE FUNCTION inventory_oldcode_guard();
CREATE TRIGGER zz_audit AFTER INSERT OR UPDATE OR DELETE ON inventory_productoldcode
    FOR EACH ROW EXECUTE FUNCTION core_audit_row();
"""

REVERSE_SQL = r"""
DROP TRIGGER IF EXISTS zz_audit ON inventory_productoldcode;
DROP TRIGGER IF EXISTS a_guard ON inventory_productoldcode;
DROP FUNCTION IF EXISTS inventory_oldcode_guard();
DROP TRIGGER IF EXISTS a_append_only ON inventory_productskuhistory;
DROP TRIGGER IF EXISTS c_sku_change ON inventory_product;
DROP FUNCTION IF EXISTS inventory_product_sku_change();
DROP TRIGGER IF EXISTS b_codes ON inventory_product;
DROP FUNCTION IF EXISTS inventory_product_codes_check();
DROP SEQUENCE IF EXISTS inventory_product_sku_seq;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0004_product_barcode'),
        ('core', '0003_audit_and_privileges'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ProductOldCode',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=64)),
                ('created_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now(), editable=False)),
                ('removed_at', models.DateTimeField(blank=True, null=True)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='old_codes', to='inventory.product')),
                ('removed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'old product code',
                'ordering': ['-created_at', '-id'],
                'constraints': [models.UniqueConstraint(django.db.models.functions.text.Upper('code'), condition=models.Q(('removed_at__isnull', True)), name='inv_oldcode_active_unique')],
            },
        ),
        migrations.CreateModel(
            name='ProductSkuHistory',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('old_sku', models.CharField(max_length=64)),
                ('new_sku', models.CharField(max_length=64)),
                ('changed_at', models.DateTimeField(db_default=django.db.models.functions.datetime.Now(), editable=False)),
                ('changed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='sku_history', to='inventory.product')),
            ],
            options={
                'verbose_name': 'SKU change',
                'ordering': ['-changed_at', '-id'],
                'indexes': [models.Index(django.db.models.functions.text.Upper('old_sku'), name='inv_skuhist_old_sku_idx')],
            },
        ),
        migrations.RunSQL(SQL, REVERSE_SQL),
    ]

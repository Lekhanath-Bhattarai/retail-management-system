"""
Every unit takes decimal quantities (D45): 2.5 box, 0.5 pcs, 1.25 roll, not only metres
and kilograms. inventory_movement_apply() loses only its whole-number check; stock still
moves through it alone and never below zero. Quantities keep 3 decimal places (D4).
"""

from importlib import import_module

from django.db import migrations

_previous = import_module("inventory.migrations.0003_ledger_triggers").SQL
_start = _previous.index("CREATE OR REPLACE FUNCTION inventory_movement_apply")
_end = _previous.index("CREATE TRIGGER a_apply_stock")
PREVIOUS_APPLY_SQL = _previous[_start:_end]

WHOLE_RULE = """    IF v_unit NOT IN ('m', 'kg') AND NEW.quantity_change <> trunc(NEW.quantity_change) THEN
        RAISE EXCEPTION 'Product % is counted in whole %; got %.', NEW.product_id, v_unit, NEW.quantity_change
            USING ERRCODE = 'check_violation';
    END IF;

"""
assert WHOLE_RULE in PREVIOUS_APPLY_SQL
APPLY_SQL = PREVIOUS_APPLY_SQL.replace(WHOLE_RULE, "")


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0012_code_labels"),
    ]

    operations = [
        migrations.RunSQL(APPLY_SQL, PREVIOUS_APPLY_SQL),
    ]

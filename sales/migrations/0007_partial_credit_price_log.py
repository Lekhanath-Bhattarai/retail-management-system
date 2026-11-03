"""
Part-paid udharo bills and the price-change log (D39, D40).

- A credit bill may now carry a counter payment (kind SALE) made with the bill:
  "bill 500, paid 300 now, 200 udharo". sales_sale_problems() still requires it
  to be written in the bill's own transaction and the bill's payments to stay
  within 0..total less returns; only the rule "credit bill has a counter
  payment" is dropped. Paid bills (cash, eSewa, bank) are unchanged.
- sales_salelineitem.price_changed_by: who typed a rate other than the normal
  price. Nullable with no default, so older rows keep their hash (D8).
- sales_countercartline.price_set_by: the same while the item waits in the cart.
"""

from importlib import import_module

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

_previous = import_module("sales.migrations.0005_sale_returns").SQL
_start = _previous.index("CREATE OR REPLACE FUNCTION sales_sale_problems")
_end = _previous.index("CREATE OR REPLACE FUNCTION sales_check_sale_deferred")
PREVIOUS_PROBLEMS_SQL = _previous[_start:_end]

CREDIT_RULE = """    ELSE
        IF EXISTS (SELECT 1 FROM sales_payment WHERE sale_id = p_sale_id AND kind = 'SALE') THEN
            RETURN format('credit bill %s has a counter payment', s.bill_number);
        END IF;
    END IF;"""
assert CREDIT_RULE in PREVIOUS_PROBLEMS_SQL
PROBLEMS_SQL = PREVIOUS_PROBLEMS_SQL.replace(
    CREDIT_RULE,
    "    END IF;\n    -- A credit bill may be part paid at the counter (D40): its SALE payment is checked above.",
)


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0006_customer_address'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='countercartline',
            name='price_set_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='salelineitem',
            name='price_changed_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.RunSQL(PROBLEMS_SQL, PREVIOUS_PROBLEMS_SQL),
    ]

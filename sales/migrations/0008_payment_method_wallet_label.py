"""
The ESEWA payment method is shown as "Wallet" (eSewa, Khalti, any phone wallet).
Labels only: the stored value stays ESEWA, so old bills and their hashes are unchanged.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0007_partial_credit_price_log'),
    ]

    operations = [
        migrations.AlterField(
            model_name='payment',
            name='method',
            field=models.CharField(choices=[('CASH', 'Cash'), ('ESEWA', 'Wallet'), ('BANK', 'Bank Transfer / Card')], max_length=10),
        ),
        migrations.AlterField(
            model_name='sale',
            name='payment_method_at_sale',
            field=models.CharField(choices=[('CASH', 'Cash'), ('ESEWA', 'Wallet'), ('BANK', 'Bank Transfer / Card'), ('CREDIT', 'Credit / Due')], default='CASH', help_text='How the bill was paid at the counter. Never changes; see payment_method.', max_length=20),
        ),
        migrations.AlterField(
            model_name='salereturn',
            name='refund_method',
            field=models.CharField(blank=True, choices=[('CASH', 'Cash'), ('ESEWA', 'Wallet'), ('BANK', 'Bank Transfer / Card')], max_length=10),
        ),
    ]

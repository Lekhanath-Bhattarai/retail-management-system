import random
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from inventory.models import Product, StockMovement
from inventory.services import record_movement
from sales import services
from sales.models import Sale

User = get_user_model()


class Command(BaseCommand):
    help = (
        "Seeds demo sales bills through the real checkout, void and settlement services. "
        "Bills cannot be backdated, so all demo bills are dated now."
    )

    def handle(self, *args, **options):
        products = list(Product.objects.filter(is_active=True))
        if not products:
            raise CommandError("No active products found! Run seed_demo_inventory first.")

        cashier = User.objects.filter(is_superuser=True).first()
        if cashier is None:
            raise CommandError("Create the owner account first: python manage.py createsuperuser")

        demo_scenarios = [
            ("Walk-in Customer", "", Sale.PaymentMethod.CASH, Decimal("0.00"), None),
            ("Ramesh Electricals & Wiring", "9841234511", Sale.PaymentMethod.ESEWA, Decimal("150.00"), None),
            ("Sita Ram Construction Pvt. Ltd.", "9851098765", Sale.PaymentMethod.CREDIT, Decimal("500.00"), None),
            ("Binod Plumbing & Sanitary", "9841556677", Sale.PaymentMethod.CASH, Decimal("0.00"), None),
            ("Himalayan Builders & Contractors", "9801122334", Sale.PaymentMethod.CREDIT, Decimal("1000.00"), "settle"),
            ("Prakash Shrestha", "9849001122", Sale.PaymentMethod.BANK, Decimal("200.00"), None),
            ("Walk-in Customer", "", Sale.PaymentMethod.CASH, Decimal("0.00"), "void"),
            ("Kathmandu Interior Studio", "9851223344", Sale.PaymentMethod.BANK, Decimal("350.00"), None),
            ("Anita Gurung", "9843998877", Sale.PaymentMethod.ESEWA, Decimal("0.00"), None),
        ]

        created = 0
        for name, phone, method, discount, follow_up in demo_scenarios:
            lines = []
            for product in random.sample(products, k=min(len(products), random.randint(1, 3))):
                product.refresh_from_db()
                if product.allows_fractional_quantity:
                    qty = Decimal(random.choice(["15.000", "25.500", "35.000"]))
                else:
                    qty = Decimal(random.randint(1, 5))
                if product.current_stock < qty:
                    record_movement(
                        product=product,
                        movement_type=StockMovement.MovementType.PURCHASE,
                        quantity_change=qty + Decimal("20"),
                        reason="Demo supplier restock",
                        reference="PO-DEMO",
                        performed_by=cashier,
                    )
                lines.append(services.CartLine(product_id=product.pk, quantity=qty))

            subtotal = sum(
                (Product.objects.get(pk=l.product_id).selling_price * l.quantity for l in lines), Decimal("0")
            )
            sale = services.checkout(
                cashier=cashier,
                lines=lines,
                checkout_token=uuid.uuid4(),
                payment_method=method,
                discount=min(discount, (subtotal / 10).quantize(Decimal("0.01"))),
                customer_name=name,
                customer_phone=phone,
                notes="Demo bill",
            )
            if follow_up == "void":
                services.void_sale(sale=sale, voided_by=cashier, reason="Demo: wrong item specification")
            elif follow_up == "settle":
                services.settle_credit(sale=sale, received_by=cashier, method=Sale.PaymentMethod.CASH)
            created += 1

        self.stdout.write(self.style.SUCCESS(f"Seeded {created} demo bills (one voided, one credit settled)."))

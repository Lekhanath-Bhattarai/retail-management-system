from datetime import timedelta
from decimal import Decimal
import random
import uuid

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from inventory.models import Product, StockMovement
from sales.models import Sale, SaleLineItem

User = get_user_model()


class Command(BaseCommand):
    help = "Seeds realistic demo sales bills across the last 30 days (including today) for reports and POS history."

    @transaction.atomic
    def handle(self, *args, **options):
        products = list(Product.objects.filter(is_active=True))
        if not products:
            self.stdout.write(
                self.style.ERROR("No active products found! Please add or seed products first.")
            )
            return

        cashier = User.objects.filter(is_superuser=True).first() or User.objects.first()
        now = timezone.now()

        demo_scenarios = [
            (0, "Walk-in Customer", "", Sale.PaymentMethod.CASH, Decimal("0.00"), False, "Counter cash sale"),
            (0, "Ramesh Electricals & Wiring", "9841234511", Sale.PaymentMethod.ESEWA, Decimal("150.00"), False, "eSewa QR payment verified"),
            (0, "Sita Ram Construction Pvt. Ltd.", "9851098765", Sale.PaymentMethod.CREDIT, Decimal("500.00"), False, "Site material — 15 days credit (Udharo)"),
            (1, "Binod Plumbing & Sanitary", "9841556677", Sale.PaymentMethod.CASH, Decimal("0.00"), False, ""),
            (2, "Walk-in Customer", "", Sale.PaymentMethod.ESEWA, Decimal("50.00"), False, ""),
            (3, "Himalayan Builders & Contractors", "9801122334", Sale.PaymentMethod.CREDIT, Decimal("1000.00"), False, "Approved by shop owner — Baluwatar site"),
            (5, "Prakash Shrestha", "9849001122", Sale.PaymentMethod.BANK, Decimal("200.00"), False, "Global IME Bank Fonepay transfer"),
            (7, "Walk-in Customer", "", Sale.PaymentMethod.CASH, Decimal("0.00"), True, "Customer entered wrong item specification — bill voided"),
            (9, "Kathmandu Interior Studio", "9851223344", Sale.PaymentMethod.BANK, Decimal("350.00"), False, "IPS transfer ref #883920"),
            (12, "Dipak Maharjan (Electrician)", "9841778899", Sale.PaymentMethod.CASH, Decimal("100.00"), False, ""),
            (15, "Everest Hardware Suppliers", "9803344556", Sale.PaymentMethod.CREDIT, Decimal("750.00"), False, "Monthly contractor account"),
            (19, "Anita Gurung", "9843998877", Sale.PaymentMethod.ESEWA, Decimal("0.00"), False, ""),
            (24, "Boudha Residency Project", "9851044556", Sale.PaymentMethod.BANK, Decimal("1200.00"), False, "Cheque / Bank deposit cleared"),
            (28, "Walk-in Customer", "", Sale.PaymentMethod.CASH, Decimal("0.00"), False, ""),
        ]

        created_count = 0

        for idx, (days_ago, cust_name, phone, pay_method, discount, voided, notes) in enumerate(demo_scenarios):
            sale_dt = now - timedelta(days=days_ago, hours=random.randint(1, 6), minutes=random.randint(5, 50))
            date_str = sale_dt.strftime("%Y%m%d")
            unique_suffix = uuid.uuid4().hex[:4].upper()
            bill_number = f"BILL-{date_str}-{unique_suffix}"

            selected_products = random.sample(products, k=min(len(products), random.randint(1, 3)))

            subtotal = Decimal("0.00")
            items_to_create = []

            for prod in selected_products:
                if prod.unit in ["m", "M", "METRE", "METER"]:
                    qty = Decimal(str(random.choice(["15.000", "25.500", "35.000", "50.000"])))
                else:
                    qty = Decimal(str(random.randint(1, 5)))

                prod.refresh_from_db()
                if prod.current_stock < qty:
                    restock_qty = qty + Decimal("20.000")
                    restock_mov = prod.record_stock_movement(
                        movement_type=StockMovement.MovementType.PURCHASE,
                        quantity_change=restock_qty,
                        reason="Automated supplier restock before demo sale",
                        reference=f"PO-DEMO-{idx+1:02d}",
                        performed_by=cashier,
                    )
                    StockMovement.objects.filter(pk=restock_mov.pk).update(
                        created_at=sale_dt - timedelta(hours=2)
                    )
                    prod.refresh_from_db()

                price = prod.selling_price
                line_total = (qty * price).quantize(Decimal("0.01"))
                subtotal += line_total

                items_to_create.append({
                    "product": prod,
                    "quantity": qty,
                    "selling_price": price,
                    "cost_price": prod.cost_price,
                    "line_total": line_total,
                })

            actual_discount = min(discount, subtotal)
            total_amount = subtotal - actual_discount

            sale = Sale.objects.create(
                bill_number=bill_number,
                cashier=cashier,
                customer_name=cust_name,
                customer_phone=phone,
                subtotal=subtotal,
                discount_amount=actual_discount,
                total_amount=total_amount,
                payment_method=pay_method,
                notes=notes,
                is_voided=False,
            )

            Sale.objects.filter(pk=sale.pk).update(created_at=sale_dt)

            for item in items_to_create:
                SaleLineItem.objects.create(
                    sale=sale,
                    product=item["product"],
                    quantity=item["quantity"],
                    unit_selling_price=item["selling_price"],
                    unit_cost_price=item["cost_price"],
                    line_total=item["line_total"],
                )

                sale_mov = item["product"].record_stock_movement(
                    movement_type=StockMovement.MovementType.SALE,
                    quantity_change=-item["quantity"],
                    reason=f"Counter Sale #{sale.bill_number}",
                    reference=sale.bill_number,
                    performed_by=cashier,
                )
                StockMovement.objects.filter(pk=sale_mov.pk).update(created_at=sale_dt)

                if voided:
                    void_dt = sale_dt + timedelta(minutes=20)
                    void_mov = item["product"].record_stock_movement(
                        movement_type=StockMovement.MovementType.RETURN,
                        quantity_change=item["quantity"],
                        reason=f"Voided Sale #{sale.bill_number}",
                        reference=sale.bill_number,
                        performed_by=cashier,
                    )
                    StockMovement.objects.filter(pk=void_mov.pk).update(created_at=void_dt)

            if voided:
                Sale.objects.filter(pk=sale.pk).update(is_voided=True)

            created_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully seeded {created_count} demo sales bills across Today and the last 30 days!"
            )
        )
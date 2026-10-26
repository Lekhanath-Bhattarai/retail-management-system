import threading
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from core.db import ledger_transaction
from core.integrity import verify_all
from core.models import FiscalYear
from core.testing import make_product, make_user, sell
from inventory.models import Product, StockMovement
from inventory.services import insert_movement

from . import services
from .models import Customer, Payment, Sale, SaleLineItem


class CheckoutTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.tv = make_product(stock="5", price="36500.00", cost="31500.00")
        self.cable = make_product(stock="100", unit=Product.Unit.METRE, price="55.00", cost="42.50")

    def test_cash_sale_records_everything(self):
        sale = services.checkout(
            cashier=self.cashier,
            lines=[services.CartLine(self.tv.pk, Decimal("1")), services.CartLine(self.cable.pk, Decimal("12.5"))],
            checkout_token=uuid.uuid4(),
            payment_method="CASH",
            discount="87.50",
        )
        fy = FiscalYear.objects.get(pk=sale.fiscal_year_id)
        self.assertEqual(sale.bill_number, f"BILL-{fy.code}-000001")
        self.assertEqual(sale.subtotal, Decimal("37187.50"))
        self.assertEqual(sale.total_amount, Decimal("37100.00"))
        self.assertEqual(sale.payment_method, "CASH")
        self.assertEqual(sale.amount_due, Decimal("0.00"))
        self.assertEqual(sale.payments.get().amount, Decimal("37100.00"))
        self.tv.refresh_from_db()
        self.cable.refresh_from_db()
        self.assertEqual(self.tv.current_stock, Decimal("4.000"))
        self.assertEqual(self.cable.current_stock, Decimal("87.500"))
        for line in sale.items.all():
            self.assertEqual(line.stock_movement.sale, sale)
            self.assertEqual(line.stock_movement.quantity_change, -line.quantity)

    def test_bill_numbers_are_sequential_and_skip_nothing_after_failures(self):
        first = sell(self.cashier, self.tv)
        with self.assertRaises(ValidationError):
            sell(self.cashier, self.tv, "99")  # insufficient stock
        with self.assertRaises(RuntimeError), ledger_transaction():
            Sale.objects.create(
                fiscal_year=first.fiscal_year, checkout_token=uuid.uuid4(), cashier=self.cashier,
                subtotal=Decimal("1"), total_amount=Decimal("1"),
            )
            raise RuntimeError("crash after the number was taken")
        second = sell(self.cashier, self.tv)
        self.assertEqual(second.bill_seq, first.bill_seq + 1)

    def test_price_and_cost_are_snapshotted(self):
        sale = sell(self.cashier, self.tv)
        self.tv.selling_price = Decimal("40000.00")
        self.tv.save()
        line = sale.items.get()
        self.assertEqual(line.unit_selling_price, Decimal("36500.00"))
        self.assertEqual(line.unit_cost_price, Decimal("31500.00"))

    def test_invalid_input_is_rejected_cleanly(self):
        cases = [
            {"payment_method": "BITCOIN"},
            {"discount": "abc"},
            {"discount": "-5"},
            {"discount": "40000"},  # more than subtotal
            {"payment_method": "CREDIT"},  # credit without phone
            {"payment_method": "CREDIT", "customer_phone": "12ab"},
        ]
        for kwargs in cases:
            with self.subTest(**kwargs), self.assertRaises(ValidationError):
                sell(self.cashier, self.tv, **kwargs)
        with self.assertRaises(ValidationError):
            sell(self.cashier, self.tv, "0.5")  # TVs are whole pieces
        self.assertFalse(Sale.objects.exists())

    def test_inactive_product_cannot_be_sold(self):
        self.tv.is_active = False
        self.tv.save()
        with self.assertRaises(ValidationError):
            sell(self.cashier, self.tv)

    def test_duplicate_token_creates_one_bill(self):
        token = uuid.uuid4()
        first = sell(self.cashier, self.tv, checkout_token=token)
        with self.assertRaises(services.DuplicateCheckout) as ctx:
            sell(self.cashier, self.tv, checkout_token=token)
        self.assertEqual(ctx.exception.sale, first)
        self.assertEqual(Sale.objects.count(), 1)

    def test_bills_cannot_be_changed(self):
        sale = sell(self.cashier, self.tv)
        for qs in (Sale.objects.filter(pk=sale.pk), SaleLineItem.objects.filter(sale=sale), sale.payments.all()):
            with self.assertRaises(IntegrityError), transaction.atomic():
                qs.update(id=F("id"))  # even a no-op UPDATE is refused
            with self.assertRaises(IntegrityError), transaction.atomic():
                qs.delete()

    def test_database_rejects_overpayment(self):
        sale = sell(self.cashier, self.tv)
        with self.assertRaises(IntegrityError), ledger_transaction():
            Payment.objects.create(sale=sale, kind="SALE", method="CASH", amount=Decimal("1"), received_by=self.cashier)


class CreditAndVoidTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.product = make_product(stock="10", price="500.00")

    def test_credit_sale_then_settlement(self):
        sale = sell(self.cashier, self.product, "2", payment_method="CREDIT",
                    customer_name="Sita Ram Construction", customer_phone="985-109-8765")
        self.assertEqual(sale.customer, Customer.objects.get(phone="9851098765"))
        self.assertEqual(sale.payment_method, "CREDIT")
        self.assertEqual(sale.amount_due, Decimal("1000.00"))
        self.assertFalse(sale.payments.exists())

        services.settle_credit(sale=sale, received_by=self.cashier, method="ESEWA", amount="400")
        self.assertEqual(sale.amount_due, Decimal("600.00"))
        self.assertEqual(sale.payment_method, "CREDIT")
        services.settle_credit(sale=sale, received_by=self.cashier, method="CASH")
        self.assertEqual(sale.amount_due, Decimal("0.00"))
        self.assertEqual(sale.payment_method, "CASH")
        self.assertEqual(Sale.objects.with_payment_status().get(pk=sale.pk).payment_method, "CASH")
        self.assertEqual(sale.payment_method_at_sale, "CREDIT")  # history kept
        with self.assertRaises(ValidationError):
            services.settle_credit(sale=sale, received_by=self.cashier, method="CASH")

    def test_settlement_cannot_exceed_due_or_apply_to_cash_bills(self):
        credit = sell(self.cashier, self.product, payment_method="CREDIT", customer_phone="9800000000")
        with self.assertRaises(ValidationError):
            services.settle_credit(sale=credit, received_by=self.cashier, method="CASH", amount="501")
        cash = sell(self.cashier, self.product)
        with self.assertRaises(ValidationError):
            services.settle_credit(sale=cash, received_by=self.cashier, method="CASH")

    def test_void_restores_stock_and_refunds(self):
        sale = sell(self.cashier, self.product, "3", payment_method="ESEWA")
        services.void_sale(sale=sale, voided_by=self.manager, reason="Wrong item")
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, Decimal("10.000"))
        self.assertTrue(sale.is_voided)
        reversal = sale.stock_movements.get(movement_type="REVERSAL")
        self.assertEqual(reversal.quantity_change, Decimal("3.000"))
        refund = sale.payments.get(kind="REFUND")
        self.assertEqual((refund.method, refund.amount), ("ESEWA", Decimal("-1500.00")))
        self.assertEqual(sale.amount_paid, Decimal("0.00"))
        with self.assertRaises(ValidationError):
            services.void_sale(sale=Sale.objects.get(pk=sale.pk), voided_by=self.manager)

    def test_partially_settled_credit_void_refunds_what_was_paid(self):
        sale = sell(self.cashier, self.product, "2", payment_method="CREDIT", customer_phone="9800000000")
        services.settle_credit(sale=sale, received_by=self.cashier, method="CASH", amount="300")
        services.void_sale(sale=sale, voided_by=self.manager)
        self.assertEqual(sale.payments.get(kind="REFUND").amount, Decimal("-300.00"))
        self.assertTrue(verify_all().ok)


class SalesViewTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.product = make_product(stock="10", price="250.00")

    def _fill_cart(self, qty="2"):
        return self.client.post(reverse("sales:pos_add_item", args=[self.product.pk]), {"quantity": qty})

    def test_state_changing_urls_refuse_get(self):
        self.client.force_login(self.cashier)
        self._fill_cart()
        for url in [
            reverse("sales:pos_checkout"),
            reverse("sales:pos_clear_cart"),
            reverse("sales:pos_add_item", args=[self.product.pk]),
            reverse("sales:pos_update_item", args=[self.product.pk]),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)
        self.assertFalse(Sale.objects.exists())

    def test_full_pos_flow(self):
        self.client.force_login(self.cashier)
        self._fill_cart("2")
        response = self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH", "discount_amount": "0"})
        sale = Sale.objects.get()
        self.assertRedirects(response, reverse("sales:sale_detail", args=[sale.pk]))
        self.assertEqual(sale.total_amount, Decimal("500.00"))
        self.assertEqual(self.client.get(reverse("sales:pos_counter")).context["cart_items"], [])

    def test_double_submit_creates_one_bill(self):
        self.client.force_login(self.cashier)
        self._fill_cart()
        session = self.client.session
        cart, token = session["pos_cart"], session["pos_cart_token"]
        self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH"})
        # Second request carries the same cart and token, as a double click would.
        session = self.client.session
        session["pos_cart"], session["pos_cart_token"] = cart, token
        session.save()
        response = self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH"}, follow=True)
        self.assertEqual(Sale.objects.count(), 1)
        self.assertContains(response, "already billed")

    def test_bad_quantity_shows_message_not_crash(self):
        self.client.force_login(self.cashier)
        response = self.client.post(
            reverse("sales:pos_add_item", args=[self.product.pk]), {"quantity": "abc"}, follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "must be a number")

    def test_cashier_cannot_void_manager_can(self):
        sale = sell(self.cashier, self.product)
        self.client.force_login(self.cashier)
        self.client.post(reverse("sales:sale_void", args=[sale.pk]))
        self.assertFalse(Sale.objects.voided().exists())
        self.client.force_login(self.manager)
        self.client.post(reverse("sales:sale_void", args=[sale.pk]))
        self.assertTrue(Sale.objects.voided().exists())

    def test_settle_button_disappears_after_settlement(self):
        sale = sell(self.cashier, self.product, payment_method="CREDIT", customer_phone="9800000000")
        self.client.force_login(self.cashier)
        url = reverse("sales:sale_detail", args=[sale.pk])
        self.assertContains(self.client.get(url), "Settle Credit Due")
        self.client.post(reverse("sales:sale_settle_credit", args=[sale.pk]), {"payment_method": "BANK"})
        self.assertNotContains(self.client.get(url), "Settle Credit Due")

    def test_list_filter_and_reports(self):
        sell(self.cashier, self.product, "1")
        credit = sell(self.cashier, self.product, "2", payment_method="CREDIT", customer_phone="9800000000")
        voided = sell(self.cashier, self.product, "1", payment_method="ESEWA")
        services.void_sale(sale=voided, voided_by=self.manager)
        self.client.force_login(self.manager)

        listing = self.client.get(reverse("sales:sale_list"), {"payment": "CREDIT"})
        self.assertEqual([s.pk for s in listing.context["page_obj"]], [credit.pk])

        report = self.client.get(reverse("sales:sales_report")).context
        self.assertEqual(report["today"]["revenue"], Decimal("750.00"))
        self.assertEqual(report["today"]["bill_count"], 2)
        summary = {row["code"]: row["total"] for row in report["payment_summary"]}
        self.assertEqual(summary["CASH"], Decimal("250.00"))
        self.assertEqual(summary["CREDIT"], Decimal("500.00"))
        self.assertEqual(summary["ESEWA"], Decimal("0.00"))

    def test_pages_render(self):
        sale = sell(self.cashier, self.product)
        self.client.force_login(make_user(superuser=True))
        for url in [
            reverse("sales:pos_counter"),
            reverse("sales:sale_list"),
            reverse("sales:sale_detail", args=[sale.pk]),
            reverse("sales:sales_report"),
            reverse("inventory:movement_list"),
            reverse("inventory:product_detail", args=[self.product.pk]),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class LateAdditionTests(TransactionTestCase):
    """Rows slipped into an old, committed bill in a later transaction."""

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.product = make_product(stock="5", price="100.00")
        self.sale = sell(self.cashier, self.product)  # committed

    def test_zero_price_line_added_later_is_rejected(self):
        with self.assertRaises(IntegrityError), ledger_transaction():
            product = Product.objects.select_for_update().get(pk=self.product.pk)
            movement = insert_movement(
                product=product, movement_type=StockMovement.MovementType.SALE, quantity_change=Decimal("-1"),
                reason="sneaky extra line", sale=self.sale,
            )
            SaleLineItem.objects.create(
                sale=self.sale, product=product, stock_movement=movement, quantity=Decimal("1"),
                unit_selling_price=Decimal("0"), unit_cost_price=Decimal("0"), line_total=Decimal("0"),
            )
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, Decimal("4.000"))

    def test_refund_added_after_void_is_rejected(self):
        services.void_sale(sale=self.sale, voided_by=make_user("Manager"))
        with self.assertRaises(IntegrityError), ledger_transaction():
            Payment.objects.create(sale=self.sale, kind="SALE", method="CASH", amount=Decimal("50"), received_by=self.cashier)
            Payment.objects.create(sale=self.sale, kind="REFUND", method="CASH", amount=Decimal("-50"), received_by=self.cashier)
        self.assertTrue(verify_all().ok, verify_all().problems)


class ConcurrencyTests(TransactionTestCase):
    """Two counters press checkout for the last unit at the same instant."""

    def test_last_unit_sold_once(self):
        cashier = make_user("Cashier")
        product = make_product(stock="1")
        barrier = threading.Barrier(2)
        results = []

        def counter():
            try:
                barrier.wait()
                results.append(sell(cashier, product))
            except (ValidationError, IntegrityError) as exc:
                results.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=counter) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        sales = [r for r in results if isinstance(r, Sale)]
        self.assertEqual(len(sales), 1, results)
        product.refresh_from_db()
        self.assertEqual(product.current_stock, Decimal("0.000"))
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_parallel_checkouts_get_distinct_gapless_numbers(self):
        cashier = make_user("Cashier")
        product = make_product(stock="50")
        barrier = threading.Barrier(5)
        errors = []

        def counter():
            try:
                barrier.wait()
                for _ in range(4):
                    sell(cashier, product)
            except Exception as exc:  # noqa: BLE001 - surface any failure in the assertion
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=counter) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        self.assertEqual(sorted(Sale.objects.values_list("bill_seq", flat=True)), list(range(1, 21)))
        product.refresh_from_db()
        self.assertEqual(product.current_stock, Decimal("30.000"))
        self.assertTrue(verify_all().ok, verify_all().problems)

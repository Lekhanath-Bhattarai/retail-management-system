import threading
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import F
from django.conf import settings
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.db import ledger_transaction
from core.integrity import verify_all
from core.models import AuditLog, FiscalYear
from core.testing import make_product, make_user, sell
from inventory.models import Product, StockMovement
from inventory.services import insert_movement, save_pack

from . import counter, customers, services
from .chalan import amount_in_words, bs_date
from .models import CounterCart, CounterCartLine, Customer, Payment, Sale, SaleLineItem, SaleReturn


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

    def test_cart_product_name_opens_product_page(self):
        self.client.force_login(self.cashier)
        self._fill_cart()
        page = self.client.get(reverse("sales:pos_counter")).content.decode()
        self.assertIn(f'href="{reverse("inventory:product_detail", args=[self.product.pk])}" target="_blank"', page)

    def test_state_changing_urls_refuse_get(self):
        self.client.force_login(self.cashier)
        self._fill_cart()
        for url in [
            reverse("sales:pos_checkout"),
            reverse("sales:pos_clear_cart"),
            reverse("sales:pos_add_item", args=[self.product.pk]),
            reverse("sales:pos_line_update", args=[CounterCartLine.objects.get().pk]),
            reverse("sales:pos_line_remove", args=[CounterCartLine.objects.get().pk]),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)
        self.assertFalse(Sale.objects.exists())

    def test_full_pos_flow(self):
        self.client.force_login(self.cashier)
        self._fill_cart("2")
        response = self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH", "discount_amount": "0"})
        sale = Sale.objects.get()
        self.assertRedirects(response, reverse("sales:sale_detail", args=[sale.pk]) + "?print=1")  # chalan prints at once
        self.assertEqual(sale.total_amount, Decimal("500.00"))
        self.assertEqual(self.client.get(reverse("sales:pos_counter")).context["cart_items"], [])

    def test_double_submit_creates_one_bill(self):
        self.client.force_login(self.cashier)
        self._fill_cart()
        self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH"})
        # The same Complete Sale pressed again (double click, or a second screen).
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
        self.assertContains(self.client.get(url), "Receive Payment")
        self.client.post(reverse("sales:sale_settle_credit", args=[sale.pk]), {"payment_method": "BANK"})
        self.assertNotContains(self.client.get(url), "Receive Payment")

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

    def test_bill_search_matches_every_word_including_products_sold(self):
        tee = make_product(stock="5", name="Rijalco Single Tee 110 mm")
        bill = sell(self.cashier, tee, "1", customer_name="Ram Shrestha", customer_phone="9800000001")
        sell(self.cashier, self.product, "1", customer_name="Ram Shrestha", customer_phone="9800000001")
        sell(self.cashier, tee, "1")
        self.client.force_login(self.manager)
        found = self.client.get(reverse("sales:sale_list"), {"q": "tee ram 110"}).context["page_obj"]
        self.assertEqual([s.pk for s in found], [bill.pk])
        self.assertEqual(found.paginator.count, 1)  # one row per bill, however many lines match

    def test_store_name_and_sales_history_in_top_bar(self):
        self.client.force_login(self.cashier)
        with override_settings(BARCODES={**settings.BARCODES, "SHOP_NAME": "Bishal Electronic"}, SHOP_ADDRESS="New Road"):
            page = self.client.get(reverse("inventory:dashboard"))
            self.assertContains(page, "<title>Dashboard — Bishal Electronic</title>", html=False)
            self.assertContains(page, f'href="{reverse("sales:sale_list")}"')
            bill = self.client.get(reverse("sales:sale_detail", args=[sell(self.cashier, self.product).pk]))
            self.assertContains(bill, "Bishal Electronic")
            self.assertContains(bill, "New Road")
        self.assertNotContains(page, "Retail Management System")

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


class CounterCartTests(TestCase):
    """One cart for the whole counter: the PC and phones work on the same items (D21)."""

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.phone_user = make_user("Cashier")
        self.product = make_product(stock="10", price="250.00", barcode="8901234567894")
        self.pc = self.client
        self.pc.force_login(self.cashier)
        self.phone = self.client_class()
        self.phone.force_login(self.phone_user)

    def test_phone_scan_shows_on_pc_and_pc_can_bill_it(self):
        response = self.phone.post(reverse("sales:pos_scan_live"), {"code": "8901234567894"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["total"], "250.00")
        self.pc.post(reverse("sales:pos_add_item", args=[self.product.pk]), {"quantity": "1"})
        items = self.pc.get(reverse("sales:pos_counter")).context["cart_items"]
        self.assertEqual([(i["product"], i["line"].quantity) for i in items], [(self.product, Decimal("2"))])

        self.pc.post(reverse("sales:pos_checkout"), {"payment_method": "CASH"})
        sale = Sale.objects.get()
        self.assertEqual((sale.total_amount, sale.cashier), (Decimal("500.00"), self.cashier))
        self.assertEqual(self.phone.get(reverse("sales:pos_counter")).context["cart_items"], [])

    def test_unknown_code_is_refused_and_nothing_added(self):
        response = self.phone.post(reverse("sales:pos_scan_live"), {"code": "0000000000000"})
        self.assertEqual(response.status_code, 404)
        self.assertIn("not in the system", response.json()["error"])
        self.assertFalse(CounterCartLine.objects.exists())

    def test_cart_panel_refreshes_only_when_changed(self):
        version = self.pc.get(reverse("sales:pos_counter")).context["cart_version"]
        self.assertEqual(self.pc.get(reverse("sales:pos_cart"), {"since": version}).status_code, 204)
        self.phone.post(reverse("sales:pos_scan_live"), {"code": "8901234567894"})
        response = self.pc.get(reverse("sales:pos_cart"), {"since": version})
        self.assertContains(response, self.product.name)
        self.assertContains(response, 'id="cart-panel"')

    def test_clear_and_remove_work_for_every_screen(self):
        self.phone.post(reverse("sales:pos_scan_live"), {"code": "8901234567894"})
        self.pc.post(reverse("sales:pos_line_remove", args=[CounterCartLine.objects.get().pk]))
        self.assertFalse(CounterCartLine.objects.exists())
        self.phone.post(reverse("sales:pos_scan_live"), {"code": "8901234567894"})
        token = CounterCart.objects.get().checkout_token
        self.pc.post(reverse("sales:pos_clear_cart"))
        self.assertFalse(CounterCartLine.objects.exists())
        self.assertNotEqual(CounterCart.objects.get().checkout_token, token)

    def test_turned_off_product_leaves_the_cart(self):
        counter.add(self.product, "1")
        Product.objects.filter(pk=self.product.pk).update(is_active=False)
        response = self.pc.get(reverse("sales:pos_counter"))
        self.assertEqual(response.context["cart_items"], [])
        self.assertFalse(CounterCartLine.objects.exists())

    def test_scanning_needs_login(self):
        self.client_class().post(reverse("sales:pos_scan_live"), {"code": "8901234567894"})
        self.assertFalse(CounterCartLine.objects.exists())


class CartAdjustmentTests(TestCase):
    """The cart is where a sale is adjusted: unit, quantity, rate, note (D23)."""

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.screws = make_product(stock="1000", price="2.00", cost="1.20", name="Wood Screw")
        self.wire = make_product(stock="500", unit=Product.Unit.METRE, price="42.00", cost="32.00", name="Copper Wire")
        self.box = save_pack(self.screws, name="box", contains="100", selling_price="180")
        self.client.force_login(self.cashier)

    def line(self):
        return CounterCartLine.objects.get()

    def edit(self, **fields):
        return self.client.post(reverse("sales:pos_line_update", args=[self.line().pk]), fields,
                                HTTP_X_REQUESTED_WITH="pos-counter")

    def pay(self, user=None, **extra):
        self.client.force_login(user or self.cashier)
        return self.client.post(reverse("sales:pos_checkout"), {"payment_method": "CASH", **extra})

    def test_search_only_lists_products_when_searched(self):
        self.assertEqual(list(self.client.get(reverse("sales:pos_counter")).context["products"]), [])
        found = self.client.get(reverse("sales:pos_counter"), {"q": "screw"}).context["products"]
        self.assertEqual(list(found), [self.screws])

    def test_matches_while_typing(self):
        make_product(stock="5", name="Red Copper Wire Roll", sku="WIRE-RED")
        found = self.client.get(reverse("sales:pos_search"), {"q": "copper red"}).json()["results"]
        self.assertEqual([p["name"] for p in found], ["Red Copper Wire Roll"])  # every word must match
        screws = self.client.get(reverse("sales:pos_search"), {"q": "screw"}).json()["results"]
        self.assertEqual(screws[0]["packs"], [{"id": self.box.pk, "name": "box", "contains": "100", "price": "180.00", "in_stock": True}])
        exact = self.client.get(reverse("sales:pos_search"), {"q": self.wire.sku}).json()["results"]
        self.assertEqual(exact[0]["id"], self.wire.pk)  # the exact code comes first
        self.assertEqual(self.client.get(reverse("sales:pos_search"), {"q": " "}).json()["results"], [])

    def test_pick_from_the_list_adds_and_returns_the_cart(self):
        response = self.client.post(reverse("sales:pos_add_item", args=[self.screws.pk]), {"quantity": "1", "pack": self.box.pk},
                                    HTTP_X_REQUESTED_WITH="pos-counter")
        self.assertContains(response, 'id="cart-panel"')
        self.assertEqual((self.line().unit_name, self.line().quantity), ("box", Decimal("1")))

    def test_sell_by_the_box_takes_the_box_size_out_of_stock(self):
        self.client.post(reverse("sales:pos_add_item", args=[self.screws.pk]), {"quantity": "2", "pack": self.box.pk})
        self.assertEqual((self.line().unit_name, self.line().unit_price), ("box", Decimal("180.00")))
        self.pay()
        item = SaleLineItem.objects.get()
        self.assertEqual((item.sold_unit, item.sold_quantity, item.sold_unit_price), ("box", Decimal("2"), Decimal("180.00")))
        self.assertEqual((item.quantity, item.line_total, item.list_price), (Decimal("200"), Decimal("360.00"), Decimal("180.00")))
        self.assertFalse(item.price_changed)  # the box's own price is its normal price
        self.screws.refresh_from_db()
        self.assertEqual(self.screws.current_stock, Decimal("800"))
        self.assertTrue(verify_all().ok)

    def test_other_unit_typed_at_the_counter(self):
        counter.add(self.wire, "1")
        self.edit(unit="other", unit_name="roll", unit_contains="90", quantity="1", price="")
        line = self.line()
        self.assertEqual((line.unit_name, line.unit_contains, line.unit_price), ("roll", Decimal("90"), Decimal("3780.00")))
        self.edit(unit="custom", quantity="1", price="3600")  # wholesale rate for a whole roll
        self.pay()
        item = SaleLineItem.objects.get()
        self.assertEqual((item.quantity, item.line_total, item.sold_unit_price), (Decimal("90"), Decimal("3600.00"), Decimal("3600.00")))
        self.assertEqual(item.list_price, Decimal("3780.00"))  # 90 m at the normal 42.00
        self.assertTrue(item.price_changed)

    def test_rate_and_note_are_billed_and_the_normal_price_is_kept(self):
        counter.add(self.wire, "10")
        self.edit(unit="", quantity="10", price="40", description="Red, cut in 2 pieces")
        self.edit(unit="", quantity="12", price="40", description="Red, cut in 2 pieces")  # qty edit keeps the rate
        self.assertEqual(self.line().unit_price, Decimal("40.00"))
        response = self.pay()
        item = SaleLineItem.objects.get()
        self.assertEqual((item.quantity, item.unit_selling_price, item.list_price), (Decimal("12"), Decimal("40.00"), Decimal("42.00")))
        self.assertEqual((item.description, item.sold_unit, item.line_total), ("Red, cut in 2 pieces", None, Decimal("480.00")))
        bill = self.client.get(response["Location"])
        self.assertContains(bill, "Red, cut in 2 pieces")
        self.assertNotContains(bill, "3,780.00")  # the bill shows the rate charged; the change is in the log (D39)
        self.client.force_login(self.manager)
        changed = self.client.get(reverse("sales:sales_report")).context["changed_prices"]
        self.assertEqual([(i.pk, i.difference) for i in changed], [(item.pk, Decimal("-24.00"))])

    def test_changing_the_unit_sets_its_normal_price(self):
        counter.add(self.screws, "1")
        self.edit(unit="", quantity="1", price="1.50")
        self.edit(unit=f"pack:{self.box.pk}", quantity="1", price="1.50")
        self.assertEqual((self.line().unit_name, self.line().unit_price), ("box", Decimal("180.00")))

    def test_below_cost_needs_a_manager(self):
        counter.add(self.wire, "1")
        response = self.edit(unit="", quantity="1", price="30")
        self.assertContains(response, "below the cost price")
        self.assertEqual(self.line().unit_price, Decimal("42.00"))  # refused, unchanged

        self.client.force_login(self.manager)
        self.edit(unit="", quantity="1", price="30")
        self.assertEqual(self.line().unit_price, Decimal("30.00"))
        self.pay(self.cashier)
        self.assertFalse(Sale.objects.exists())  # a cashier cannot bill the manager's low price
        self.pay(self.manager)
        self.assertEqual(SaleLineItem.objects.get().unit_selling_price, Decimal("30.00"))

    def test_box_price_that_does_not_divide_evenly(self):
        dozen = save_pack(self.screws, name="pack of 3", contains="3", selling_price="10")
        counter.add(self.screws, "1", dozen)
        self.pay()
        item = SaleLineItem.objects.get()
        self.assertEqual((item.quantity, item.line_total, item.unit_selling_price), (Decimal("3"), Decimal("10.00"), Decimal("3.33")))
        self.assertTrue(verify_all().ok)

    def test_the_same_product_in_two_units_is_two_lines(self):
        counter.add(self.screws, "1", self.box)
        counter.add(self.screws, "5")
        counter.add(self.screws, "5")
        self.assertEqual(
            sorted((l.unit_name, l.quantity) for l in CounterCartLine.objects.all()), [("", Decimal("10")), ("box", Decimal("1"))]
        )
        self.pay()
        self.screws.refresh_from_db()
        self.assertEqual(self.screws.current_stock, Decimal("890"))

    def test_every_unit_takes_decimals(self):
        counter.add(self.screws, "1")
        self.edit(unit="", quantity="1.5", price="2")
        self.assertEqual(CounterCartLine.objects.get().quantity, Decimal("1.5"))
        self.pay()
        self.screws.refresh_from_db()
        self.assertEqual(self.screws.current_stock, Decimal("998.5"))


class PackRulesTests(TestCase):
    def setUp(self):
        self.screws = make_product(stock="10", price="2.00", name="Wood Screw")

    def test_rules(self):
        for name, contains, message in [
            ("", "100", "Type the unit name"),
            ("pcs", "100", "already this product's own unit"),
            ("box", "0", "greater than zero"),
        ]:
            with self.subTest(name=name), self.assertRaisesMessage(ValidationError, message):
                save_pack(self.screws, name=name, contains=contains, selling_price="1")
        save_pack(self.screws, name="Box", contains="100", selling_price="180")
        with self.assertRaisesMessage(ValidationError, "already has a 'box'"):
            save_pack(self.screws, name="box", contains="50", selling_price="90")

    def test_manager_manages_units_on_the_product_page(self):
        self.client.force_login(make_user("Cashier"))
        self.client.post(reverse("inventory:pack_add", args=[self.screws.pk]), {"name": "box", "contains": "100", "selling_price": "180"})
        self.assertFalse(self.screws.packs.exists())
        self.client.force_login(make_user("Manager"))
        self.client.post(reverse("inventory:pack_add", args=[self.screws.pk]), {"name": "box", "contains": "100", "selling_price": "180"})
        pack = self.screws.packs.get()
        self.client.post(reverse("inventory:pack_edit", args=[self.screws.pk, pack.pk]), {"name": "box", "contains": "100", "selling_price": "175"})
        pack.refresh_from_db()
        self.assertEqual(pack.selling_price, Decimal("175.00"))
        self.client.post(reverse("inventory:pack_remove", args=[self.screws.pk, pack.pk]))
        pack.refresh_from_db()
        self.assertFalse(pack.is_active)
        self.assertTrue(AuditLog.objects.filter(table_name="inventory_productpack").exists())


class CounterCartConcurrencyTests(TransactionTestCase):
    def test_two_screens_adding_at_once_both_count(self):
        product = make_product(stock="50")
        barrier = threading.Barrier(2)

        def scan():
            try:
                barrier.wait()
                counter.add(Product.objects.get(pk=product.pk), "1")
            finally:
                connection.close()

        threads = [threading.Thread(target=scan) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(CounterCartLine.objects.get().quantity, Decimal("2"))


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


class CustomerAccountTests(TestCase):
    """A customer's bills, udharo and khata statement; one payment spread over bills."""

    PHONE = "9851098765"

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.product = make_product(stock="100", price="500.00")

    def credit(self, qty="1", **kwargs):
        return sell(self.cashier, self.product, qty, payment_method="CREDIT",
                    customer_name="Ram Hardware", customer_phone=self.PHONE, **kwargs)

    def customer(self):
        return customers.with_totals().get(phone=self.PHONE)

    def test_payment_goes_to_the_oldest_bills_first(self):
        first, second, third = self.credit("2"), self.credit("1"), self.credit("1")  # 1000, 500, 500
        services.settle_credit(sale=first, received_by=self.cashier, method="CASH", amount="200")
        payments = services.receive_customer_payment(
            customer=first.customer, received_by=self.cashier, method="ESEWA", amount="1100")
        self.assertEqual([(p.sale, p.amount) for p in payments],
                         [(first, Decimal("800.00")), (second, Decimal("300.00"))])
        self.assertEqual([s.amount_due for s in (first, second, third)],
                         [Decimal("0.00"), Decimal("200.00"), Decimal("500.00")])
        self.assertEqual(self.customer().due, Decimal("700.00"))
        self.assertTrue(verify_all().ok)

    def test_payment_cannot_be_more_than_the_total_due(self):
        sale = self.credit()
        sell(self.cashier, self.product, customer_phone=self.PHONE)  # cash: nothing due
        with self.assertRaisesRegex(ValidationError, "more than"):
            services.receive_customer_payment(customer=sale.customer, received_by=self.cashier,
                                              method="CASH", amount="500.01")
        services.receive_customer_payment(customer=sale.customer, received_by=self.cashier,
                                          method="CASH", amount="500")
        with self.assertRaisesRegex(ValidationError, "no udharo"):
            services.receive_customer_payment(customer=sale.customer, received_by=self.cashier,
                                              method="CASH", amount="1")
        self.assertFalse(Payment.objects.filter(amount=Decimal("0.01")).exists())

    def test_totals_leave_out_voided_bills(self):
        self.credit("2")
        sell(self.cashier, self.product, "1", customer_phone=self.PHONE)
        services.void_sale(sale=self.credit("4"), voided_by=self.manager, reason="Wrong customer")
        customer = self.customer()
        self.assertEqual((customer.bill_count, customer.billed, customer.paid, customer.due),
                         (2, Decimal("1500.00"), Decimal("500.00"), Decimal("1000.00")))

    def test_statement_dates_give_an_opening_balance(self):
        self.credit("2")
        later = self.credit("1")
        tomorrow = timezone.localdate() + timezone.timedelta(days=1)
        result = customers.statement(later.customer, start=tomorrow)
        self.assertEqual((result.opening, result.rows, result.closing), (Decimal("1500.00"), [], Decimal("1500.00")))
        result = customers.statement(later.customer, end=timezone.localdate())
        self.assertEqual((result.opening, len(result.rows), result.closing), (0, 2, Decimal("1500.00")))

    def test_customer_name_in_sales_history_opens_the_account(self):
        sale = self.credit()
        walk_in = sell(self.cashier, self.product)
        self.client.force_login(self.cashier)
        url = reverse("sales:customer_detail", args=[sale.customer_id])
        listing = self.client.get(reverse("sales:sale_list")).content.decode()
        self.assertEqual(listing.count(f'href="{url}"'), 1)  # the walk-in bill has no account
        self.assertIn(walk_in.customer_name, listing)
        page = self.client.get(url)
        self.assertContains(page, sale.bill_number)
        self.assertContains(page, "Receive Payment")
        self.assertContains(self.client.get(url, {"view": "statement"}), "Balance due")
        self.assertContains(self.client.get(reverse("sales:sale_detail", args=[sale.pk])), url)

    def test_customer_list_shows_who_owes_first(self):
        self.credit("3")
        sell(self.cashier, self.product, customer_name="Sita", customer_phone="9800000001")
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("sales:customer_list")).content.decode()
        self.assertLess(page.index("Ram Hardware"), page.index("Sita"))
        only_due = self.client.get(reverse("sales:customer_list"), {"due": "1"}).content.decode()
        self.assertNotIn("Sita", only_due)
        self.assertIn("1500.00", only_due)

    def test_receive_payment_from_the_page(self):
        sale = self.credit("2")
        self.client.force_login(self.cashier)
        response = self.client.post(reverse("sales:customer_receive_payment", args=[sale.customer_id]),
                                    {"amount": "600", "payment_method": "BANK"}, follow=True)
        self.assertContains(response, f"NPR 600.00 received from Ram Hardware, applied to {sale.bill_number}.")
        self.assertEqual(sale.amount_due, Decimal("400.00"))
        response = self.client.post(reverse("sales:customer_receive_payment", args=[sale.customer_id]),
                                    {"amount": "abc", "payment_method": "BANK"}, follow=True)
        self.assertContains(response, "must be a number")
        self.assertEqual(sale.amount_due, Decimal("400.00"))

    def test_pos_finds_the_customer_by_phone(self):
        self.credit()
        self.client.force_login(self.cashier)
        found = self.client.get(reverse("sales:pos_customer"), {"phone": "985-109-8765"}).json()
        self.assertEqual((found["found"], found["name"], found["due"]), (True, "Ram Hardware", "500.00"))
        for phone in ("9800000000", "abc", ""):
            self.assertEqual(self.client.get(reverse("sales:pos_customer"), {"phone": phone}).json(), {"found": False})

    def test_address_is_kept_on_the_bill_and_the_customer(self):
        walk_in = sell(self.cashier, self.product)
        self.assertIsNone(walk_in.customer_address)  # null, so the row hashes as before the column existed
        first = self.credit(customer_address="  Kadaghari-5,   Kathmandu ")
        self.assertEqual(first.customer_address, "Kadaghari-5, Kathmandu")
        self.assertEqual(self.customer().address, "Kadaghari-5, Kathmandu")
        self.credit()  # no address typed: the customer keeps theirs
        self.assertEqual(self.customer().address, "Kadaghari-5, Kathmandu")
        self.credit(customer_address="Force Park")  # moved: the latest one
        self.assertEqual(self.customer().address, "Force Park")
        self.client.force_login(self.cashier)
        found = self.client.get(reverse("sales:pos_customer"), {"phone": self.PHONE}).json()
        self.assertEqual(found["address"], "Force Park")
        self.assertEqual(first.__class__.objects.get(pk=first.pk).customer_address, "Kadaghari-5, Kathmandu")  # old bill unchanged


class CustomerStatementTests(TransactionTestCase):
    """Each step commits on its own, so every row has its own time, as in the shop."""

    PHONE = CustomerAccountTests.PHONE
    credit = CustomerAccountTests.credit
    customer = CustomerAccountTests.customer

    def setUp(self):
        self.cashier = self.manager = make_user(superuser=True)
        self.product = make_product(stock="100", price="500.00")

    def test_statement_runs_a_balance_and_shows_one_payment_once(self):
        first, second = self.credit("2"), self.credit("1")
        sell(self.cashier, self.product, "1", customer_phone=self.PHONE, payment_method="ESEWA")
        services.receive_customer_payment(customer=first.customer, received_by=self.cashier,
                                          method="CASH", amount="1200")
        voided = self.credit("1")
        services.settle_credit(sale=voided, received_by=self.cashier, method="CASH", amount="100")
        services.void_sale(sale=voided, voided_by=self.manager, reason="Returned")
        rows = customers.statement(first.customer).rows
        self.assertEqual(
            [(r.text, r.debit, r.credit, r.balance) for r in rows],
            [("Bill", Decimal("1000.00"), 0, Decimal("1000.00")),
             ("Bill", Decimal("500.00"), 0, Decimal("1500.00")),
             ("Bill", Decimal("500.00"), Decimal("500.00"), Decimal("1500.00")),
             ("Payment received", 0, Decimal("1200.00"), Decimal("300.00")),
             ("Bill", Decimal("500.00"), 0, Decimal("800.00")),
             ("Payment received", 0, Decimal("100.00"), Decimal("700.00")),
             ("Bill voided, NPR 100.00 refunded", Decimal("100.00"), Decimal("500.00"), Decimal("300.00"))],
        )
        self.assertEqual(rows[3].sales, [first, second])
        self.assertEqual(rows[-1].balance, self.customer().due)


class ReturnTests(TestCase):
    """Returns and warranty replacements on one line of a bill; the bill never changes (D31)."""

    def setUp(self):
        self.manager = make_user("Manager")
        self.tv = make_product(stock="5", price="36500.00", cost="31500.00", name="LED TV 43")
        self.microwave = make_product(stock="3", price="12000.00", cost="9500.00", name="Microwave 20 L")
        self.pipe = make_product(stock="50", price="300.00", cost="220.00", name="CPVC Pipe 1 inch")

    def bill(self, *pairs, **kwargs):
        kwargs.setdefault("payment_method", "CASH")
        return services.checkout(
            cashier=self.manager, checkout_token=uuid.uuid4(),
            lines=[services.CartLine(product.pk, Decimal(qty)) for product, qty in pairs], **kwargs,
        )

    def line(self, sale, product):
        return sale.items.get(product=product)

    def act(self, sale, kind, *lines, refund_method="", reason="Came back"):
        return services.process_return(
            sale=sale, kind=kind, reason=reason, processed_by=self.manager, refund_method=refund_method,
            lines=[services.ReturnLine(self.line(sale, product).pk, Decimal(qty), condition)
                   for product, qty, condition in lines],
        )

    def stock(self, product):
        product.refresh_from_db()
        return product.current_stock

    def test_warranty_replacement_touches_only_the_tv(self):
        sale = self.bill((self.tv, "1"), (self.microwave, "1"))
        replacement = self.act(sale, "REPLACEMENT", (self.tv, "1", "CLAIM"), reason="Screen faulty")
        fy = sale.fiscal_year.code
        self.assertEqual(replacement.return_number, f"RET-{fy}-000001")
        self.assertEqual((self.stock(self.tv), self.stock(self.microwave)), (Decimal("3.000"), Decimal("2.000")))
        self.assertEqual((replacement.refund_amount, sale.amount_due, sale.net_total),
                         (Decimal("0.00"), Decimal("0.00"), sale.total_amount))
        self.assertEqual(sale.stock_movements.get(movement_type="REPLACEMENT").quantity_change, Decimal("-1.000"))
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_good_pipes_come_back_in_stock_and_are_refunded(self):
        sale = self.bill((self.pipe, "10"), payment_method="ESEWA")
        sale_return = self.act(sale, "RETURN", (self.pipe, "3", "GOOD"), refund_method="ESEWA")
        self.assertEqual(self.stock(self.pipe), Decimal("43.000"))
        self.assertEqual(sale_return.refund_amount, Decimal("900.00"))
        self.assertEqual(sale.payments.get(kind="RETURN").amount, Decimal("-900.00"))
        self.assertEqual((sale.net_total, sale.amount_paid, sale.amount_due),
                         (Decimal("2100.00"), Decimal("2100.00"), Decimal("0.00")))
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_damaged_return_is_written_off_but_shown_in_the_ledger(self):
        sale = self.bill((self.pipe, "10"))
        self.act(sale, "RETURN", (self.pipe, "2", "DAMAGED"), refund_method="CASH")
        self.assertEqual(self.stock(self.pipe), Decimal("40.000"))
        types = list(self.pipe.stock_movements.order_by("chain_seq").values_list("movement_type", "quantity_change"))
        self.assertEqual(types[-2:], [("SALE_RETURN", Decimal("2.000")), ("DAMAGED", Decimal("-2.000"))])
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_refund_takes_off_the_share_of_the_discount_and_parts_add_up(self):
        sale = self.bill((self.pipe, "3"), (self.microwave, "1"), discount="1230")  # 900 + 12000 - 1230
        values = services.line_values(sale, sale.items.all())
        self.assertEqual(sum(values.values()), sale.total_amount)
        refunds = [self.act(sale, "RETURN", (self.pipe, "1", "GOOD"), refund_method="CASH").refund_amount
                   for _ in range(3)]
        self.assertEqual(sum(refunds), values[self.line(sale, self.pipe).pk])
        self.assertEqual(refunds[0], Decimal("271.40"))  # 300 less its share of the discount (9.53 %)
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_credit_bill_owes_less_and_refunds_only_what_was_paid_beyond(self):
        sale = self.bill((self.pipe, "10"), payment_method="CREDIT", customer_phone="9800000000")
        first = self.act(sale, "RETURN", (self.pipe, "2", "GOOD"))
        self.assertEqual((first.refund_amount, sale.amount_due), (Decimal("0.00"), Decimal("2400.00")))
        services.settle_credit(sale=sale, received_by=self.manager, method="CASH", amount="2000")
        with self.assertRaisesRegex(ValidationError, "refunded"):
            self.act(sale, "RETURN", (self.pipe, "3", "GOOD"))  # 900 back but only 400 still owed
        second = self.act(sale, "RETURN", (self.pipe, "3", "GOOD"), refund_method="CASH")
        self.assertEqual((second.refund_amount, sale.amount_due), (Decimal("500.00"), Decimal("0.00")))
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_boxes_are_returned_in_boxes(self):
        box = save_pack(self.pipe, name="bundle", contains="5", selling_price="1400")
        sale = services.checkout(
            cashier=self.manager, checkout_token=uuid.uuid4(), payment_method="CASH",
            lines=[services.CartLine(self.pipe.pk, Decimal("2"), unit_name="bundle", unit_contains=box.contains)],
        )
        sale_return = self.act(sale, "RETURN", (self.pipe, "1", "GOOD"), refund_method="CASH")
        self.assertEqual((sale_return.lines.get().quantity, sale_return.refund_amount), (Decimal("5.000"), Decimal("1400.00")))
        self.assertEqual(self.stock(self.pipe), Decimal("45.000"))

    def test_limits(self):
        sale = self.bill((self.pipe, "10"), (self.tv, "1"))
        self.act(sale, "RETURN", (self.pipe, "8", "GOOD"), refund_method="CASH")
        with self.assertRaisesRegex(ValidationError, "only 2"):
            self.act(sale, "RETURN", (self.pipe, "3", "GOOD"), refund_method="CASH")
        with self.assertRaisesRegex(ValidationError, "only 2"):
            self.act(sale, "REPLACEMENT", (self.pipe, "3", "CLAIM"))
        with self.assertRaisesRegex(ValidationError, "Choose what happens"):
            self.act(sale, "RETURN", (self.tv, "1", "CLAIM"), refund_method="CASH")
        with self.assertRaisesRegex(ValidationError, "Choose how"):
            self.act(sale, "RETURN", (self.tv, "1", "GOOD"))
        with self.assertRaisesRegex(ValidationError, "why"):
            self.act(sale, "RETURN", (self.tv, "1", "GOOD"), refund_method="CASH", reason=" ")
        with self.assertRaisesRegex(ValidationError, "cannot be voided"):
            services.void_sale(sale=sale, voided_by=self.manager)
        voided = self.bill((self.pipe, "1"))
        services.void_sale(sale=voided, voided_by=self.manager)
        with self.assertRaisesRegex(ValidationError, "voided"):
            self.act(voided, "RETURN", (self.pipe, "1", "GOOD"), refund_method="CASH")
        self.assertEqual(SaleReturn.objects.count(), 1)

    def test_replacement_needs_a_good_one_in_stock(self):
        sale = self.bill((self.tv, "5"))
        with self.assertRaisesRegex(ValidationError, "Insufficient stock"):
            self.act(sale, "REPLACEMENT", (self.tv, "1", "WRITE_OFF"))

    def test_database_refuses_a_return_without_its_refund_or_stock(self):
        sale = self.bill((self.pipe, "10"))
        with self.assertRaises(IntegrityError), ledger_transaction():
            SaleReturn.objects.create(fiscal_year=sale.fiscal_year, sale=sale, kind="RETURN", processed_by=self.manager,
                                      reason="forged", refund_amount=Decimal("300"), refund_method="CASH")
        sale_return = self.act(sale, "RETURN", (self.pipe, "1", "GOOD"), refund_method="CASH")
        with self.assertRaises(IntegrityError), transaction.atomic():
            SaleReturn.objects.filter(pk=sale_return.pk).update(reason="changed")


class ReturnScreenTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.tv = make_product(stock="5", price="36500.00", cost="31500.00", name="LED TV 43")
        self.pipe = make_product(stock="50", price="300.00", cost="220.00", name="CPVC Pipe 1 inch")
        self.sale = services.checkout(
            cashier=self.cashier, checkout_token=uuid.uuid4(), payment_method="CASH",
            lines=[services.CartLine(self.tv.pk, Decimal("1")), services.CartLine(self.pipe.pk, Decimal("10"))],
        )
        self.url = reverse("sales:sale_return", args=[self.sale.pk])

    def line(self, product):
        return self.sale.items.get(product=product).pk

    def test_only_managers_take_returns(self):
        self.client.force_login(self.cashier)
        self.assertNotContains(self.client.get(reverse("sales:sale_detail", args=[self.sale.pk])), self.url)
        self.client.post(self.url, {"kind": "RETURN", f"qty_{self.line(self.pipe)}": "1", "reason": "x"})
        self.assertFalse(SaleReturn.objects.exists())

    def test_pipes_returned_from_the_screen_and_slip_printed(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("sales:sale_detail", args=[self.sale.pk])), self.url)
        self.assertContains(self.client.get(self.url), "CPVC Pipe 1 inch")
        response = self.client.post(self.url, {
            "kind": "RETURN", "reason": "Extra pipes", "refund_method": "CASH",
            f"qty_{self.line(self.pipe)}": "3", f"condition_{self.line(self.pipe)}": "GOOD",
            f"qty_{self.line(self.tv)}": "", f"condition_{self.line(self.tv)}": "GOOD",
        }, follow=True)
        sale_return = SaleReturn.objects.get()
        self.assertRedirects(response, reverse("sales:return_detail", args=[sale_return.pk]) + "?print=1")
        self.assertContains(response, "Return Slip")
        self.assertContains(response, "Refunded by Cash")
        self.assertContains(response, self.sale.bill_number)
        detail = self.client.get(reverse("sales:sale_detail", args=[self.sale.pk]))
        self.assertContains(detail, sale_return.return_number)
        self.assertNotContains(detail, "Void Bill")

    def test_replacement_from_the_screen(self):
        self.client.force_login(self.manager)
        response = self.client.post(self.url, {
            "kind": "REPLACEMENT", "reason": "Screen faulty",
            f"qty_{self.line(self.tv)}": "1", f"condition_{self.line(self.tv)}": "CLAIM",
        }, follow=True)
        self.assertContains(response, "Warranty Replacement")
        self.assertContains(response, "Faulty: claim from supplier")
        self.tv.refresh_from_db()
        self.assertEqual(self.tv.current_stock, Decimal("3.000"))

    def test_a_mistake_keeps_what_was_typed(self):
        self.client.force_login(self.manager)
        response = self.client.post(self.url, {
            "kind": "RETURN", "reason": "Extra pipes",
            f"qty_{self.line(self.pipe)}": "11", f"condition_{self.line(self.pipe)}": "GOOD",
        })
        self.assertContains(response, "only 10")
        self.assertContains(response, 'value="11"')
        self.assertContains(response, 'value="Extra pipes"')
        self.assertFalse(SaleReturn.objects.exists())

    def test_return_shows_on_the_customer_statement_and_reports(self):
        sale = services.checkout(
            cashier=self.cashier, checkout_token=uuid.uuid4(), payment_method="CREDIT", customer_phone="9800000000",
            lines=[services.CartLine(self.pipe.pk, Decimal("10"))],
        )
        services.process_return(sale=sale, kind="RETURN", reason="Extra", processed_by=self.manager,
                                lines=[services.ReturnLine(sale.items.get().pk, "4", "GOOD")])
        rows = customers.statement(sale.customer).rows
        self.assertEqual([(r.debit, r.credit, r.balance) for r in rows][-1],
                         (Decimal("0.00"), Decimal("1200.00"), Decimal("1800.00")))
        self.assertEqual(customers.with_totals().get(pk=sale.customer_id).due, Decimal("1800.00"))
        self.client.force_login(self.manager)
        report = self.client.get(reverse("sales:sales_report")).context["today"]
        self.assertEqual(report["returned"], Decimal("1200.00"))
        self.assertEqual(report["revenue"], Decimal("36500.00") + Decimal("3000.00") + Decimal("1800.00"))
        self.assertEqual(report["cogs"], Decimal("31500.00") + Decimal("2200.00") + Decimal("1320.00"))


class ChalanTests(TestCase):
    """The printed chalani bill (D25): a delivery note and receipt, never a tax invoice."""

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.product = make_product(stock="10", price="250.00")

    def chalan(self, sale, **params):
        self.client.force_login(self.manager)
        return self.client.get(reverse("sales:sale_detail", args=[sale.pk]), params)

    def test_contents(self):
        sale = sell(
            self.cashier, self.product, "5", customer_name="Ram Shrestha",
            customer_phone="9800000001", customer_address="Kadaghari-5, Kathmandu",
        )
        with override_settings(SHOP_PAN="601234567"):
            page = self.chalan(sale).content.decode()
        self.assertIn("चलानी बिल", page)
        self.assertIn("This is not a tax invoice", page)
        self.assertNotIn("Tax Invoice", page)  # Rule 17: only a tax invoice may say so
        self.assertNotIn("VAT 13", page)
        self.assertNotIn("601234567", page)  # owner asked: no shop PAN/VAT number on the chalan (D34)
        self.assertNotIn(self.cashier.username, page.split('<section class="ch-copy')[1])  # "Printed by" the shop
        self.assertIn("Kadaghari-5, Kathmandu", page)
        self.assertIn(sale.bill_number, page)
        self.assertIn(bs_date(timezone.localtime(sale.created_at).date()), page)
        self.assertIn("Rupees One Thousand Two Hundred Fifty Only", page)
        self.assertIn("within 7 days with this bill (sealed goods within 15 days", page)  # Consumer Protection Act s.14
        self.assertEqual(page.count('<section class="ch-copy'), 2)
        self.assertIn("Customer Copy", page)
        self.assertIn("Shop Copy", page)

    def test_prints_only_when_asked(self):
        sale = sell(self.cashier, self.product)
        self.assertNotContains(self.chalan(sale), "chalan-print.js")
        self.assertContains(self.chalan(sale, print="1"), "chalan-print.js")

    def test_paper_choice_a4_or_receipt_printer(self):
        """A4 (two copies) or one receipt on an 80/58 mm roll (D46); the computer remembers the choice."""
        sale = sell(self.cashier, self.product)
        page = self.chalan(sale).content.decode()
        self.assertIn("bill-paper.js", page)
        self.assertLess(page.index("bill-paper.js"), page.index("data-bill-paper"))  # before any print starts
        self.assertIn('data-default="a4"', page)
        for value in ("a4", "80", "58"):
            self.assertIn(f'<option value="{value}">', page)
        with override_settings(BILL_PAPER="80"):
            self.assertContains(self.chalan(sale), 'data-default="80"')
        # A receipt prints one copy per press: customer copy, then the shop copy on its own.
        self.assertIn('data-print-copy="customer"', page)
        self.assertIn('data-print-copy="shop"', page)

    def test_signature_line_only_on_udharo(self):
        cash = self.chalan(sell(self.cashier, self.product)).content.decode()
        self.assertNotIn("Signature", cash)
        credit = sell(self.cashier, self.product, payment_method="CREDIT", customer_phone="9800000002")
        page = self.chalan(credit).content.decode()
        self.assertIn("Customer's Signature", page)
        self.assertNotIn("Authorised Signature", page)

    def test_credit_shows_amount_due_and_void_is_marked(self):
        credit = sell(self.cashier, self.product, "2", payment_method="CREDIT", customer_phone="9800000000")
        self.assertContains(self.chalan(credit), "Due on this bill")
        services.void_sale(sale=credit, voided_by=self.manager)
        page = self.chalan(credit)
        self.assertContains(page, '<div class="ch-void-mark" aria-hidden="true">VOID</div>', html=False)
        self.assertNotContains(page, "Due on this bill")

    def test_amount_in_words_uses_lakh_and_crore(self):
        self.assertEqual(amount_in_words(Decimal("0")), "Rupees Zero Only")
        self.assertEqual(amount_in_words(Decimal("1250.50")), "Rupees One Thousand Two Hundred Fifty and Fifty Paisa Only")
        self.assertEqual(
            amount_in_words(Decimal("1234567.05")),
            "Rupees Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven and Five Paisa Only",
        )
        self.assertEqual(amount_in_words(Decimal("10000000")), "Rupees One Crore Only")

    def test_bs_date(self):
        import datetime
        self.assertEqual(bs_date(datetime.date(2026, 7, 17)), "2083-04-01")  # 1 Shrawan: fiscal year start

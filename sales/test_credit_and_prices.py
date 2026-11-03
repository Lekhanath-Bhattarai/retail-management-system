"""Part-paid udharo bills (D40) and the price-change log (D39)."""

import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from core.db import ledger_transaction
from core.integrity import verify_all
from core.testing import make_product, make_user, sell

from . import counter, customers, services
from .models import CounterCartLine, Payment, Sale

PHONE = "9841000001"


def credit(cashier, product, qty="1", paid_now="", method="CASH", **kwargs):
    return sell(cashier, product, qty, payment_method="CREDIT", customer_name="Ram Hardware",
                customer_phone=PHONE, paid_now=paid_now, paid_now_method=method, **kwargs)


class PartPaidCreditTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.pipe = make_product(stock="50", price="500.00", cost="400.00")

    def test_part_paid_at_the_counter_leaves_the_rest_due(self):
        sale = credit(self.cashier, self.pipe, paid_now="300")
        self.assertEqual(sale.payment_method_at_sale, "CREDIT")
        payment = sale.payments.get()
        self.assertEqual((payment.kind, payment.method, payment.amount), ("SALE", "CASH", Decimal("300.00")))
        self.assertEqual(sale.amount_paid, Decimal("300.00"))
        self.assertEqual(sale.amount_due, Decimal("200.00"))
        self.assertEqual(sale.payment_method, "CREDIT")
        self.assertEqual(customers.with_totals().get(phone=PHONE).due, Decimal("200.00"))
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_khata_shows_the_bill_and_what_was_paid_on_one_line(self):
        sale = credit(self.cashier, self.pipe, paid_now="300", method="ESEWA")
        rows = customers.statement(sale.customer).rows
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].debit, rows[0].credit, rows[0].balance, rows[0].method),
                         (Decimal("500.00"), Decimal("300.00"), Decimal("200.00"), "Wallet"))

    def test_nothing_paid_now_is_plain_udharo(self):
        sale = credit(self.cashier, self.pipe)
        self.assertFalse(sale.payments.exists())
        self.assertEqual(sale.amount_due, Decimal("500.00"))

    def test_paid_in_full_is_a_paid_bill_not_udharo(self):
        sale = credit(self.cashier, self.pipe, paid_now="500", method="BANK")
        self.assertEqual(sale.payment_method_at_sale, "BANK")
        self.assertEqual(sale.amount_due, Decimal("0.00"))
        self.assertEqual(sale.payments.get().method, "BANK")

    def test_paid_now_split_over_cash_and_wallet(self):
        sale = credit(self.cashier, self.pipe, paid_now_split={"CASH": "200", "ESEWA": "100", "BANK": ""})
        self.assertEqual(sale.payment_method_at_sale, "CREDIT")
        self.assertEqual(sorted(sale.payments.values_list("method", "amount")),
                         [("CASH", Decimal("200.00")), ("ESEWA", Decimal("100.00"))])
        self.assertEqual(sale.amount_due, Decimal("200.00"))
        self.assertEqual(customers.statement(sale.customer).rows[0].method, "Cash + Wallet")
        self.assertEqual(customers.bill_account(sale).paid_now_method, "Cash + Wallet")
        services.void_sale(sale=sale, voided_by=self.manager)  # each method refunded on its own
        self.assertEqual(sorted(sale.payments.filter(kind="REFUND").values_list("method", "amount")),
                         [("CASH", Decimal("-200.00")), ("ESEWA", Decimal("-100.00"))])
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_split_paid_in_full_is_a_paid_bill_under_the_biggest_method(self):
        sale = credit(self.cashier, self.pipe, paid_now_split={"CASH": "200", "ESEWA": "300"})
        self.assertEqual(sale.payment_method_at_sale, "ESEWA")
        self.assertEqual(sale.amount_due, Decimal("0.00"))
        self.assertEqual(sale.payments.count(), 2)
        self.assertTrue(verify_all().ok, verify_all().problems)

    def test_split_more_than_the_total_is_refused(self):
        with self.assertRaises(ValidationError):
            credit(self.cashier, self.pipe, paid_now_split={"CASH": "400", "BANK": "101"})
        self.assertFalse(Sale.objects.exists())

    def test_wrong_amounts_are_refused(self):
        for kwargs in ({"paid_now": "501"}, {"paid_now": "-1"}, {"paid_now": "abc"}, {"paid_now": "100", "method": "CREDIT"}):
            with self.subTest(**kwargs), self.assertRaises(ValidationError):
                credit(self.cashier, self.pipe, **kwargs)
        self.assertFalse(Sale.objects.exists())

    def test_paid_now_is_ignored_on_a_cash_bill(self):
        sale = sell(self.cashier, self.pipe, payment_method="CASH", paid_now="100")
        self.assertEqual(sale.payments.get().amount, Decimal("500.00"))

    def test_later_payment_and_the_account_printed_on_the_bill(self):
        first = credit(self.cashier, self.pipe, paid_now="300")  # 200 due
        second = credit(self.cashier, self.pipe, "2", paid_now="100")  # 1000 bill, 900 due
        account = customers.bill_account(Sale.objects.get(pk=second.pk))
        self.assertEqual((account.paid_now, account.due_on_bill, account.before, account.after),
                         (Decimal("100.00"), Decimal("900.00"), Decimal("200.00"), Decimal("1100.00")))
        self.assertFalse(account.changed_since)
        services.settle_credit(sale=first, received_by=self.cashier, method="CASH", amount="150")
        account = customers.bill_account(Sale.objects.get(pk=first.pk))
        # As it stood when the bill was made, plus what happened since.
        self.assertEqual((account.before, account.after, account.paid_since, account.due_now),
                         (Decimal("0.00"), Decimal("200.00"), Decimal("150.00"), Decimal("50.00")))
        self.assertTrue(verify_all().ok)

    def test_returning_everything_refunds_what_was_paid(self):
        sale = credit(self.cashier, self.pipe, "2", paid_now="300")
        line = sale.items.get()
        services.process_return(
            sale=sale, kind="RETURN", lines=[services.ReturnLine(line.pk, "2", "GOOD")],
            reason="Wrong size", processed_by=self.manager, refund_method="CASH",
        )
        sale = Sale.objects.get(pk=sale.pk)
        self.assertEqual(sale.amount_due, Decimal("0.00"))
        self.assertEqual(sale.payments.get(kind="RETURN").amount, Decimal("-300.00"))
        self.assertTrue(verify_all().ok)

    def test_void_refunds_the_part_paid(self):
        sale = credit(self.cashier, self.pipe, paid_now="300")
        services.void_sale(sale=sale, voided_by=self.manager)
        self.assertEqual(sale.payments.get(kind="REFUND").amount, Decimal("-300.00"))
        self.assertEqual(customers.with_totals().get(phone=PHONE).due, Decimal("0.00"))
        self.assertTrue(verify_all().ok)

    def test_pos_checkout_and_the_printed_bill(self):
        self.client.force_login(self.cashier)
        self.client.post(reverse("sales:pos_add_item", args=[self.pipe.pk]), {"quantity": "1"})
        response = self.client.post(reverse("sales:pos_checkout"), {
            "payment_method": "CREDIT", "customer_name": "Ram Hardware", "customer_phone": PHONE,
            "paid_now": "300", "paid_now_method": "CASH",
        })
        sale = Sale.objects.get()
        self.assertRedirects(response, reverse("sales:sale_detail", args=[sale.pk]) + "?print=1", fetch_redirect_response=False)
        page = self.client.get(reverse("sales:sale_detail", args=[sale.pk])).content.decode()
        self.assertIn("Paid now (Cash)", page)
        self.assertIn("Due on this bill", page)
        self.assertIn("Customer account (udharo)", page)
        self.assertIn("Rs. 200.00", page)

    def test_pos_checkout_with_paid_now_split(self):
        self.client.force_login(self.cashier)
        self.client.post(reverse("sales:pos_add_item", args=[self.pipe.pk]), {"quantity": "1"})
        self.client.post(reverse("sales:pos_checkout"), {
            "payment_method": "CREDIT", "customer_name": "Ram Hardware", "customer_phone": PHONE,
            "paid_now_CASH": "150", "paid_now_ESEWA": "100", "paid_now_BANK": "0",
        })
        sale = Sale.objects.get()
        self.assertEqual(sale.amount_due, Decimal("250.00"))
        page = self.client.get(reverse("sales:sale_detail", args=[sale.pk])).content.decode()
        self.assertIn("Paid now (Cash + Wallet)", page)

    def test_receive_part_of_one_bill_from_the_bill_page(self):
        sale = credit(self.cashier, self.pipe)
        self.client.force_login(self.cashier)
        self.client.post(reverse("sales:sale_settle_credit", args=[sale.pk]), {"payment_method": "CASH", "amount": "120"})
        self.assertEqual(Sale.objects.get(pk=sale.pk).amount_due, Decimal("380.00"))
        self.client.post(reverse("sales:sale_settle_credit", args=[sale.pk]), {"payment_method": "ESEWA", "amount": ""})
        self.assertEqual(Sale.objects.get(pk=sale.pk).amount_due, Decimal("0.00"))


class PriceChangeLogTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.fan = make_product(stock="20", price="3000.00", cost="2500.00", name="Ceiling Fan")
        counter.add(self.fan, "1")

    def line(self):
        return CounterCartLine.objects.get()

    def test_who_changed_the_rate_goes_onto_the_bill_line(self):
        counter.update_line(self.line().pk, user=self.cashier, price="2800")
        self.assertEqual(self.line().price_set_by, self.cashier)
        sale = counter.checkout(cashier=self.manager, payment_method="CASH")
        item = sale.items.get()
        self.assertEqual((item.list_price, item.unit_selling_price), (Decimal("3000.00"), Decimal("2800.00")))
        self.assertEqual(item.price_changed_by, self.cashier)
        self.assertEqual(sale.cashier, self.manager)
        self.assertTrue(verify_all().ok)

    def test_normal_price_has_no_name(self):
        counter.update_line(self.line().pk, user=self.cashier, price="2800")
        counter.update_line(self.line().pk, user=self.cashier, price="3000")
        self.assertIsNone(self.line().price_set_by)
        sale = counter.checkout(cashier=self.cashier, payment_method="CASH")
        self.assertIsNone(sale.items.get().price_changed_by)

    def test_a_rate_given_straight_to_checkout_is_the_cashiers(self):
        sale = services.checkout(
            cashier=self.cashier, lines=[services.CartLine(self.fan.pk, Decimal("1"), unit_price=Decimal("3100"))],
            checkout_token=uuid.uuid4(), payment_method="CASH",
        )
        self.assertEqual(sale.items.get().price_changed_by, self.cashier)

    def test_bill_shows_only_the_rate_charged(self):
        counter.update_line(self.line().pk, user=self.cashier, price="2800")
        sale = counter.checkout(cashier=self.cashier, payment_method="CASH")
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("sales:sale_detail", args=[sale.pk])).content.decode()
        self.assertIn("2,800.00", page)
        self.assertNotIn("3,000.00", page)  # the normal price is in the log, not on the bill

    def test_price_changes_page(self):
        counter.update_line(self.line().pk, user=self.cashier, price="2800")
        sale = counter.checkout(cashier=self.manager, payment_method="CASH")
        self.client.force_login(self.cashier)
        self.assertRedirects(self.client.get(reverse("sales:price_changes")), reverse("inventory:dashboard"),
                             fetch_redirect_response=False)
        self.client.force_login(self.manager)
        page = self.client.get(reverse("sales:price_changes")).content.decode()
        self.assertIn(sale.bill_number, page)
        self.assertIn("-200.00", page)
        self.assertIn(self.cashier.username, page)
        other = self.client.get(reverse("sales:price_changes"), {"by": self.manager.pk}).content.decode()
        self.assertNotIn(sale.bill_number, other)


class LateCounterPaymentTests(TransactionTestCase):
    """A credit bill may be part paid at the counter only together with the bill (D40)."""

    def test_a_counter_payment_added_later_is_refused_by_the_database(self):
        cashier = make_user("Cashier")
        sale = credit(cashier, make_product(stock="5", price="500.00"), paid_now="300")  # committed
        with self.assertRaises(IntegrityError), ledger_transaction():
            Payment.objects.create(sale=sale, kind="SALE", method="CASH", amount=Decimal("100"), received_by=cashier)
        self.assertEqual(Sale.objects.get(pk=sale.pk).amount_paid, Decimal("300.00"))
        self.assertTrue(verify_all().ok, verify_all().problems)

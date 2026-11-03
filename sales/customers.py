"""
Customer accounts (khata): what each customer bought, paid and still owes.

Read only. A customer is the phone number on their bills (services.checkout
links every bill with a phone to one Customer). The balance is the sum of
what is due on their bills that are not voided; cash, wallet and bank bills
are paid in full, so in practice it is their udharo.
"""

import datetime
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Count, DecimalField, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.numbers import ZERO_MONEY

from .chalan import bs_date
from .models import Customer, Payment, Sale, SaleReturn, SaleReturnLine

MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)


CUSTOMER_OF = {Sale: "customer_id", Payment: "sale__customer_id", SaleReturnLine: "sale_return__sale__customer_id"}


def _total(qs, column: str, how=Sum):
    """Subquery: one aggregate per customer (OuterRef pk)."""
    return Subquery(qs.values(CUSTOMER_OF[qs.model]).annotate(total=how(column)).values("total"))


def with_totals(qs=None):
    """
    Customers annotated with bill_count, billed (less returns, D31), paid (less
    refunds), due and last_sale_at.
    """
    qs = Customer.objects.all() if qs is None else qs
    active = Sale.objects.filter(customer=OuterRef("pk"), void__isnull=True)
    payments = Payment.objects.filter(sale__customer=OuterRef("pk"), sale__void__isnull=True)
    returned = SaleReturnLine.objects.filter(sale_return__sale__customer=OuterRef("pk"))
    last = Sale.objects.filter(customer=OuterRef("pk")).order_by("-created_at").values("created_at")[:1]
    qs = qs.annotate(
        bill_count=Coalesce(_total(active, "id", Count), Value(0)),
        billed=Coalesce(_total(active, "total_amount"), ZERO_MONEY, output_field=MONEY_FIELD)
        - Coalesce(_total(returned, "amount"), ZERO_MONEY, output_field=MONEY_FIELD),
        paid=Coalesce(_total(payments, "amount"), ZERO_MONEY, output_field=MONEY_FIELD),
        last_sale_at=Subquery(last),
    )
    return qs.annotate(due=F("billed") - F("paid"))


@dataclass
class Entry:
    """One line of the statement. debit raises what the customer owes, credit lowers it."""

    when: datetime.datetime
    text: str
    sales: list = field(default_factory=list)
    method: str = ""
    debit: Decimal = ZERO_MONEY
    credit: Decimal = ZERO_MONEY
    balance: Decimal = ZERO_MONEY

    @property
    def bs(self) -> str:
        return bs_date(timezone.localtime(self.when).date())


def _entries(customer: Customer) -> list[Entry]:
    sales = {s.pk: s for s in customer.sales.select_related("void")}
    payments = Payment.objects.filter(sale__customer=customer).select_related("sale").order_by("chain_seq")
    entries = []
    at_counter = {}
    for sale in sales.values():
        entry = Entry(sale.created_at, "Bill", [sale], debit=sale.total_amount)
        at_counter[sale.pk] = entry
        entries.append((sale.created_at, 0, sale.pk, entry))
    refunds = {}
    settlements = []
    for payment in payments:
        if payment.kind == Payment.Kind.SALE:  # paid at the counter: on the bill's own line
            entry = at_counter[payment.sale_id]
            entry.credit += payment.amount
            label = payment.get_method_display()  # one payment per method; split: "Cash + Wallet"
            entry.method = label if entry.method in ("", label) else f"{entry.method} + {label}"
        elif payment.kind == Payment.Kind.RETURN:  # on the return's own line
            continue
        elif payment.kind == Payment.Kind.REFUND:
            refunds[payment.sale_id] = refunds.get(payment.sale_id, ZERO_MONEY) - payment.amount
        else:
            settlements.append(payment)
    # One customer payment spread over several bills is one line, as it was received.
    last, last_key = None, None
    for payment in settlements:
        key = (payment.received_at, payment.method, payment.notes)
        if last is not None and payment.notes and key == last_key:
            last.sales.append(payment.sale)
            last.credit += payment.amount
            continue
        last, last_key = Entry(payment.received_at, "Payment received", [payment.sale],
                               payment.get_method_display(), credit=payment.amount), key
        entries.append((payment.received_at, 1, payment.chain_seq, last))
    for sale in sales.values():
        if sale.is_voided:
            refunded = refunds.get(sale.pk, ZERO_MONEY)
            text = f"Bill voided, NPR {refunded} refunded" if refunded else "Bill voided"
            entries.append((sale.void.voided_at, 2, sale.pk,
                            Entry(sale.void.voided_at, text, [sale], debit=refunded, credit=sale.total_amount)))
    # Returns (D31): the goods' value comes off, a refund goes back on. Replacements move no money.
    returns = SaleReturn.objects.filter(sale__customer=customer).select_related("sale").prefetch_related("lines")
    for sale_return in returns:
        value = sum((line.amount for line in sale_return.lines.all()), ZERO_MONEY)
        if sale_return.kind == SaleReturn.Kind.REPLACEMENT:
            text = f"Warranty replacement {sale_return.return_number}"
        else:
            text = f"Return {sale_return.return_number}"
            if sale_return.refund_amount:
                text += f", NPR {sale_return.refund_amount} refunded"
        entries.append((sale_return.created_at, 3, sale_return.pk, Entry(
            sale_return.created_at, text, [sale_return.sale], sale_return.get_refund_method_display(),
            debit=sale_return.refund_amount, credit=value,
        )))
    entries.sort(key=lambda e: e[:3])
    rows, balance = [], ZERO_MONEY
    for *_, entry in entries:
        balance += entry.debit - entry.credit
        entry.balance = balance
        rows.append(entry)
    return rows


@dataclass
class BillAccount:
    """The customer's account as it stood when a bill was made (printed on the bill, D40)."""

    paid_now: Decimal  # paid at the counter with the bill
    paid_now_method: str
    due_on_bill: Decimal  # what the bill itself left unpaid
    before: Decimal  # the customer's balance just before this bill
    after: Decimal  # ... and just after it
    # Since the bill was made: returned goods' value, payments received, money refunded, due now.
    returned_since: Decimal = ZERO_MONEY
    paid_since: Decimal = ZERO_MONEY
    refunded_since: Decimal = ZERO_MONEY
    due_now: Decimal = ZERO_MONEY

    @property
    def show(self) -> bool:
        return bool(self.before or self.after)

    @property
    def changed_since(self) -> bool:
        return bool(self.returned_since or self.paid_since or self.refunded_since)


def bill_account(sale: Sale) -> BillAccount | None:
    """For a bill with a customer: what was paid at the counter, what it left due, and the
    customer's balance before and after it, from the same running balance as the khata."""
    if sale.customer_id is None or sale.is_voided:
        return None
    payments = list(sale.payments.all())
    counter = [p for p in payments if p.kind == Payment.Kind.SALE]
    paid_now = sum((p.amount for p in counter), ZERO_MONEY)
    later = {kind: sum((p.amount for p in payments if p.kind == kind), ZERO_MONEY)
             for kind in (Payment.Kind.SETTLEMENT, Payment.Kind.RETURN)}
    entries = _entries(sale.customer)
    entry = next((e for e in entries if e.text == "Bill" and e.sales and e.sales[0].pk == sale.pk), None)
    if entry is None:
        return None
    after = entry.balance
    return BillAccount(
        paid_now=paid_now,
        paid_now_method=" + ".join(dict.fromkeys(p.get_method_display() for p in counter)),
        due_on_bill=sale.total_amount - paid_now,
        before=after - (entry.debit - entry.credit),
        after=after,
        returned_since=sale.amount_returned,
        paid_since=later[Payment.Kind.SETTLEMENT],
        refunded_since=-later[Payment.Kind.RETURN],
        due_now=sale.amount_due,
    )


@dataclass
class Statement:
    opening: Decimal
    rows: list[Entry]
    closing: Decimal


def statement(customer: Customer, start: datetime.date | None = None, end: datetime.date | None = None) -> Statement:
    """The khata: every bill, payment and void in date order with a running balance (Nepal days)."""
    opening, rows = ZERO_MONEY, []
    for entry in _entries(customer):
        day = timezone.localtime(entry.when).date()
        if start and day < start:
            opening = entry.balance
        elif not end or day <= end:
            rows.append(entry)
    return Statement(opening, rows, rows[-1].balance if rows else opening)

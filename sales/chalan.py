"""
The printed chalani bill (D25): Nepali date and the amount in words.

A chalan is the shop's delivery note and receipt, not a tax invoice; the VAT
tax invoice is still written by hand (VAT Rules 2053, Rule 17).
"""

import datetime
from decimal import ROUND_HALF_UP, Decimal

import nepali_datetime

ONES = (
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
    "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen",
)
TENS = ("", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety")


def bs_date(day: datetime.date) -> str:
    """'2083-07-11': the Bikram Sambat date printed on Nepali bills."""
    return nepali_datetime.date.from_datetime_date(day).strftime("%Y-%m-%d")


def _below_hundred(n: int) -> str:
    if n < 20:
        return ONES[n]
    return f"{TENS[n // 10]} {ONES[n % 10]}".strip()


def _below_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    words = [f"{ONES[hundreds]} Hundred"] if hundreds else []
    if rest:
        words.append(_below_hundred(rest))
    return " ".join(words)


def number_in_words(n: int) -> str:
    """Nepali numbering: 12,34,567 is Twelve Lakh Thirty Four Thousand Five Hundred Sixty Seven."""
    if n == 0:
        return "Zero"
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1000)
    words = []
    if crore:
        words.append(f"{number_in_words(crore)} Crore")
    if lakh:
        words.append(f"{_below_hundred(lakh)} Lakh")
    if thousand:
        words.append(f"{_below_hundred(thousand)} Thousand")
    if n:
        words.append(_below_thousand(n))
    return " ".join(words)


def amount_in_words(amount: Decimal) -> str:
    """'Rupees One Thousand Two Hundred Fifty and Fifty Paisa Only'."""
    paisa_total = int(Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)
    rupees, paisa = divmod(paisa_total, 100)
    words = f"Rupees {number_in_words(rupees)}"
    if paisa:
        words += f" and {_below_hundred(paisa)} Paisa"
    return f"{words} Only"

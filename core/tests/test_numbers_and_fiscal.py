import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from core.fiscal import fiscal_year_for
from core.models import FiscalYear
from core.numbers import money, parse_money, parse_quantity


class NumberParsingTests(SimpleTestCase):
    def test_valid_values(self):
        self.assertEqual(parse_money("1,250.5"), Decimal("1250.50"))
        self.assertEqual(parse_quantity(" 2.5 "), Decimal("2.500"))
        self.assertEqual(parse_money("0"), Decimal("0.00"))

    def test_rejects_garbage_instead_of_crashing(self):
        for raw in ["abc", "", "NaN", "Infinity", "1e999999", None]:
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                parse_quantity(raw)

    def test_rejects_extra_decimals_instead_of_rounding(self):
        with self.assertRaises(ValidationError):
            parse_money("10.005")
        with self.assertRaises(ValidationError):
            parse_quantity("1.0001")

    def test_rejects_negative_zero_and_huge(self):
        with self.assertRaises(ValidationError):
            parse_money("-1")
        with self.assertRaises(ValidationError):
            parse_quantity("0")
        with self.assertRaises(ValidationError):
            parse_money("10000000000")

    def test_money_rounds_half_up(self):
        self.assertEqual(money(Decimal("0.005")), Decimal("0.01"))
        self.assertEqual(money(Decimal("2.675")), Decimal("2.68"))


class FiscalYearTests(TestCase):
    def test_fiscal_year_boundaries(self):
        code, start, end = fiscal_year_for(datetime.date(2026, 10, 26))
        self.assertEqual(code, "2083-84")
        self.assertLessEqual(start, datetime.date(2026, 10, 26))
        next_code, next_start, _ = fiscal_year_for(end + datetime.timedelta(days=1))
        self.assertEqual(next_code, "2084-85")
        self.assertEqual(next_start, end + datetime.timedelta(days=1))
        prev_code, _, prev_end = fiscal_year_for(start - datetime.timedelta(days=1))
        self.assertEqual(prev_code, "2082-83")
        self.assertEqual(prev_end, start - datetime.timedelta(days=1))

    def test_ensure_for_is_idempotent(self):
        day = datetime.date(2026, 10, 26)
        self.assertEqual(FiscalYear.objects.ensure_for(day), FiscalYear.objects.ensure_for(day))
        self.assertEqual(FiscalYear.objects.filter(code="2083-84").count(), 1)

    def test_fiscal_years_are_append_only(self):
        fy = FiscalYear.objects.ensure_for(datetime.date(2026, 10, 26))
        with self.assertRaises(IntegrityError), transaction.atomic():
            FiscalYear.objects.filter(pk=fy.pk).update(end_date=datetime.date(2030, 1, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            fy.delete()

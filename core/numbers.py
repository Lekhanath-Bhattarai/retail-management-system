"""
The single place where money and quantities are parsed and rounded (D4).

Money: NPR with 2 decimal places, ROUND_HALF_UP (same as PostgreSQL round()
for positive values). Quantities: 3 decimal places. User input with more
decimal places than allowed is rejected, never silently rounded.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.core.exceptions import ValidationError

MONEY_PLACES = Decimal("0.01")
QTY_PLACES = Decimal("0.001")
# NUMERIC(12, 2) and NUMERIC(12, 3) limits.
MAX_MONEY = Decimal("9999999999.99")
MAX_QTY = Decimal("999999999.999")

ZERO_MONEY = Decimal("0.00")
ZERO_QTY = Decimal("0.000")


def money(value) -> Decimal:
    """Round a computed amount to paisa."""
    return Decimal(value).quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)


def _parse(raw, *, label: str, places: Decimal, maximum: Decimal, allow_zero: bool) -> Decimal:
    if isinstance(raw, Decimal):
        value = raw
    else:
        text = str(raw if raw is not None else "").strip().replace(",", "")
        if not text:
            raise ValidationError(f"{label} is required.")
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise ValidationError(f"{label} must be a number, not '{text}'.")
    if not value.is_finite():
        raise ValidationError(f"{label} must be a finite number.")
    if value < 0:
        raise ValidationError(f"{label} cannot be negative.")
    if value > maximum:
        raise ValidationError(f"{label} is too large.")
    if value != value.quantize(places, rounding=ROUND_HALF_UP):
        raise ValidationError(
            f"{label} can have at most {-places.as_tuple().exponent} decimal places."
        )
    value = value.quantize(places)
    if value == 0 and not allow_zero:
        raise ValidationError(f"{label} must be greater than zero.")
    return value


def parse_money(raw, *, label: str = "Amount", allow_zero: bool = True) -> Decimal:
    return _parse(raw, label=label, places=MONEY_PLACES, maximum=MAX_MONEY, allow_zero=allow_zero)


def parse_quantity(raw, *, label: str = "Quantity") -> Decimal:
    return _parse(raw, label=label, places=QTY_PLACES, maximum=MAX_QTY, allow_zero=False)


def is_whole(value: Decimal) -> bool:
    return value == value.to_integral_value()

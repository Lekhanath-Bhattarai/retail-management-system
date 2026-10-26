"""Small factories shared by the test suites."""

import itertools
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from inventory.models import Category, Product
from inventory.services import create_product

_counter = itertools.count(1)


def make_user(role: str | None = None, *, superuser: bool = False):
    n = next(_counter)
    User = get_user_model()
    if superuser:
        return User.objects.create_superuser(f"owner{n}", password="test-pass-123")
    user = User.objects.create_user(f"user{n}", password="test-pass-123")
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user


def make_product(*, stock="0", unit=Product.Unit.PIECE, price="100.00", cost="80.00", **extra) -> Product:
    n = next(_counter)
    category, _ = Category.objects.get_or_create(name="Test Category")
    product = Product(
        name=extra.pop("name", f"Test Product {n}"),
        sku=extra.pop("sku", f"TEST-{n}"),
        category=category,
        unit=unit,
        selling_price=Decimal(price),
        cost_price=Decimal(cost),
        **extra,
    )
    return create_product(product, opening_stock=Decimal(stock))


def sell(cashier, product, qty="1", **kwargs):
    from sales import services

    kwargs.setdefault("payment_method", "CASH")
    kwargs.setdefault("checkout_token", uuid.uuid4())
    return services.checkout(
        cashier=cashier,
        lines=[services.CartLine(product_id=product.pk, quantity=Decimal(qty))],
        **kwargs,
    )

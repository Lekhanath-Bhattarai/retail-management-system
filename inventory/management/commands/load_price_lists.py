from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.db import ledger_transaction, set_audit_user
from core.numbers import MONEY_PLACES
from inventory.models import Category, Product
from inventory.services import create_product, save_pack

from ._price_list_data import BLOCKS, CATEGORIES, COST_FROM_LIST


class DryRun(Exception):
    pass


class Command(BaseCommand):
    help = (
        "Loads the shop's real product list (supplier price lists, _price_list_data.py): "
        "one product per size, with its pack unit. Stock starts at 0. Products whose name "
        "already exists are skipped, so running it again adds nothing twice. All or nothing. "
        "With --update-prices, existing products take the new list prices (D28)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--update-prices", action="store_true",
            help="Products already there take the price on the list: a selling-price list sets the selling "
                 "price; a dealer list sets the cost price and moves the selling price in the same proportion "
                 "(the markup is kept). Box/carton prices move with the selling price.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Show what would change; save nothing.")

    def handle(self, *args, update_prices=False, dry_run=False, **options):
        owner = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by("pk").first()
        descriptions = dict(CATEGORIES)
        categories = {}
        created = packs = skipped = 0
        no_price, repriced = [], []
        self.changes = []

        try:
            with ledger_transaction():
                set_audit_user(getattr(owner, "pk", None))
                for cat_name, name, brand, unit, extra, desc, sizes in BLOCKS:
                    category = categories.get(cat_name.lower())
                    if category is None:
                        category = Category.objects.filter(name__iexact=cat_name).first() or Category.objects.create(
                            name=cat_name, description=descriptions.get(cat_name, "")
                        )
                        categories[cat_name.lower()] = category
                    for size, price, qty, *cost in sizes:
                        full_name = " ".join(f"{name} {size}".split())
                        if price is None:
                            no_price.append(full_name)
                            continue
                        # A size may give its own cost price (a list with both landing price and MRP).
                        cost = Decimal(str(cost[0])) if cost else Decimal(str(price)) if name in COST_FROM_LIST else None
                        existing = Product.objects.filter(name__iexact=full_name).first()
                        if existing:
                            skipped += 1
                            if update_prices and self.reprice(existing, Decimal(str(price)), name in COST_FROM_LIST, cost):
                                repriced.append(existing)
                            continue
                        product = create_product(
                            Product(
                                name=full_name,
                                category=category,
                                brand=brand,
                                description=desc,
                                unit=unit,
                                selling_price=Decimal(str(price)),
                                # A dealer price list gives what the shop pays; the owner sets the selling price.
                                cost_price=cost if cost is not None else Decimal("0.00"),
                            ),
                            created_by=owner,
                        )
                        created += 1
                        if extra and qty and qty > 1:
                            save_pack(product, name=extra, contains=qty, selling_price=qty * price, changed_by=owner)
                            packs += 1
                if dry_run:
                    raise DryRun
        except DryRun:
            self.stdout.write(self.style.WARNING("Dry run: nothing was saved."))

        self.stdout.write(self.style.SUCCESS(
            f"Price lists loaded: {created} products created ({packs} with a pack unit), "
            f"{skipped} already there and untouched, {len(categories)} categories."
        ))
        if update_prices:
            self.stdout.write(f"New prices for {len(repriced)} existing products:")
            for line in self.changes:
                self.stdout.write(f"  {line}")
        if no_price:
            self.stdout.write(self.style.WARNING(f"Skipped, no readable price on the list: {', '.join(no_price)}"))

    def reprice(self, product: Product, list_price: Decimal, dealer_list: bool, cost: Decimal | None = None) -> bool:
        """Give an existing product the price on the new list; True if anything changed."""
        old_selling, old_cost = product.selling_price, product.cost_price
        if cost is not None and not dealer_list:  # the list gives both: take both as printed
            if (old_selling, old_cost) == (list_price, cost):
                return False
            product.cost_price, product.selling_price = cost, list_price
            dealer_list = True  # show the cost change too
        elif dealer_list:
            if old_cost == list_price:
                return False
            selling = list_price if not old_cost else (old_selling * list_price / old_cost).quantize(MONEY_PLACES)
            product.cost_price, product.selling_price = list_price, selling
        else:
            if old_selling == list_price:
                return False
            product.selling_price = list_price
        if old_selling and product.selling_price != old_selling:
            for pack in product.packs.filter(is_active=True):
                pack.selling_price = (pack.selling_price * product.selling_price / old_selling).quantize(MONEY_PLACES)
                pack.save(update_fields=["selling_price", "updated_at"])
        product.save(update_fields=["selling_price", "cost_price", "updated_at"])
        self.changes.append(
            f"{product.sku} {product.name}: selling {old_selling} -> {product.selling_price}"
            + (f", cost {old_cost} -> {product.cost_price}" if dealer_list else "")
        )
        return True

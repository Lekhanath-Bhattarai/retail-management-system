from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.db import ledger_transaction
from inventory.models import Category, Product
from inventory.services import create_product, save_pack

from ._price_list_data import BLOCKS, CATEGORIES, COST_FROM_LIST


class Command(BaseCommand):
    help = (
        "Loads the shop's real product list (supplier price lists, _price_list_data.py): "
        "one product per size, with its pack unit. Stock starts at 0. Products whose name "
        "already exists are skipped, so running it again adds nothing twice. All or nothing."
    )

    def handle(self, *args, **options):
        owner = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by("pk").first()
        descriptions = dict(CATEGORIES)
        categories = {}
        created = packs = skipped = 0
        no_price = []

        with ledger_transaction():
            for cat_name, name, brand, unit, extra, desc, sizes in BLOCKS:
                category = categories.get(cat_name.lower())
                if category is None:
                    category = Category.objects.filter(name__iexact=cat_name).first() or Category.objects.create(
                        name=cat_name, description=descriptions.get(cat_name, "")
                    )
                    categories[cat_name.lower()] = category
                for size, price, qty in sizes:
                    full_name = " ".join(f"{name} {size}".split())
                    if price is None:
                        no_price.append(full_name)
                        continue
                    if Product.objects.filter(name__iexact=full_name).exists():
                        skipped += 1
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
                            cost_price=Decimal(str(price)) if name in COST_FROM_LIST else Decimal("0.00"),
                        ),
                        created_by=owner,
                    )
                    created += 1
                    if extra and qty and qty > 1:
                        save_pack(product, name=extra, contains=qty, selling_price=qty * price, changed_by=owner)
                        packs += 1

        self.stdout.write(self.style.SUCCESS(
            f"Price lists loaded: {created} products created ({packs} with a pack unit), "
            f"{skipped} already there and untouched, {len(categories)} categories."
        ))
        if no_price:
            self.stdout.write(self.style.WARNING(f"Skipped, no readable price on the list: {', '.join(no_price)}"))

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from inventory.models import Category, Product, StockMovement


DEMO_CATEGORIES = [
    ("Televisions", "LED and Smart TVs for home and commercial use."),
    ("Electrical Cables & Wires", "House wiring coils, flexible copper cables, and service wires."),
    ("Switches & Sockets", "Modular switches, power sockets, plates, and distribution boxes."),
    ("Lighting & Electricals", "LED bulbs, tube battens, MCBs, and electrical accessories."),
    ("Hardware & Fasteners", "Screws, bolts, plumbing fittings, tapes, and general hardware."),
]

DEMO_PRODUCTS = [
    {
        "sku": "TV-CG-43UHD",
        "name": "CG 43-Inch 4K UHD Android Smart LED TV",
        "category": "Televisions",
        "brand": "CG Electronics",
        "model_number": "CG43S2",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("31500.00"),
        "selling_price": Decimal("36500.00"),
        "opening_stock": Decimal("6.000"),
        "reorder_threshold": Decimal("2.000"),
    },
    {
        "sku": "TV-SAM-32HD",
        "name": "Samsung 32-Inch HD Smart LED TV",
        "category": "Televisions",
        "brand": "Samsung",
        "model_number": "UA32T4300",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("23800.00"),
        "selling_price": Decimal("27900.00"),
        "opening_stock": Decimal("2.000"),
        "reorder_threshold": Decimal("3.000"),  # Low stock demo item
    },
    {
        "sku": "CAB-RATHI-25R",
        "name": "Rathi 2.5 sq mm Multi-Strand Copper Wire (Red)",
        "category": "Electrical Cables & Wires",
        "brand": "Rathi",
        "model_number": "FR-2.5MM-RED",
        "unit": Product.Unit.METRE,
        "cost_price": Decimal("42.50"),
        "selling_price": Decimal("55.00"),
        "opening_stock": Decimal("185.500"),
        "reorder_threshold": Decimal("50.000"),
    },
    {
        "sku": "CAB-PIO-15B",
        "name": "Pioneer 1.5 sq mm Flexible House Wire (Black)",
        "category": "Electrical Cables & Wires",
        "brand": "Pioneer",
        "model_number": "FR-1.5MM-BLK",
        "unit": Product.Unit.METRE,
        "cost_price": Decimal("28.00"),
        "selling_price": Decimal("38.00"),
        "opening_stock": Decimal("18.500"),
        "reorder_threshold": Decimal("40.000"),  # Low stock fractional metre item
    },
    {
        "sku": "CAB-LIT-40COIL",
        "name": "Litmus 4.0 sq mm Copper Wire (90m Standard Coil)",
        "category": "Electrical Cables & Wires",
        "brand": "Litmus",
        "model_number": "LIT-4.0MM-90M",
        "unit": Product.Unit.ROLL,
        "cost_price": Decimal("5650.00"),
        "selling_price": Decimal("6350.00"),
        "opening_stock": Decimal("8.000"),
        "reorder_threshold": Decimal("3.000"),
    },
    {
        "sku": "SW-ANC-6A1W",
        "name": "Anchor Roma 6A 1-Way Modular Switch",
        "category": "Switches & Sockets",
        "brand": "Anchor",
        "model_number": "21011",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("68.00"),
        "selling_price": Decimal("95.00"),
        "opening_stock": Decimal("120.000"),
        "reorder_threshold": Decimal("30.000"),
    },
    {
        "sku": "SW-CPL-16AC",
        "name": "CPL 16A 5-Pin Combined Power Socket with Switch",
        "category": "Switches & Sockets",
        "brand": "CPL",
        "model_number": "CPL-16A-COMB",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("260.00"),
        "selling_price": Decimal("340.00"),
        "opening_stock": Decimal("9.000"),
        "reorder_threshold": Decimal("15.000"),  # Low stock demo item
    },
    {
        "sku": "EL-PHI-9WLED",
        "name": "Philips 9W Ace Saver Cool Daylight LED Bulb (B22)",
        "category": "Lighting & Electricals",
        "brand": "Philips",
        "model_number": "9W-B22-CDL",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("145.00"),
        "selling_price": Decimal("195.00"),
        "opening_stock": Decimal("85.000"),
        "reorder_threshold": Decimal("25.000"),
    },
    {
        "sku": "EL-SUR-20WTB",
        "name": "Surya 20W Slim LED Tube Light Batten (4 Feet)",
        "category": "Lighting & Electricals",
        "brand": "Surya",
        "model_number": "SLIM-20W-4FT",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("390.00"),
        "selling_price": Decimal("520.00"),
        "opening_stock": Decimal("34.000"),
        "reorder_threshold": Decimal("10.000"),
    },
    {
        "sku": "EL-HAV-32MCB",
        "name": "Havells 32A Double Pole C-Curve MCB",
        "category": "Lighting & Electricals",
        "brand": "Havells",
        "model_number": "DHMGCDP032",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("620.00"),
        "selling_price": Decimal("790.00"),
        "opening_stock": Decimal("0.000"),  # Out of stock demo item
        "reorder_threshold": Decimal("5.000"),
    },
    {
        "sku": "HW-SCR-15BX",
        "name": "Hardened Drywall & Wood Screw 1.5 Inch (Box of 200)",
        "category": "Hardware & Fasteners",
        "brand": "OmniFast",
        "model_number": "DW-38MM-200",
        "unit": Product.Unit.BOX,
        "cost_price": Decimal("210.00"),
        "selling_price": Decimal("290.00"),
        "opening_stock": Decimal("22.000"),
        "reorder_threshold": Decimal("8.000"),
    },
    {
        "sku": "HW-FIT-BV075",
        "name": "Heavy Duty Forged Brass Ball Valve (3/4 Inch)",
        "category": "Hardware & Fasteners",
        "brand": "Nepal Brass",
        "model_number": "BV-20MM",
        "unit": Product.Unit.PIECE,
        "cost_price": Decimal("540.00"),
        "selling_price": Decimal("680.00"),
        "opening_stock": Decimal("14.000"),
        "reorder_threshold": Decimal("5.000"),
    },
]


class Command(BaseCommand):
    help = "Seeds realistic Nepal electronics and hardware demo inventory safely."

    @transaction.atomic
    def handle(self, *args, **options):
        category_map = {}
        for name, description in DEMO_CATEGORIES:
            category, _ = Category.objects.get_or_create(
                name=name,
                defaults={"description": description},
            )
            category_map[name] = category

        created_count = 0
        skipped_count = 0

        for item in DEMO_PRODUCTS:
            product, created = Product.objects.get_or_create(
                sku=item["sku"],
                defaults={
                    "name": item["name"],
                    "category": category_map[item["category"]],
                    "brand": item["brand"],
                    "model_number": item["model_number"],
                    "unit": item["unit"],
                    "cost_price": item["cost_price"],
                    "selling_price": item["selling_price"],
                    "reorder_threshold": item["reorder_threshold"],
                },
            )

            if created:
                created_count += 1
                if item["opening_stock"] > Decimal("0.000"):
                    product.record_stock_movement(
                        movement_type=StockMovement.MovementType.OPENING,
                        quantity_change=item["opening_stock"],
                        reason="Initial demo opening stock",
                        reference="DEMO-INIT",
                    )
            else:
                skipped_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo seed complete: {len(category_map)} categories ensured, "
                f"{created_count} products created, {skipped_count} existing products untouched."
            )
        )
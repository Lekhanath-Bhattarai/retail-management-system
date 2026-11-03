from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse, reverse_lazy

from barcodes.products import find_product
from core.db import ledger_transaction
from core.models import AuditLog
from core.testing import make_product, make_user, sell
from sales.models import CounterCartLine

from .forms import ProductForm
from .models import Category, Product, ProductOldCode, ProductSkuHistory, StockMovement
from .search import normalize, search_products
from .services import change_prices, create_product, record_movement, remove_old_code, update_product


class ProductTests(TestCase):
    def setUp(self):
        self.cables = Category.objects.create(name="Electrical Cables")

    def _product(self, sku="  cab-rathi-25  ", unit=Product.Unit.METRE):
        return Product.objects.create(
            name="Rathi 2.5 sq mm Flexible Copper Wire",
            sku=sku,
            category=self.cables,
            unit=unit,
            cost_price=Decimal("42.50"),
            selling_price=Decimal("55.00"),
            reorder_threshold=Decimal("25.000"),
        )

    def test_sku_is_normalized_to_uppercase(self):
        self.assertEqual(self._product().sku, "CAB-RATHI-25")

    def test_duplicate_sku_is_rejected(self):
        self._product()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._product(sku="cab-rathi-25")

    def test_sku_with_spaces_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._product(sku="AB 12")

    def test_new_product_cannot_start_with_stock(self):
        product = Product(name="X", sku="X-1", category=self.cables, current_stock=Decimal("5"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            product.save()

    def test_stock_cannot_be_written_directly(self):
        product = self._product()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=product.pk).update(current_stock=Decimal("50"))

    def test_saving_a_stale_product_never_overwrites_stock(self):
        product = make_product(stock="10")
        stale = Product.objects.get(pk=product.pk)
        record_movement(product=product, movement_type="DAMAGED", quantity_change="-3", reason="Broken")
        stale.name = "Renamed while a sale happened"
        update_product(stale)
        stale.refresh_from_db()
        self.assertEqual(stale.current_stock, Decimal("7.000"))
        self.assertEqual(stale.name, "Renamed while a sale happened")

    def test_unit_locked_after_stock_history(self):
        product = make_product(stock="4")
        product.unit = Product.Unit.METRE
        with self.assertRaises(ValidationError):
            update_product(product)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=product.pk).update(unit="m")


class StockLedgerTests(TestCase):
    def setUp(self):
        self.cable = make_product(unit=Product.Unit.METRE, price="55.00", cost="42.50", reorder_threshold=Decimal("25"))

    def test_fractional_movements_and_low_stock_flag(self):
        m1 = self.cable.record_stock_movement(
            movement_type=StockMovement.MovementType.OPENING,
            quantity_change=Decimal("100.500"),
            reason="Initial opening balance",
        )
        self.assertEqual(self.cable.current_stock, Decimal("100.500"))
        self.assertEqual((m1.previous_quantity, m1.new_quantity), (Decimal("0.000"), Decimal("100.500")))
        self.assertFalse(self.cable.is_low_stock)

        m2 = self.cable.record_stock_movement(
            movement_type=StockMovement.MovementType.ADJUSTMENT,
            quantity_change=Decimal("-80.250"),
            reason="Count correction",
        )
        self.assertEqual(self.cable.current_stock, Decimal("20.250"))
        self.assertEqual((m2.previous_quantity, m2.new_quantity), (Decimal("100.500"), Decimal("20.250")))
        self.assertTrue(self.cable.is_low_stock)
        self.cable.refresh_from_db()
        self.assertEqual(self.cable.current_stock, Decimal("20.250"))

    def test_insufficient_stock_rejected_and_nothing_saved(self):
        self.cable.record_stock_movement(movement_type="OPENING", quantity_change="10", reason="Initial")
        with self.assertRaises(ValidationError):
            self.cable.record_stock_movement(movement_type="DAMAGED", quantity_change="-10.001", reason="Too much")
        self.cable.refresh_from_db()
        self.assertEqual(self.cable.current_stock, Decimal("10.000"))
        self.assertEqual(self.cable.stock_movements.count(), 1)

    def test_database_rejects_negative_stock_even_if_python_check_is_skipped(self):
        with self.assertRaises(IntegrityError), ledger_transaction():
            StockMovement.objects.create(product=self.cable, movement_type="DAMAGED", quantity_change=Decimal("-1"), reason="x")

    def test_database_computes_balances_and_ignores_values_sent_by_app(self):
        with ledger_transaction():
            m = StockMovement.objects.create(
                product=self.cable, movement_type="PURCHASE", quantity_change=Decimal("5"), reason="x",
                previous_quantity=Decimal("999"), new_quantity=Decimal("1004"),
            )
        self.assertEqual((m.previous_quantity, m.new_quantity), (Decimal("0.000"), Decimal("5.000")))

    def test_every_unit_takes_decimals(self):  # D45: pcs too, not only m and kg
        piece = make_product(stock="5")
        piece.record_stock_movement(movement_type="DAMAGED", quantity_change="-0.5", reason="x")
        with ledger_transaction():
            StockMovement.objects.create(product=piece, movement_type="DAMAGED", quantity_change=Decimal("-1.25"), reason="x")
        piece.refresh_from_db()
        self.assertEqual(piece.current_stock, Decimal("3.250"))
        with self.assertRaises(ValidationError):  # still at most 3 decimals
            piece.record_stock_movement(movement_type="DAMAGED", quantity_change="-0.0005", reason="x")

    def test_sign_must_match_type(self):
        with self.assertRaises(IntegrityError), ledger_transaction():
            StockMovement.objects.create(product=self.cable, movement_type="PURCHASE", quantity_change=Decimal("-1"), reason="x")

    def test_sale_movements_only_from_pos(self):
        with self.assertRaises(ValidationError):
            self.cable.record_stock_movement(movement_type="SALE", quantity_change="-1", reason="x")

    def test_movement_requires_non_zero_quantity_and_reason(self):
        with self.assertRaises(ValidationError):
            self.cable.record_stock_movement(movement_type="ADJUSTMENT", quantity_change="0", reason="Zero")
        with self.assertRaises(ValidationError):
            self.cable.record_stock_movement(movement_type="ADJUSTMENT", quantity_change="5", reason="   ")

    def test_ledger_is_append_only(self):
        m = self.cable.record_stock_movement(movement_type="OPENING", quantity_change="5", reason="Initial")
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockMovement.objects.filter(pk=m.pk).update(quantity_change=Decimal("50"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockMovement.objects.filter(pk=m.pk).delete()


class InventoryViewTests(TestCase):
    def setUp(self):
        self.product = make_product(stock="5")

    def test_cashier_cannot_adjust_stock(self):
        self.client.force_login(make_user("Cashier"))
        response = self.client.post(
            reverse("inventory:stock_adjust", args=[self.product.pk]),
            {"action": "ADD_PURCHASE", "quantity": "5", "reason": "x"},
        )
        self.assertEqual(response.status_code, 302)
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, Decimal("5.000"))

    def test_manager_adjusts_stock(self):
        manager = make_user("Manager")
        self.client.force_login(manager)
        self.client.post(
            reverse("inventory:stock_adjust", args=[self.product.pk]),
            {"action": "ADD_PURCHASE", "quantity": "5", "reason": "Supplier delivery"},
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, Decimal("10.000"))
        self.assertEqual(self.product.stock_movements.first().performed_by, manager)

    def test_manager_creates_product_with_opening_stock(self):
        self.client.force_login(make_user("Manager"))
        response = self.client.post(reverse("inventory:product_create"), {
            "name": "LED Bulb 9W", "sku_name": "led", "category": self.product.category_id, "unit": "pcs",
            "cost_price": "90", "selling_price": "120", "reorder_threshold": "10", "opening_stock": "50",
            "is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        bulb = Product.objects.get(name="LED Bulb 9W")
        self.assertRegex(bulb.sku, r"^LED-\d{4,}$")
        self.assertEqual(bulb.current_stock, Decimal("50.000"))
        self.assertEqual(bulb.stock_movements.get().movement_type, "OPENING")

    def test_pages_render(self):
        self.client.force_login(make_user(superuser=True))
        for url in [
            reverse("inventory:dashboard"),
            reverse("inventory:product_list"),
            reverse("inventory:product_detail", args=[self.product.pk]),
            reverse("inventory:product_edit", args=[self.product.pk]),
            reverse("inventory:stock_adjust", args=[self.product.pk]),
            reverse("inventory:category_list"),
            reverse("inventory:movement_list"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class ProductSearchTests(TestCase):
    """The POS search (every word, any order, exact code first) on every screen."""

    def setUp(self):
        self.tee = make_product(stock="3", name="Rijalco Single Tee 110 mm", sku="RIJALCO-1001", brand="Rijalco")
        self.y = make_product(stock="3", name="Rijalco Single Y 110 mm", sku="RIJALCO-1002", brand="Rijalco")
        self.client.force_login(make_user("Cashier"))

    def test_product_list_matches_every_word_in_any_order(self):
        found = self.client.get(reverse("inventory:product_list"), {"q": "tee 110 single"}).context["page_obj"]
        self.assertEqual(list(found), [self.tee])
        both = self.client.get(reverse("inventory:product_list"), {"q": "rijalco 110"}).context["page_obj"]
        self.assertEqual(list(both), [self.tee, self.y])

    def test_matches_while_typing_exact_code_first(self):
        url = reverse("inventory:product_search")
        found = self.client.get(url, {"q": "  single   110 "}).json()
        self.assertEqual(found["q"], "single 110")
        self.assertEqual([p["name"] for p in found["results"]], [self.tee.name, self.y.name])
        first = self.client.get(url, {"q": "rijalco-1002"}).json()["results"][0]
        self.assertEqual(first["url"], reverse("inventory:product_detail", args=[self.y.pk]))
        self.assertEqual(self.client.get(url, {"q": " "}).json()["results"], [])

    def test_whole_words_rank_first(self):
        small = make_product(name='G.I. Nipple 1/2" x 12"')
        big = make_product(name='G.I. Nipple 1-1/2" x 12"')
        found = self.client.get(reverse("inventory:product_search"), {"q": "nipple 1/2 12"}).json()["results"]
        self.assertEqual([p["name"] for p in found], [small.name, big.name])  # not by name: "1-" sorts before "1/"

    def test_sizes_match_however_they_are_written(self):
        elbow = make_product(name='Rijalco CPVC 90° Elbow 1-1/2" (40 mm)')
        make_product(name='Rijalco CPVC 45° Elbow 1-1/2" (40 mm)')
        wire = make_product(name="Copper Wire 2.5 sq mm 90 Meter")
        names = lambda q: [p.name for p in search_products(Product.objects.all(), q)]  # noqa: E731
        for q in ["90 degree elbow 40mm", "90° elbow 40 mm", "90deg elbow 40mm", "90 Degrees Elbow 1-1/2 inch", "elbow 90 40"]:
            with self.subTest(q=q):
                self.assertEqual(names(q), [elbow.name])
        self.assertEqual(len(names("elbow 40mm")), 2)
        for q in ["wire 2.5sqmm", "wire 2.5 sq.mm", "wire 90m", "wire 90 mtr"]:
            with self.subTest(q=q):
                self.assertEqual(names(q), [wire.name])
        self.assertEqual(normalize("Wall Mount 2 Way 12 W"), "wall mount 2 way 12w")  # only a unit standing alone joins

    def test_movement_list_matches_words_and_picked_codes(self):
        url = reverse("inventory:movement_list")
        found = self.client.get(url, {"q": "110 tee opening"}).context["page_obj"]
        self.assertEqual([m.product for m in found], [self.tee])
        picked = self.client.get(url, {"q": self.y.sku}).context["page_obj"]
        self.assertEqual([m.product for m in picked], [self.y])

    def test_search_boxes_have_matches_while_typing(self):
        for url in [reverse("inventory:dashboard"), reverse("inventory:product_list"), reverse("inventory:movement_list")]:
            with self.subTest(url=url):
                page = self.client.get(url)
                self.assertContains(page, "data-product-search=")
                self.assertContains(page, reverse("inventory:product_search"))


class LoadPriceListsTests(TestCase):
    def test_loads_every_size_once_with_its_pack(self):
        call_command("load_price_lists", stdout=StringIO())
        self.assertEqual(Product.objects.count(), 1918)  # 1922 sizes, four have no readable price
        tee = Product.objects.get(name="Rijalco Single Y 75 mm")
        self.assertEqual((tee.selling_price, tee.cost_price, tee.current_stock, tee.brand),
                         (Decimal("483.00"), Decimal("0.00"), Decimal("0.000"), "Rijalco"))
        self.assertEqual([(p.name, p.contains, p.selling_price) for p in tee.packs.all()], [("ctn", Decimal("25.000"), Decimal("12075.00"))])
        paint = Product.objects.get(name="Berger Weathercoat Long Life 12 White/P0 0.9/1 L")
        self.assertEqual((paint.cost_price, paint.selling_price, paint.category.name),
                         (Decimal("1233.00"), Decimal("1233.00"), "Exterior Emulsion"))  # dealer price = cost
        self.assertFalse(Product.objects.filter(name="Berger Weathercoat Champ Yellow 0.9/1 L").exists())  # "-" on the list
        royale = Product.objects.get(name="Asian Paints Royale Luxury Emulsion RB 6 4 L")
        self.assertEqual((royale.selling_price, royale.cost_price), (Decimal("6306.00"), Decimal("4127.00")))  # MRP, landing
        # Bases printed together (HQ 13/15/20) are one product each, at the same price.
        hq = [f"Asian Paints Ultima HQ {base} 20 L" for base in (13, 15, 20)]
        self.assertEqual(set(Product.objects.filter(name__in=hq).values_list("selling_price", flat=True)),
                         {Decimal("27304.00")})
        self.assertEqual(Product.objects.filter(name__in=hq).count(), 3)
        self.assertFalse(Product.objects.filter(name__contains="HQ 13/15/20").exists())
        ppr = Product.objects.get(name="Nepatop PPR Pipe SDR 11 (NS 552) 20 mm")
        self.assertEqual((ppr.unit, ppr.cost_price), ("m", Decimal("91.95")))  # dealer price per metre
        self.assertFalse(StockMovement.objects.exists())
        out = StringIO()
        call_command("load_price_lists", stdout=out)
        self.assertEqual(Product.objects.count(), 1918)
        self.assertIn("0 products created", out.getvalue())

    def test_update_prices_from_a_new_list(self):
        call_command("load_price_lists", stdout=StringIO())
        tee = Product.objects.get(name="Rijalco Single Y 75 mm")  # list price 483, ctn of 25 at 12075
        paint = Product.objects.get(name="Berger Weathercoat Long Life 12 White/P0 0.9/1 L")  # dealer 1233
        # As if the old lists said 460 and 1100, and the owner sells paint at cost + 20%.
        Product.objects.filter(pk=tee.pk).update(selling_price=Decimal("460.00"))
        tee.packs.update(selling_price=Decimal("11500.00"))
        Product.objects.filter(pk=paint.pk).update(cost_price=Decimal("1100.00"), selling_price=Decimal("1320.00"))
        royale = Product.objects.get(name="Asian Paints Royale Luxury Emulsion RB 6 4 L")  # MRP 6306, landing 4127
        Product.objects.filter(pk=royale.pk).update(cost_price=Decimal("4000.00"), selling_price=Decimal("6000.00"))

        out = StringIO()
        call_command("load_price_lists", "--update-prices", "--dry-run", stdout=out)
        self.assertIn("RIJALCO", out.getvalue())
        tee.refresh_from_db()
        self.assertEqual(tee.selling_price, Decimal("460.00"))  # dry run saved nothing

        call_command("load_price_lists", "--update-prices", stdout=StringIO())
        tee.refresh_from_db()
        paint.refresh_from_db()
        self.assertEqual(tee.selling_price, Decimal("483.00"))
        self.assertEqual(tee.packs.get().selling_price, Decimal("12075.00"))  # carton moves with it
        self.assertEqual((paint.cost_price, paint.selling_price), (Decimal("1233.00"), Decimal("1479.60")))  # +20% kept
        royale.refresh_from_db()
        self.assertEqual((royale.cost_price, royale.selling_price), (Decimal("4127.00"), Decimal("6306.00")))  # both as listed
        self.assertEqual(tee.sku, Product.objects.get(pk=tee.pk).sku)
        self.assertFalse(StockMovement.objects.exists())

    def test_sources_workbook_lists_every_size_on_its_pdf_page(self):
        from openpyxl import load_workbook

        from .management.commands import _price_list_data as data

        call_command("load_price_lists", stdout=StringIO())
        self.assertEqual({data.SOURCE_PAGE[b[1]] for b in data.BLOCKS}, set(data.PAGES))
        with TemporaryDirectory() as folder:
            out = Path(folder) / "sources.xlsx"
            call_command("price_list_workbook", str(out), stdout=StringIO())
            wb = load_workbook(out)
        self.assertEqual(wb.sheetnames, [
            "Index", *[f"Page {n:02d}" for n in range(1, 14)], *[f"Berger {n:02d}" for n in range(2, 8)],
            "Berger Popular 01", "Evoke 01", "Nepatop 01", *[f"Pidilite {n:02d}" for n in (1, 3, 4, 5)],
            *[f"Asian Paints {n:02d}" for n in (1, 2, 3)], "Astral 01", "Astral 02", "Nepatop Fittings 01",
            "Evoke Ranges 01", "All Products",
        ])
        self.assertEqual(wb["All Products"].max_row, 1923)  # header + 1922 sizes
        row = [c.value for c in wb["Page 01"][7]]
        self.assertEqual(row[:4], [1, "Rijalco Single Y", "75 mm", 483])
        self.assertEqual(row[8], Product.objects.get(name="Rijalco Single Y 75 mm").sku)
        self.assertEqual(wb["Page 01"]["A3"].hyperlink.target, data.RIJALCO_PDF)  # the PDF, no image files
        self.assertEqual(wb["Berger 02"]["A3"].hyperlink.target, data.BERGER_PDF)
        paint = [c.value for c in wb["Berger Popular 01"][7]]
        self.assertEqual(paint[1:4], ["Berger Walmasta Lite", "1 L", 353])
        berger = [r for r in wb["All Products"].iter_rows(min_row=2, values_only=True) if r[0] == data.BERGER_PDF]
        self.assertEqual({r[7] for r in berger}, {"Dealer (cost)"})
        johnson = [c.value for c in wb["Page 10"][7]]  # item 17 is on page 10
        self.assertEqual(johnson[1], "Johnson Tulip Basin 23013 (18x24)")
        unreadable = [r for r in wb["Page 12"].iter_rows(min_row=7, values_only=True) if r[10] != "Yes"]
        self.assertEqual([(r[7], r[10]) for r in unreadable], [('Black Reducer Tee 6"x4"', "No: price unreadable")])


class AutoSkuTests(TestCase):
    """SKU left empty is made from the name; SKU locks with stock history (D17)."""

    def test_empty_sku_is_made_from_first_word(self):
        self.assertRegex(make_product(sku="", name="Philips 9W LED Bulb").sku, r"^PHILIPS-\d{4,}$")
        self.assertRegex(make_product(sku="", name="CG 43-Inch TV").sku, r"^CG-\d{4,}$")

    def test_name_without_english_letters_uses_item(self):
        self.assertRegex(make_product(sku="", name="बत्ती ९ वाट").sku, r"^ITEM-\d{4,}$")

    def test_numbers_never_repeat(self):
        skus = {make_product(sku="", name="Havells MCB").sku for _ in range(5)}
        self.assertEqual(len(skus), 5)

    def test_number_used_with_any_name_is_skipped(self):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('inventory_product_sku_seq')")
            n = cursor.fetchone()[0]
        make_product(sku=f"OTHER-{n + 1}")
        self.assertEqual(make_product(sku="", name="Rathi Wire").sku, f"RATHI-{n + 2}")

    def test_typed_name_part_with_a_running_number(self):
        from .services import create_product

        category = Category.objects.create(name="Pipes")
        first = create_product(Product(name="Single Tee 110 mm", category=category), sku_name="Rij cpvc")
        second = create_product(Product(name="Single Tee 160 mm", category=category), sku_name="RIJCPVC")
        self.assertRegex(first.sku, r"^RIJCPVC-\d{4,}$")
        self.assertNotEqual(first.sku.split("-")[1], second.sku.split("-")[1])

    def test_typed_sku_is_kept(self):
        self.assertEqual(make_product(sku="my-code-1", name="Philips").sku, "MY-CODE-1")

    def test_add_product_screen_with_empty_sku(self):
        self.client.force_login(make_user("Manager"))
        category = Category.objects.create(name="Lighting")
        response = self.client.post(reverse("inventory:product_create"), {
            "name": "Philips 9W LED Bulb", "sku_name": "", "barcode": "", "category": category.pk, "unit": "pcs",
            "cost_price": "150", "selling_price": "195", "reorder_threshold": "5", "opening_stock": "10",
            "is_active": "on",
        })
        product = Product.objects.get(name="Philips 9W LED Bulb")
        self.assertRedirects(response, reverse("inventory:product_detail", args=[product.pk]))
        self.assertRegex(product.sku, r"^PHILIPS-\d{4,}$")
        self.assertEqual(product.current_stock, Decimal("10.000"))



class ProductCodeTests(TestCase):
    """One code, one product (D17); SKU fixed once saved, barcode fixed once filled in (D28)."""

    def setUp(self):
        self.manager = make_user("Manager")
        self.product = make_product(sku="PHI-1", stock="10")

    def form_data(self, product, **changes):
        data = {
            "name": product.name, "barcode": product.barcode, "category": product.category_id,
            "unit": product.unit, "cost_price": product.cost_price, "selling_price": product.selling_price,
            "reorder_threshold": product.reorder_threshold, "is_active": "on",
        }
        data.update(changes)
        return data

    def old_code(self, code="PHI-0"):
        """An old code from before D28, when a SKU could still change."""
        return ProductOldCode.objects.create(product=self.product, code=code)

    def test_sku_is_fixed_in_the_app_and_the_database(self):
        self.product.sku = "PHI-2"
        with self.assertRaisesMessage(ValidationError, "is fixed"):
            update_product(self.product, changed_by=self.manager)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=self.product.pk).update(sku="PHI-2")
        self.client.force_login(self.manager)
        page = self.client.get(reverse("inventory:product_edit", args=[self.product.pk])).content.decode()
        self.assertNotIn('name="sku"', page)
        self.assertIn("Fixed: a system code cannot be changed", page)

    def test_barcode_filled_in_once_then_fixed(self):
        self.client.force_login(self.manager)
        url = reverse("inventory:product_edit", args=[self.product.pk])
        self.client.post(url, self.form_data(self.product, barcode="8901234567890"))
        self.product.refresh_from_db()
        self.assertEqual(self.product.barcode, "8901234567890")
        self.client.post(url, self.form_data(self.product, barcode="1111111111111", selling_price="150"))
        self.product.refresh_from_db()
        self.assertEqual((self.product.barcode, self.product.selling_price), ("8901234567890", Decimal("150.00")))
        for barcode in ("1111111111111", ""):
            with self.subTest(barcode=barcode), self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.filter(pk=self.product.pk).update(barcode=barcode)
        self.product.barcode = ""
        with self.assertRaisesMessage(ValidationError, "is fixed"):
            update_product(self.product, changed_by=self.manager)

    def test_old_label_still_scans(self):
        self.old_code()
        self.assertEqual(find_product("phi-0"), self.product)
        self.client.force_login(make_user("Cashier"))
        self.client.post(reverse("sales:pos_scan"), {"q": "PHI-0"})
        self.assertTrue(CounterCartLine.objects.filter(product=self.product).exists())

    def test_old_code_blocks_other_products_until_removed(self):
        old = self.old_code()
        other = make_product(sku="BULB-1")
        form = ProductForm(instance=other, data=self.form_data(other, barcode="PHI-0"))
        self.assertIn("old code of", form.errors["barcode"][0])
        remove_old_code(old, removed_by=self.manager)
        self.assertIsNone(find_product("PHI-0"))  # old labels stop scanning
        self.assertTrue(ProductForm(instance=other, data=self.form_data(other, barcode="PHI-0")).is_valid())

    def test_database_enforces_one_code_one_product(self):
        self.old_code()
        other = make_product(sku="BULB-1")
        for barcode in ("PHI-1", "phi-0"):
            with self.subTest(barcode), self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.filter(pk=other.pk).update(barcode=barcode)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_product(sku="phi-0")

    def test_records_cannot_be_rewritten(self):
        ProductSkuHistory.objects.create(product=self.product, old_sku="PHI-0", new_sku="PHI-1")
        old = self.old_code()
        for attempt in (
            lambda: ProductSkuHistory.objects.update(old_sku="X"),
            lambda: ProductSkuHistory.objects.all().delete(),
            lambda: ProductOldCode.objects.filter(pk=old.pk).update(code="X"),
            lambda: ProductOldCode.objects.filter(pk=old.pk).delete(),
        ):
            with self.assertRaises(IntegrityError), transaction.atomic():
                attempt()
        remove_old_code(old, removed_by=self.manager)
        with self.assertRaisesMessage(ValidationError, "already removed"):
            remove_old_code(old, removed_by=self.manager)

    def test_only_managers_remove_old_codes_and_it_is_audited(self):
        old = self.old_code()
        url = reverse("inventory:old_code_remove", args=[self.product.pk, old.pk])
        self.client.force_login(make_user("Cashier"))
        self.client.post(url)
        old.refresh_from_db()
        self.assertTrue(old.is_active)
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post(url), reverse("inventory:product_detail", args=[self.product.pk]))
        old.refresh_from_db()
        self.assertEqual(old.removed_by, self.manager)
        entry = AuditLog.objects.filter(table_name="inventory_productoldcode", action="U").latest("chain_seq")
        self.assertEqual(entry.app_user_id, self.manager.pk)

    def test_product_page_shows_old_codes_and_history(self):
        ProductSkuHistory.objects.create(product=self.product, old_sku="PHI-0", new_sku="PHI-1")
        old = self.old_code()
        self.client.force_login(self.manager)
        page = self.client.get(reverse("inventory:product_detail", args=[self.product.pk])).content.decode()
        self.assertIn("Old Codes &amp; System Code History", page)
        self.assertInHTML('<dd class="mt-1 font-mono font-semibold text-slate-900">PHI-1</dd>', page)  # Product Information
        self.assertIn(reverse("inventory:old_code_remove", args=[self.product.pk, old.pk]), page)

    def test_old_bill_shows_sku_of_its_day(self):
        from datetime import timedelta

        from django.utils import timezone

        line = sell(self.manager, self.product).items.get()
        ProductSkuHistory.objects.create(  # a change from before D28, after this bill
            product=self.product, old_sku="PHI-0", new_sku="PHI-1", changed_at=timezone.now() + timedelta(seconds=1),
        )
        self.assertEqual(line.sku_at_sale, "PHI-0")
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("sales:sale_detail", args=[line.sale_id])), "PHI-0")

    def test_integrity_check_covers_codes(self):
        from core.integrity import verify_all

        self.old_code()
        self.assertEqual(verify_all().problems, [])


class VendorCodeTests(TestCase):
    """The supplier's own code (D28): optional, may repeat, found by search, shown only when filled."""

    def setUp(self):
        self.manager = make_user("Manager")
        self.tee = make_product(name="Rijalco Single Tee 110 mm", vendor_code="RJ-ST-110", stock="5")
        self.plain = make_product(name="Rijalco Single Tee 75 mm", stock="5")

    def test_search_finds_it_everywhere(self):
        self.assertEqual(list(search_products(Product.objects.all(), "rj-st")), [self.tee])
        self.assertEqual(set(search_products(Product.objects.all(), "rijalco tee")), {self.tee, self.plain})  # by name
        self.assertEqual(list(search_products(Product.objects.all(), "RJ-ST-110"))[0], self.tee)  # exact code first
        self.client.force_login(make_user("Cashier"))
        pos = self.client.get(reverse("sales:pos_search"), {"q": "rj-st-110"}).json()["results"]
        self.assertEqual((pos[0]["id"], pos[0]["vendor_code"]), (self.tee.pk, "RJ-ST-110"))
        listing = self.client.get(reverse("inventory:product_search"), {"q": "rj-st"}).json()["results"]
        self.assertEqual([r["vendor_code"] for r in listing], ["RJ-ST-110"])

    def test_may_repeat_and_is_not_a_scan_code(self):
        twin = make_product(vendor_code="RJ-ST-110")
        self.assertEqual(twin.vendor_code, "RJ-ST-110")
        self.assertIsNone(find_product("RJ-ST-110"))  # a scan never picks one of several

    def test_shown_only_when_filled_in(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("inventory:product_detail", args=[self.tee.pk])), "SKU Code")
        self.assertNotContains(self.client.get(reverse("inventory:product_detail", args=[self.plain.pk])), "SKU Code")

    def test_entered_on_the_form_and_editable(self):
        self.client.force_login(self.manager)
        self.client.post(reverse("inventory:product_edit", args=[self.plain.pk]), {
            "name": self.plain.name, "barcode": "", "vendor_code": "  RJ  ST  75 ", "category": self.plain.category_id,
            "unit": "pcs", "cost_price": "1", "selling_price": "2", "reorder_threshold": "0", "is_active": "on",
        })
        self.plain.refresh_from_db()
        self.assertEqual(self.plain.vendor_code, "RJ ST 75")


class AddAnotherSizeTests(TestCase):
    def setUp(self):
        self.manager = make_user("Manager")
        self.source = make_product(name="Rijalco Single Tee 110 mm", sku="RIJALCO-555", brand="Rijalco",
                                   price="648.00", cost="500.00")

    def test_form_is_filled_from_the_product(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("inventory:product_create"), {"copy": self.source.pk})
        self.assertContains(response, "Duplicate Product")  # D38
        form = response.context["form"]
        self.assertEqual(
            (form.initial["name"], form.initial["sku_name"], form.initial["brand"], form.initial["selling_price"]),
            ("Rijalco Single Tee 110 mm", "RIJALCO", "Rijalco", Decimal("648.00")),
        )
        self.assertNotIn("barcode", form.initial)

    def test_new_size_gets_its_own_number(self):
        self.client.force_login(self.manager)
        self.client.post(reverse("inventory:product_create") + f"?copy={self.source.pk}", {
            "name": "Rijalco Single Tee 160 mm", "sku_name": "RIJALCO", "category": self.source.category_id,
            "brand": "Rijalco", "unit": "pcs", "cost_price": "1100", "selling_price": "1415", "reorder_threshold": "0",
            "is_active": "on",
        })
        new = Product.objects.get(name="Rijalco Single Tee 160 mm")
        self.assertRegex(new.sku, r"^RIJALCO-\d{4,}$")
        self.assertEqual(new.selling_price, Decimal("1415.00"))

    def test_button_on_the_product_page(self):
        self.client.force_login(self.manager)
        page = self.client.get(reverse("inventory:product_detail", args=[self.source.pk]))
        self.assertContains(page, f"{reverse('inventory:product_create')}?copy={self.source.pk}")

    def post(self, name, url=None):
        return self.client.post(url or reverse("inventory:product_create"), {
            "name": name, "category": self.source.category_id, "brand": "Rijalco", "unit": "pcs",
            "cost_price": "1", "selling_price": "2", "reorder_threshold": "0", "is_active": "on",
        })

    def test_a_name_that_already_exists_is_refused_however_it_is_spelled(self):
        self.client.force_login(self.manager)
        for name in ("Rijalco Single Tee 110 mm", "rijalco  single tee 110mm"):
            with self.subTest(name=name):
                self.assertContains(self.post(name), "Rijalco Single Tee 110 mm (RIJALCO-555) already exists")
        self.assertEqual(Product.objects.count(), 1)
        self.post("Nepatop Single Tee 110 mm")
        self.assertEqual(Product.objects.count(), 2)

    def test_a_hidden_product_with_that_name_says_where_it_is(self):
        Product.objects.filter(pk=self.source.pk).update(is_active=False)
        self.client.force_login(self.manager)
        self.assertContains(self.post("Rijalco Single Tee 110 mm"), "Status: Inactive")

    def test_editing_a_product_keeps_its_own_name(self):
        self.client.force_login(self.manager)
        self.post("Rijalco Single Tee 110 mm", reverse("inventory:product_edit", args=[self.source.pk]))
        self.source.refresh_from_db()
        self.assertEqual(self.source.cost_price, Decimal("1.00"))


class PriceChangeTests(TestCase):
    def setUp(self):
        self.manager = make_user("Manager")
        self.paint = make_product(name="Berger Walmasta P0 1 L", brand="Berger", price="420.00", cost="420.00")
        self.tub = make_product(name="Berger Walmasta P0 20 L", brand="Berger", price="6796.00", cost="6796.00")
        self.other = make_product(name="Rijalco Coupler 50 mm", brand="Rijalco", price="79.00", cost="0")
        from .services import save_pack

        self.box = save_pack(self.paint, name="case", contains="12", selling_price="4800")

    def test_preview_saves_nothing_then_apply(self):
        self.client.force_login(self.manager)
        url = reverse("inventory:price_change")
        preview = self.client.get(url, {"q": "berger", "mode": "change", "percent": "5", "target": "selling", "round_to": "1",
                                        "packs": "on"})
        self.assertEqual(preview.context["preview_count"], 2)
        self.assertContains(preview, "441.00")  # 420 + 5%
        self.paint.refresh_from_db()
        self.assertEqual(self.paint.selling_price, Decimal("420.00"))
        response = self.client.post(url, {"q": "berger", "mode": "change", "percent": "5", "target": "selling",
                                          "round_to": "1", "packs": "on", "apply": "1"})
        self.assertRedirects(response, reverse("inventory:product_list") + "?q=berger&category=&stock=&status=")
        self.paint.refresh_from_db()
        self.tub.refresh_from_db()
        self.other.refresh_from_db()
        self.box.refresh_from_db()
        self.assertEqual((self.paint.selling_price, self.paint.cost_price), (Decimal("441.00"), Decimal("420.00")))
        self.assertEqual(self.tub.selling_price, Decimal("7136.00"))  # 7135.80 rounded up
        self.assertEqual(self.other.selling_price, Decimal("79.00"))  # not in the list
        self.assertEqual(self.box.selling_price, Decimal("5040.00"))  # case moves too
        entry = AuditLog.objects.filter(table_name="inventory_product", action="U").latest("chain_seq")
        self.assertEqual(entry.app_user_id, self.manager.pk)

    def test_markup_on_dealer_prices(self):
        changed = change_prices([self.paint, self.tub], mode="markup", percent=15, amount=0, round_to="10",
                                packs=False, changed_by=self.manager)
        self.assertEqual(changed, 2)
        self.paint.refresh_from_db()
        self.box.refresh_from_db()
        self.assertEqual((self.paint.cost_price, self.paint.selling_price), (Decimal("420.00"), Decimal("490.00")))
        self.assertEqual(self.box.selling_price, Decimal("4800.00"))

    def test_cost_and_selling_and_no_negative_prices(self):
        change_prices([self.other], mode="change", percent=0, amount=-9, target="both", changed_by=self.manager)
        self.other.refresh_from_db()
        self.assertEqual((self.other.selling_price, self.other.cost_price), (Decimal("70.00"), Decimal("0.00")))
        with self.assertRaisesMessage(ValidationError, "below 0"):
            change_prices([self.other], mode="change", percent=-200, amount=0, changed_by=self.manager)

    def test_only_managers(self):
        self.client.force_login(make_user("Cashier"))
        self.client.post(reverse("inventory:price_change"), {"q": "berger", "percent": "50", "apply": "1"})
        self.paint.refresh_from_db()
        self.assertEqual(self.paint.selling_price, Decimal("420.00"))
        self.client.force_login(self.manager)
        listing = self.client.get(reverse("inventory:product_list"), {"q": "berger"})
        self.assertContains(listing, reverse("inventory:price_change") + "?q=berger")


class CategoryStatusAndRemoveTests(TestCase):
    """Status dropdown and Remove on the Categories page."""

    def setUp(self):
        self.cables = make_product().category  # "Test Category", with one product
        self.empty = Category.objects.create(name="Old Stuff")

    def test_manager_switches_status_from_the_dropdown(self):
        self.client.force_login(make_user("Manager"))
        page = self.client.get(reverse("inventory:category_list"))
        self.assertContains(page, reverse("inventory:category_status", args=[self.cables.pk]))
        self.assertNotContains(page, reverse("inventory:category_delete", args=[self.empty.pk]))  # owner only
        self.client.post(reverse("inventory:category_status", args=[self.cables.pk]), {"is_active": "0"})
        self.cables.refresh_from_db()
        self.assertFalse(self.cables.is_active)
        self.client.post(reverse("inventory:category_status", args=[self.cables.pk]), {"is_active": "1"})
        self.cables.refresh_from_db()
        self.assertTrue(self.cables.is_active)
        self.client.post(reverse("inventory:category_delete", args=[self.empty.pk]))
        self.assertTrue(Category.objects.filter(pk=self.empty.pk).exists())

    def test_cashier_cannot_change_status(self):
        self.client.force_login(make_user("Cashier"))
        self.client.post(reverse("inventory:category_status", args=[self.cables.pk]), {"is_active": "0"})
        self.cables.refresh_from_db()
        self.assertTrue(self.cables.is_active)

    def test_owner_removes_only_a_category_without_products(self):
        self.client.force_login(make_user(superuser=True))
        response = self.client.post(reverse("inventory:category_delete", args=[self.cables.pk]), follow=True)
        self.assertContains(response, "still has 1 product")
        self.assertTrue(Category.objects.filter(pk=self.cables.pk).exists())
        self.client.post(reverse("inventory:category_delete", args=[self.empty.pk]))
        self.assertFalse(Category.objects.filter(pk=self.empty.pk).exists())


class CategoryQuickAddTests(TestCase):
    """Category added from the product form without leaving it (D19)."""

    url = reverse_lazy("inventory:category_quick_add")

    def setUp(self):
        self.manager = make_user("Manager")
        self.client.force_login(self.manager)

    def test_manager_adds_category_and_it_is_audited(self):
        response = self.client.post(self.url, {"name": "  Solar   Panels "})
        self.assertEqual(response.status_code, 201)
        category = Category.objects.get(pk=response.json()["id"])
        self.assertEqual((category.name, category.is_active, response.json()["created"]), ("Solar Panels", True, True))
        entry = AuditLog.objects.filter(table_name="inventory_category", action="I").latest("chain_seq")
        self.assertEqual(entry.app_user_id, self.manager.pk)

    def test_same_name_any_case_returns_the_existing_one(self):
        existing = Category.objects.create(name="Electrical Cables")
        body = self.client.post(self.url, {"name": "electrical cables"}).json()
        self.assertEqual((body["id"], body["created"]), (existing.pk, False))
        self.assertEqual(Category.objects.filter(name__iexact="electrical cables").count(), 1)

    def test_turned_off_category_is_not_added_again(self):
        Category.objects.create(name="Old Stock", is_active=False)
        response = self.client.post(self.url, {"name": "old stock"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("turned off", response.json()["error"])

    def test_empty_name_refused(self):
        self.assertEqual(self.client.post(self.url, {"name": "   "}).status_code, 400)

    def test_cashier_cannot_add_and_get_is_refused(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.force_login(make_user("Cashier"))
        self.assertEqual(self.client.post(self.url, {"name": "Tools"}).status_code, 403)
        self.assertFalse(Category.objects.filter(name="Tools").exists())

    def test_product_form_has_searchable_category_with_add(self):
        page = self.client.get(reverse("inventory:product_create")).content.decode()
        self.assertIn("data-searchable", page)
        self.assertIn(f'data-add-url="{self.url}"', page)
        self.assertIn("js/searchable-select.js", page)

from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse, reverse_lazy

from barcodes.products import find_product
from core.db import ledger_transaction
from core.models import AuditLog
from core.testing import make_product, make_user, sell
from sales.models import CounterCartLine

from .forms import ProductForm
from .models import Category, Product, ProductOldCode, ProductSkuHistory, StockMovement
from .search import normalize, search_products
from .services import record_movement, remove_old_code, update_product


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

    def test_sku_with_spaces_rejected_by_form_and_database(self):
        form = ProductForm(data={"name": "X", "sku": "AB 12", "category": self.cables.pk, "unit": "pcs",
                                 "cost_price": "1", "selling_price": "1", "reorder_threshold": "0"})
        self.assertFalse(form.is_valid())
        self.assertIn("sku", form.errors)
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

    def test_whole_number_units_reject_fractions(self):
        piece = make_product(stock="5")
        with self.assertRaises(ValidationError):
            piece.record_stock_movement(movement_type="DAMAGED", quantity_change="-0.5", reason="x")
        with self.assertRaises(IntegrityError), ledger_transaction():
            StockMovement.objects.create(product=piece, movement_type="DAMAGED", quantity_change=Decimal("-0.5"), reason="x")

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
            "name": "LED Bulb 9W", "sku": "led-9w", "category": self.product.category_id, "unit": "pcs",
            "cost_price": "90", "selling_price": "120", "reorder_threshold": "10", "opening_stock": "50",
            "is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        bulb = Product.objects.get(sku="LED-9W")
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
        self.assertEqual(Product.objects.count(), 937)  # 938 sizes, one has no readable price
        tee = Product.objects.get(name="Rijalco Single Y 75 mm")
        self.assertEqual((tee.selling_price, tee.cost_price, tee.current_stock, tee.brand),
                         (Decimal("483.00"), Decimal("0.00"), Decimal("0.000"), "Rijalco"))
        self.assertEqual([(p.name, p.contains, p.selling_price) for p in tee.packs.all()], [("ctn", Decimal("25.000"), Decimal("12075.00"))])
        paint = Product.objects.get(name="Berger Weathercoat Long Life 12 White/P0 0.9/1 L")
        self.assertEqual((paint.cost_price, paint.selling_price, paint.category.name),
                         (Decimal("1233.00"), Decimal("1233.00"), "Exterior Emulsion"))  # dealer price = cost
        self.assertFalse(Product.objects.filter(name="Berger Weathercoat Champ Yellow 0.9/1 L").exists())  # "-" on the list
        self.assertFalse(StockMovement.objects.exists())
        out = StringIO()
        call_command("load_price_lists", stdout=out)
        self.assertEqual(Product.objects.count(), 937)
        self.assertIn("0 products created", out.getvalue())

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
            "Berger Popular 01", "All Products",
        ])
        self.assertEqual(wb["All Products"].max_row, 939)  # header + 938 sizes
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

    def test_number_typed_by_hand_is_skipped(self):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute("SELECT nextval('inventory_product_sku_seq')")
            n = cursor.fetchone()[0]
        make_product(sku=f"RATHI-{n + 1}")
        self.assertEqual(make_product(sku="", name="Rathi Wire").sku, f"RATHI-{n + 2}")

    def test_typed_sku_is_kept(self):
        self.assertEqual(make_product(sku="my-code-1", name="Philips").sku, "MY-CODE-1")

    def test_add_product_screen_with_empty_sku(self):
        self.client.force_login(make_user("Manager"))
        category = Category.objects.create(name="Lighting")
        response = self.client.post(reverse("inventory:product_create"), {
            "name": "Philips 9W LED Bulb", "sku": "", "barcode": "", "category": category.pk, "unit": "pcs",
            "cost_price": "150", "selling_price": "195", "reorder_threshold": "5", "opening_stock": "10",
            "is_active": "on",
        })
        product = Product.objects.get(name="Philips 9W LED Bulb")
        self.assertRedirects(response, reverse("inventory:product_detail", args=[product.pk]))
        self.assertRegex(product.sku, r"^PHILIPS-\d{4,}$")
        self.assertEqual(product.current_stock, Decimal("10.000"))



class ProductCodeTests(TestCase):
    """One code, one product; SKU editable any time, every change kept (D17)."""

    def setUp(self):
        self.manager = make_user("Manager")
        self.product = make_product(sku="PHI-1", stock="10")

    def change_sku(self, product, sku, user=None):
        product.sku = sku
        return update_product(product, changed_by=user or self.manager)

    def test_sku_editable_after_sales_and_logged(self):
        sell(self.manager, self.product)
        self.change_sku(self.product, "PHI-2")
        change = ProductSkuHistory.objects.get(product=self.product)
        self.assertEqual((change.old_sku, change.new_sku, change.changed_by), ("PHI-1", "PHI-2", self.manager))
        self.assertTrue(self.product.old_codes.get(code="PHI-1").is_active)

    def test_old_label_still_scans(self):
        self.change_sku(self.product, "PHI-2")
        self.assertEqual(find_product("phi-1"), self.product)
        self.client.force_login(make_user("Cashier"))
        self.client.post(reverse("sales:pos_scan"), {"q": "PHI-1"})
        self.assertTrue(CounterCartLine.objects.filter(product=self.product).exists())

    def test_old_code_blocks_other_products_until_removed(self):
        self.change_sku(self.product, "PHI-2")
        other = make_product(sku="BULB-1")
        form = ProductForm(instance=other, data=self.form_data(other, sku="PHI-1"))
        self.assertIn("old code of", form.errors["sku"][0])
        remove_old_code(self.product.old_codes.get(code="PHI-1"), removed_by=self.manager)
        self.assertIsNone(find_product("PHI-1"))  # old labels stop scanning
        self.change_sku(other, "PHI-1")
        self.assertEqual(find_product("PHI-1"), other)

    def form_data(self, product, **changes):
        data = {
            "name": product.name, "sku": product.sku, "barcode": product.barcode, "category": product.category_id,
            "unit": product.unit, "cost_price": product.cost_price, "selling_price": product.selling_price,
            "reorder_threshold": product.reorder_threshold, "is_active": "on",
        }
        data.update(changes)
        return data

    def test_taking_back_own_old_code(self):
        self.change_sku(self.product, "PHI-2")
        self.change_sku(self.product, "PHI-1")
        self.assertFalse(self.product.old_codes.get(code="PHI-1").is_active)
        self.assertTrue(self.product.old_codes.get(code="PHI-2").is_active)
        self.assertEqual(ProductSkuHistory.objects.filter(product=self.product).count(), 2)

    def test_database_enforces_one_code_one_product(self):
        self.change_sku(self.product, "PHI-2")
        other = make_product(sku="BULB-1", barcode="8901234567890")
        for change in ({"sku": "PHI-1"}, {"sku": "PHI-2"}, {"barcode": "phi-2"}):
            with self.subTest(change), self.assertRaises(IntegrityError), transaction.atomic():
                Product.objects.filter(pk=other.pk).update(**change)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=self.product.pk).update(sku="8901234567890")

    def test_change_outside_the_app_is_recorded_too(self):
        Product.objects.filter(pk=self.product.pk).update(sku="PHI-9")
        change = ProductSkuHistory.objects.get(product=self.product)
        self.assertEqual((change.old_sku, change.changed_by), ("PHI-1", None))

    def test_records_cannot_be_rewritten(self):
        self.change_sku(self.product, "PHI-2")
        old = self.product.old_codes.get(code="PHI-1")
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
        self.change_sku(self.product, "PHI-2")
        old = self.product.old_codes.get(code="PHI-1")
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
        self.change_sku(self.product, "PHI-2")
        self.client.force_login(self.manager)
        page = self.client.get(reverse("inventory:product_detail", args=[self.product.pk])).content.decode()
        self.assertIn("Old Codes &amp; SKU History", page)
        self.assertInHTML('<dd class="mt-1 font-mono font-semibold text-slate-900">PHI-2</dd>', page)  # Product Information
        self.assertIn(reverse("inventory:old_code_remove", args=[self.product.pk, self.product.old_codes.get().pk]), page)

    def test_integrity_check_covers_codes(self):
        from core.integrity import verify_all

        self.change_sku(self.product, "PHI-2")
        self.assertEqual(verify_all().problems, [])


class OldBillSkuTests(TransactionTestCase):
    """Sale and SKU change in separate transactions, as in real use (now() differs)."""

    def test_old_bill_shows_sku_of_its_day(self):
        manager = make_user("Manager")
        product = make_product(sku="PHI-1", stock="10")
        old_line = sell(manager, product).items.get()
        product.sku = "PHI-2"
        update_product(product, changed_by=manager)
        new_line = sell(manager, product).items.get()
        self.assertEqual(old_line.sku_at_sale, "PHI-1")
        self.assertEqual(new_line.sku_at_sale, "PHI-2")
        self.client.force_login(manager)
        self.assertContains(self.client.get(reverse("sales:sale_detail", args=[old_line.sale_id])), "PHI-1")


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

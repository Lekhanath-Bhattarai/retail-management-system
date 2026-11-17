"""The barcodes app wired into this shop: products, POS, roles and database rules (D16)."""

from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse

from core.models import AuditLog
from core.testing import make_product, make_user
from inventory.forms import ProductForm
from inventory.models import Product
from inventory.services import update_product

from .helpers import box_photo

EAN = "4006381333931"


class BarcodeRulesTests(TestCase):
    def test_barcode_unique_but_empty_allowed_many_times(self):
        make_product(barcode=EAN)
        make_product()
        make_product()  # several products without a barcode are fine
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_product(barcode=EAN)

    def test_database_refuses_spaces(self):
        product = make_product()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=product.pk).update(barcode="12 34")

    def form(self, product=None, **data):
        values = {
            "name": "LED Bulb", "sku": "LED-NEW", "barcode": "", "category": make_product().category.pk,
            "unit": "pcs", "cost_price": "80", "selling_price": "100", "reorder_threshold": "0", "is_active": "on",
        }
        values.update(data)
        return ProductForm(data=values, instance=product)

    def test_form_refuses_duplicates_and_sku_clashes(self):
        other = make_product(sku="CAB-1", barcode=EAN)
        self.assertIn("already the barcode of", self.form(barcode=EAN).errors["barcode"][0])
        self.assertIn("system code of", self.form(barcode="cab-1").errors["barcode"][0])
        # Saving a product with its own barcode is not a clash.
        self.assertTrue(self.form(other, sku="CAB-1", barcode=EAN).is_valid())

    def test_app_role_may_write_barcode_but_not_stock(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'rms_app'")
            if not cursor.fetchone():
                self.skipTest("rms_app role not present")
            for column, allowed in [("barcode", True), ("name", True), ("current_stock", False), ("created_at", False)]:
                cursor.execute("SELECT has_column_privilege('rms_app', 'inventory_product', %s, 'UPDATE')", [column])
                self.assertEqual(cursor.fetchone()[0], allowed, column)

    def test_barcode_change_is_audited(self):
        owner = make_user(superuser=True)
        product = make_product()
        product.barcode = EAN
        update_product(product, changed_by=owner)
        entry = AuditLog.objects.filter(table_name="inventory_product", action="U").latest("chain_seq")
        self.assertEqual(entry.new_data["barcode"], EAN)
        self.assertEqual(entry.app_user_id, owner.pk)


class ScanTests(TestCase):
    def setUp(self):
        self.cashier = make_user("Cashier")
        self.client.force_login(self.cashier)
        self.product = make_product(stock="5", barcode=EAN, sku="SW-ANC-6A1W")

    def cart(self):
        """The shared counter cart (D21): {product id as text: {"quantity": ...}}."""
        from sales.models import CounterCartLine

        return {str(line.product_id): {"quantity": line.quantity} for line in CounterCartLine.objects.all()}

    def test_pos_scan_adds_one_each_time(self):
        url = reverse("sales:pos_scan")
        self.assertRedirects(self.client.post(url, {"q": EAN}), reverse("sales:pos_counter"))
        self.client.post(url, {"q": EAN})
        self.assertEqual(Decimal(self.cart()[str(self.product.pk)]["quantity"]), 2)

    def test_pos_scan_sku_ignores_case(self):
        self.client.post(reverse("sales:pos_scan"), {"q": "sw-anc-6a1w"})
        self.assertIn(str(self.product.pk), self.cart())

    def test_pos_text_search_is_a_normal_search(self):
        response = self.client.post(reverse("sales:pos_scan"), {"q": "Test"})
        self.assertRedirects(response, reverse("sales:pos_counter") + "?q=Test")
        self.assertEqual(self.cart(), {})

    def test_pos_scan_is_post_only(self):
        self.assertEqual(self.client.get(reverse("sales:pos_scan"), {"q": EAN}).status_code, 405)

    def test_inactive_product_is_not_found(self):
        Product.objects.filter(pk=self.product.pk).update(is_active=False)
        self.client.post(reverse("sales:pos_scan"), {"q": EAN})
        self.assertEqual(self.cart(), {})

    def test_product_search_opens_scanned_product(self):
        response = self.client.get(reverse("inventory:product_list"), {"q": EAN})
        self.assertRedirects(response, reverse("inventory:product_detail", args=[self.product.pk]))

    def test_lookup(self):
        response = self.client.get(reverse("barcodes:lookup"), {"code": EAN})
        self.assertEqual(response.json()["match"]["code"], "SW-ANC-6A1W")
        self.assertEqual(self.client.get(reverse("barcodes:lookup"), {"code": "nope"}).status_code, 404)

    def test_photo_with_barcode_finds_product(self):
        response = self.client.post(reverse("barcodes:photo_find"), {"photo": box_photo(code=EAN)})
        self.assertEqual(response.json()["match"]["id"], self.product.pk)

    def test_live_frame_finds_product_without_reading_text(self):
        """Windows and iPhone browsers send camera frames; the server reads only barcodes."""
        from unittest import mock

        url = reverse("barcodes:frame_find")
        with mock.patch("barcodes.reader.read_text") as read_text:
            found = self.client.post(url, {"photo": box_photo(code=EAN)}).json()
            self.assertEqual((found["barcode"], found["match"]["id"]), (EAN, self.product.pk))
            nothing = self.client.post(url, {"photo": box_photo(code=None)}).json()
            self.assertEqual(nothing, {"barcode": "", "match": None})
        read_text.assert_not_called()
        unknown = self.client.post(url, {"photo": box_photo(code="5901234123457")}).json()
        self.assertEqual((unknown["barcode"], unknown["match"]), ("5901234123457", None))
        self.assertEqual(self.client.post(url).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 405)


class ManagerOnlyTests(TestCase):
    def setUp(self):
        self.product = make_product(stock="3", barcode=EAN)

    def test_cashier_prints_labels_but_a_user_without_a_role_cannot(self):
        self.client.force_login(make_user("Cashier"))  # cashiers print labels since D37
        self.assertEqual(self.client.get(reverse("barcodes:labels"), {"ids": self.product.pk}).status_code, 200)
        self.client.force_login(make_user())
        self.assertEqual(self.client.get(reverse("barcodes:labels"), {"ids": self.product.pk}).status_code, 403)

    def test_manager_prints_labels(self):
        self.client.force_login(make_user("Manager"))
        response = self.client.get(reverse("barcodes:labels"), {"ids": self.product.pk, "per_stock": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode().count('class="label"'), 3)  # one per item in stock
        self.assertContains(response, "NPR 100.00")

    def test_sticker_settings(self):
        self.client.force_login(make_user("Manager"))
        other = make_product(stock="5")
        url = reverse("barcodes:labels")
        ids = f"{self.product.pk},{other.pk}"

        def page(**params):
            return self.client.get(url, {"ids": ids, **params}).content.decode()

        each = page(mode="each", **{f"q_{self.product.pk}": "2", f"q_{other.pk}": "0"})
        self.assertEqual(each.count('class="label"'), 2)  # 0 leaves a product out
        used = page(skip="4")  # 4 stickers already peeled off the sheet
        self.assertEqual(used.count('class="label empty used"'), 4)
        self.assertEqual(used.count('class="label empty"'), 24 - 4 - 2)
        custom = page(layout="custom", cw="100", ch="50", ckind="sheet")
        self.assertIn("--cols: 2; --rows: 5; --w: 100mm; --h: 50mm", custom)
        roll = page(layout="custom", cw="40", ch="30", ckind="roll")
        self.assertIn("size: 40mm 30mm", roll)
        # A roll with 2 stickers side by side (Xprinter XP-365B rolls): one row is one page (D47).
        two = page(layout="custom", cw="38", ch="25", ckind="roll", across="2", gap="2", copies="3")
        self.assertIn("size: 78mm 25mm", two)  # 38 + 2 + 38
        self.assertIn("--cols: 2;", two)
        self.assertEqual(two.count('<section class="page"'), 3)  # 2 products x 3 = 6 stickers, 2 per row
        odd = page(layout="custom", cw="38", ch="25", ckind="roll", across="2", gap="2", mode="each",
                   **{f"q_{self.product.pk}": "1", f"q_{other.pk}": "0"})
        self.assertEqual(odd.count('class="label empty"'), 1)  # the right-hand sticker of the last row stays blank
        self.assertIn("size: 38mm 25mm", page(layout="custom", cw="38", ch="25", ckind="roll", across="1", gap="5"))
        turned = page(layout="custom", cw="38", ch="25", ckind="roll", across="2", gap="2", turn="90")
        self.assertIn("size: 25mm 78mm", turned)  # a driver that turns the page turns it back
        self.assertIn(" turn-90", turned)
        self.assertNotIn("turn-90", page(turn="90"))  # only for label printer rolls, not A4 sheets
        hidden = page(price="0", code="0", text="big")
        self.assertIn("hide-price hide-code big-text", hidden)
        self.assertEqual(page(skip="999").count("label empty used"), 23)  # at most the whole sheet but one
        self.assertIn("--w: 50mm", page(layout="custom", cw="nan"))

    def test_fill_from_photo_is_gone(self):
        self.client.force_login(make_user("Manager"))
        self.assertEqual(self.client.post("/barcodes/photo/read/", {"photo": box_photo()}).status_code, 404)

    def test_pages_show_barcode_tools(self):
        self.client.force_login(make_user("Manager"))
        detail = self.client.get(reverse("inventory:product_detail", args=[self.product.pk])).content.decode()
        self.assertIn(EAN, detail)
        self.assertIn("<svg", detail)
        self.assertIn(reverse("barcodes:labels"), detail)
        form = self.client.get(reverse("inventory:product_create")).content.decode()
        self.assertNotIn("data-photo-assist", form)  # "Fill from a photo" removed at the owner's request
        self.assertIn('data-barcode-scan="fill"', form)
        pos = self.client.get(reverse("sales:pos_counter")).content.decode()
        self.assertIn('data-barcode-scan="submit"', pos)
        self.assertIn("barcodes/scanner.js", pos)

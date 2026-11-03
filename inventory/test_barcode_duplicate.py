"""Shop barcodes made by the cashier, the scannable barcode on the product page (D37), Duplicate (D38)."""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse

from barcodes.labels import is_valid_ean13
from barcodes.products import find_product
from core.integrity import verify_all
from core.testing import make_product, make_user

from . import services
from .models import Product


class ShopBarcodeTests(TestCase):
    """Every product has a barcode from the start: the maker's, else the shop's own (D37)."""

    def setUp(self):
        self.cashier = make_user("Cashier")
        self.manager = make_user("Manager")
        self.switch = make_product(stock="10", name="Two-way Switch")

    def test_new_product_gets_a_valid_in_store_ean13_that_scans(self):
        code = self.switch.barcode
        self.assertEqual(code, services.shop_barcode(self.switch))
        self.assertTrue(code.startswith("20") and is_valid_ean13(code), code)
        self.assertEqual(code[2:12], f"{self.switch.pk:010d}")
        self.assertEqual(find_product(code), self.switch)
        self.assertTrue(verify_all().ok)

    def test_the_database_gives_the_same_number(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT inventory_shop_barcode(%s)", [self.switch.pk])
            self.assertEqual(cursor.fetchone()[0], self.switch.barcode)

    def test_a_makers_barcode_is_kept(self):
        boxed = make_product(barcode="8901234567890")
        self.assertEqual(boxed.barcode, "8901234567890")

    def test_makers_barcode_replaces_the_shop_one_and_old_labels_still_scan(self):
        shop = self.switch.barcode
        self.client.force_login(self.manager)
        form = self.client.get(reverse("inventory:product_edit", args=[self.switch.pk])).context["form"]
        self.assertFalse(form.fields["barcode"].disabled)
        self.switch.barcode = "8901234567890"
        services.update_product(self.switch, changed_by=self.manager)
        self.assertEqual(find_product("8901234567890"), self.switch)
        self.assertEqual(find_product(shop), self.switch)  # printed shop labels keep working
        self.switch.barcode = "8909999999997"
        with self.assertRaises(ValidationError):  # the maker's barcode is fixed (D28)
            services.update_product(self.switch, changed_by=self.manager)
        self.assertTrue(verify_all().ok)

    def test_shop_barcode_is_never_emptied_by_the_form(self):
        self.client.force_login(self.manager)
        data = {"name": self.switch.name, "barcode": "", "category": self.switch.category_id, "unit": self.switch.unit,
                "cost_price": "80", "selling_price": "100", "reorder_threshold": "0", "is_active": "on"}
        self.client.post(reverse("inventory:product_edit", args=[self.switch.pk]), data)
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.barcode, services.shop_barcode(self.switch))

    def test_database_refuses_changing_a_makers_barcode(self):
        boxed = make_product(barcode="8901234567890")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=boxed.pk).update(barcode="8909999999997")

    def test_product_page_barcode_and_print_label_for_the_cashier(self):
        self.client.force_login(self.cashier)
        page = self.client.get(reverse("inventory:product_detail", args=[self.switch.pk])).content.decode()
        # EAN-13 is 95 modules + 2 x 10 quiet zone = 115; 2 px each.
        self.assertIn('width="230" height="80"', page)
        self.assertIn(f'<span class="bc-barcode-text">{self.switch.barcode}</span>', page)
        self.assertIn("The shop's own barcode", page)
        self.assertNotIn("Generate Barcode", page)
        self.assertIn(f'{reverse("barcodes:labels")}?ids={self.switch.pk}', page)
        labels = self.client.get(reverse("barcodes:labels"), {"ids": self.switch.pk})
        self.assertContains(labels, self.switch.barcode)


class DuplicateTests(TestCase):
    def setUp(self):
        self.manager = make_user("Manager")
        self.tee = make_product(stock="40", name="CPVC Tee 1/2", price="20.00", cost="15.00", vendor_code="AS-T12")
        services.save_pack(self.tee, name="box", contains="50", selling_price="900")
        self.client.force_login(self.manager)

    def test_duplicate_button_and_filled_form(self):
        page = self.client.get(reverse("inventory:product_detail", args=[self.tee.pk])).content.decode()
        self.assertIn(f'{reverse("inventory:product_create")}?copy={self.tee.pk}', page)
        form = self.client.get(reverse("inventory:product_create"), {"copy": self.tee.pk}).content.decode()
        self.assertIn('value="CPVC Tee 1/2 (copy)"', form)
        self.assertIn('value="AS-T12"', form)
        self.assertIn(f'name="copy_units_from" value="{self.tee.pk}"', form)

    def test_copy_names_never_clash(self):
        self.assertEqual(services.copy_name("CPVC Tee 1/2"), "CPVC Tee 1/2 (copy)")
        make_product(name="CPVC Tee 1/2 (copy)")
        self.assertEqual(services.copy_name("CPVC Tee 1/2"), "CPVC Tee 1/2 (copy 2)")
        self.assertEqual(services.copy_name("CPVC Tee 1/2 (copy)"), "CPVC Tee 1/2 (copy 2)")

    def test_saving_copies_the_selling_units_at_the_new_price(self):
        self.client.post(reverse("inventory:product_create"), {
            "copy_units_from": self.tee.pk, "name": "CPVC Tee 3/4", "sku_name": "CPVC", "category": self.tee.category_id,
            "unit": self.tee.unit, "cost_price": "22.50", "selling_price": "30.00", "reorder_threshold": "0",
            "opening_stock": "0", "is_active": "on",
        })
        copy = Product.objects.get(name="CPVC Tee 3/4")
        self.assertNotEqual(copy.sku, self.tee.sku)
        self.assertEqual(copy.barcode, services.shop_barcode(copy))  # its own, never the original's
        self.assertEqual(copy.current_stock, Decimal("0"))
        box = copy.packs.get()
        self.assertEqual((box.name, box.contains, box.selling_price), ("box", Decimal("50.000"), Decimal("1350.00")))

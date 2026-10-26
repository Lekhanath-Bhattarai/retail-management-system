from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from core.db import ledger_transaction
from core.testing import make_product, make_user

from .forms import ProductForm
from .models import Category, Product, StockMovement
from .services import record_movement, update_product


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

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from .models import Category, Product, StockMovement


class InventoryModelTests(TestCase):
    def setUp(self):
        self.cables_cat = Category.objects.create(
            name="Electrical Cables",
            description="Wires and flexible cables",
        )
        self.product = Product.objects.create(
            name="Rathi 2.5 sq mm Flexible Copper Wire",
            sku="  cab-rathi-25  ",
            category=self.cables_cat,
            brand="Rathi",
            model_number="2.5MM-RED",
            unit=Product.Unit.METRE,
            cost_price=Decimal("42.50"),
            selling_price=Decimal("55.00"),
            reorder_threshold=Decimal("25.000"),
        )

    def test_sku_is_normalized_to_uppercase(self):
        self.assertEqual(self.product.sku, "CAB-RATHI-25")

    def test_duplicate_sku_is_rejected(self):
        with self.assertRaises(IntegrityError):
            Product.objects.create(
                name="Duplicate SKU Product",
                sku="cab-rathi-25",
                category=self.cables_cat,
                unit=Product.Unit.PIECE,
                cost_price=Decimal("10.00"),
                selling_price=Decimal("15.00"),
            )

    def test_fractional_stock_movements_and_low_stock_flag(self):
        # Record opening stock of 100.500 metres
        m1 = self.product.record_stock_movement(
            movement_type=StockMovement.MovementType.OPENING,
            quantity_change=Decimal("100.500"),
            reason="Initial opening balance",
        )
        self.assertEqual(self.product.current_stock, Decimal("100.500"))
        self.assertEqual(m1.previous_quantity, Decimal("0.000"))
        self.assertEqual(m1.new_quantity, Decimal("100.500"))
        self.assertFalse(self.product.is_low_stock)

        # Deduct 80.250 metres for a sale -> leaves 20.250 metres (below 25.000 threshold)
        m2 = self.product.record_stock_movement(
            movement_type=StockMovement.MovementType.SALE,
            quantity_change=Decimal("-80.250"),
            reason="Counter sale",
            reference="BILL-0001",
        )
        self.assertEqual(self.product.current_stock, Decimal("20.250"))
        self.assertEqual(m2.previous_quantity, Decimal("100.500"))
        self.assertEqual(m2.new_quantity, Decimal("20.250"))
        self.assertTrue(self.product.is_low_stock)

    def test_insufficient_stock_rolls_back_and_prevents_negative_stock(self):
        self.product.record_stock_movement(
            movement_type=StockMovement.MovementType.OPENING,
            quantity_change=Decimal("10.000"),
            reason="Initial stock",
        )

        with self.assertRaises(ValidationError):
            self.product.record_stock_movement(
                movement_type=StockMovement.MovementType.SALE,
                quantity_change=Decimal("-10.001"),
                reason="Oversell attempt",
            )

        self.product.refresh_from_db()
        self.assertEqual(self.product.current_stock, Decimal("10.000"))
        self.assertEqual(self.product.stock_movements.count(), 1)

    def test_movement_requires_non_zero_quantity_and_reason(self):
        with self.assertRaises(ValidationError):
            self.product.record_stock_movement(
                movement_type=StockMovement.MovementType.ADJUSTMENT,
                quantity_change=Decimal("0.000"),
                reason="Zero movement should fail",
            )

        with self.assertRaises(ValidationError):
            self.product.record_stock_movement(
                movement_type=StockMovement.MovementType.ADJUSTMENT,
                quantity_change=Decimal("5.000"),
                reason="   ",
            )
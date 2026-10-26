from decimal import Decimal

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.urls import reverse

from core.integrity import verify_all
from core.models import AuditLog
from core.testing import make_product, make_user, sell
from sales import services


class IntegrityCheckTests(TestCase):
    def setUp(self):
        self.owner = make_user(superuser=True)
        self.product = make_product(stock="10")
        sale = sell(self.owner, self.product, "2")
        services.void_sale(sale=sale, voided_by=self.owner, reason="test")
        sell(self.owner, self.product, "1", payment_method="CREDIT", customer_phone="9800000000")

    def test_clean_database_passes(self):
        report = verify_all()
        self.assertTrue(report.ok, report.problems)
        self.assertEqual(report.counts["sale"], 2)

    def _tamper(self, table, sql):
        """Simulate someone with owner/superuser rights switching the guards off."""
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
            cursor.execute(sql)
            cursor.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")

    def test_detects_edited_bill(self):
        self._tamper("sales_sale", "UPDATE sales_sale SET total_amount = total_amount - 1, subtotal = subtotal - 1")
        problems = " ".join(verify_all().problems)
        self.assertIn("[sale] row #1: row content does not match its hash", problems)

    def test_detects_deleted_payment(self):
        self._tamper("sales_payment", "DELETE FROM sales_payment WHERE chain_seq = 1")
        problems = " ".join(verify_all().problems)
        self.assertIn("[payment]", problems)
        self.assertIn("[sale]", problems)  # the bill no longer balances

    def test_detects_stock_written_outside_ledger(self):
        self._tamper(
            "inventory_product", f"UPDATE inventory_product SET current_stock = 99 WHERE id = {self.product.pk}"
        )
        self.assertIn("[stock]", " ".join(verify_all().problems))

    def test_detects_skipped_bill_number(self):
        self._tamper("core_documentsequence", "UPDATE core_documentsequence SET last_value = last_value + 1")
        self.assertIn("[bill numbers]", " ".join(verify_all().problems))


class AuditLogTests(TestCase):
    def setUp(self):
        self.manager = make_user("Manager")
        self.product = make_product(stock="5", price="100.00")

    def test_price_change_is_logged_with_user(self):
        self.client.force_login(self.manager)
        data = {
            "name": self.product.name, "sku": self.product.sku, "category": self.product.category_id,
            "brand": "", "model_number": "", "unit": "pcs", "cost_price": "80.00",
            "selling_price": "125.00", "reorder_threshold": "0", "description": "", "is_active": "on",
        }
        response = self.client.post(reverse("inventory:product_edit", args=[self.product.pk]), data)
        self.assertEqual(response.status_code, 302)
        entry = AuditLog.objects.filter(table_name="inventory_product", action="U").latest("chain_seq")
        self.assertEqual(entry.app_user_id, self.manager.pk)
        self.assertEqual(entry.old_data["selling_price"], 100.0)
        self.assertEqual(entry.new_data["selling_price"], 125.0)

    def test_stock_only_changes_are_not_audit_noise(self):
        owner = make_user(superuser=True)
        product_updates = AuditLog.objects.filter(table_name="inventory_product", action="U")
        before = product_updates.count()
        sell(owner, self.product, "1")
        self.assertEqual(product_updates.count(), before)  # the stock ledger already records it

    def test_password_hash_never_stored(self):
        user = make_user()
        user.set_password("another-secret-456")
        user.save()
        for entry in AuditLog.objects.filter(table_name="auth_user"):
            for data in (entry.old_data, entry.new_data):
                if data:
                    self.assertIn(data["password"], {"(hidden)", "(changed)"})

    def test_audit_log_is_append_only(self):
        entry = AuditLog.objects.first()
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditLog.objects.filter(pk=entry.pk).update(row_pk="x")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AuditLog.objects.filter(pk=entry.pk).delete()


class RolesTests(TestCase):
    def test_groups_exist_with_expected_powers(self):
        cashier, manager = make_user("Cashier"), make_user("Manager")
        self.assertTrue(cashier.has_perm("sales.add_sale"))
        self.assertFalse(cashier.has_perm("sales.void_sale"))
        self.assertFalse(cashier.has_perm("sales.view_reports"))
        self.assertTrue(manager.has_perm("sales.void_sale"))
        self.assertTrue(manager.has_perm("inventory.adjust_stock"))

    def test_cashier_blocked_with_message_not_error_page(self):
        cashier = make_user("Cashier")
        self.client.force_login(cashier)
        response = self.client.get(reverse("sales:sales_report"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "You do not have permission")

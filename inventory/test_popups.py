"""Edit and Adjust Stock open in a popup over the page (static/js/popup-form.js)."""

from django.test import TestCase
from django.urls import reverse

from core.integrity import verify_all
from core.testing import make_product, make_user

POPUP = {"HTTP_X_POPUP": "1"}


class PopupFormTests(TestCase):
    def setUp(self):
        self.manager = make_user("Manager")
        self.switch = make_product(stock="10", name="Two-way Switch")
        self.client.force_login(self.manager)
        self.adjust = reverse("inventory:stock_adjust", args=[self.switch.pk])
        self.edit = reverse("inventory:product_edit", args=[self.switch.pk])

    def edit_data(self, **changes):
        data = {"name": self.switch.name, "barcode": self.switch.barcode, "category": self.switch.category_id,
                "unit": self.switch.unit, "cost_price": "80", "selling_price": "100", "reorder_threshold": "0",
                "is_active": "on"}
        return {**data, **changes}

    def test_links_open_in_the_popup(self):
        detail = self.client.get(reverse("inventory:product_detail", args=[self.switch.pk])).content.decode()
        self.assertIn(f'data-popup href="{self.adjust}"', detail)
        self.assertIn(f'data-popup href="{self.edit}"', detail)
        listing = self.client.get(reverse("inventory:product_list")).content.decode()
        self.assertIn(f'data-popup href="{self.adjust}"', listing)
        self.assertIn(f'data-popup href="{self.edit}"', listing)
        self.assertIn("js/popup-form.js", listing)

    def test_popup_gets_the_form_alone_and_the_page_still_works(self):
        for url in (self.adjust, self.edit):
            popup = self.client.get(url, **POPUP).content.decode()
            self.assertIn("<form", popup)
            self.assertIn("csrfmiddlewaretoken", popup)
            self.assertIn("data-popup-close", popup)
            self.assertNotIn("<html", popup)
            self.assertIn("<html", self.client.get(url).content.decode())

    def test_adjust_in_the_popup(self):
        data = {"action": "ADD_PURCHASE", "quantity": "5", "reason": "Supplier delivery"}
        self.assertEqual(self.client.post(self.adjust, data, **POPUP).status_code, 204)
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.current_stock, 15)
        # The page reloads and shows what happened.
        page = self.client.get(reverse("inventory:product_list")).content.decode()
        self.assertIn("Stock updated for", page)
        self.assertTrue(verify_all().ok)

    def test_mistakes_come_back_into_the_popup(self):
        data = {"action": "SUB_ADJUSTMENT", "quantity": "50", "reason": "Count"}
        response = self.client.post(self.adjust, data, **POPUP)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("<html", response.content.decode())
        self.assertContains(response, "rounded-md border border-red-300")
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.current_stock, 10)

    def test_edit_in_the_popup(self):
        response = self.client.post(self.edit, self.edit_data(selling_price="120"), **POPUP)
        self.assertEqual(response.status_code, 204)
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.selling_price, 120)
        response = self.client.post(self.edit, self.edit_data(name=""), **POPUP)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("<html", response.content.decode())
        self.assertTrue(verify_all().ok)

    def test_without_permission_the_popup_is_not_shown(self):
        self.client.force_login(make_user("Cashier"))
        response = self.client.get(self.edit, **POPUP)
        self.assertNotEqual(response.status_code, 200)  # the script then opens the normal page

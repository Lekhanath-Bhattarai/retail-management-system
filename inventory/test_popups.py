"""Small changes in a popup over the page (static/js/popup-form.js, core.middleware.PopupMiddleware)."""

import re

from django.test import TestCase
from django.urls import reverse

from core.integrity import verify_all
from core.testing import make_product, make_user

POPUP = {"HTTP_X_POPUP": "1"}


def popup_links(html):
    return set(re.findall(r'data-popup(?:="go")?(?: data-popup-wide)? href="([^"]+)"', html))


class PopupPageTests(TestCase):
    """Edit, Adjust Stock, Add Product, Duplicate and a user's access: forms fetched into a popup."""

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
        self.assertLessEqual({self.adjust, self.edit, f"{reverse('inventory:product_create')}?copy={self.switch.pk}"},
                             popup_links(detail))
        listing = self.client.get(reverse("inventory:product_list")).content.decode()
        self.assertLessEqual({self.adjust, self.edit, reverse("inventory:product_create")}, popup_links(listing))
        self.assertIn('data-popup="go" data-popup-wide href="/products/add/"', listing)  # then the new product's page
        self.assertIn(f'data-popup data-popup-wide href="{self.edit}"', listing)  # product forms: the wide popup
        self.assertIn("js/popup-form.js", listing)

    def test_the_form_pages_mark_what_the_popup_shows(self):
        for url in (self.adjust, self.edit, reverse("inventory:product_create")):
            page = self.client.get(url, **POPUP).content.decode()
            self.assertIn("data-popup-body", page)
            self.assertIn("data-popup-close", page)

    def test_adjust_in_the_popup(self):
        data = {"action": "ADD_PURCHASE", "quantity": "5", "reason": "Supplier delivery"}
        response = self.client.post(self.adjust, data, **POPUP)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["X-Popup-Go"], reverse("inventory:product_detail", args=[self.switch.pk]))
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
        self.assertContains(response, "rounded-md border border-red-300")
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.current_stock, 10)

    def test_edit_in_the_popup(self):
        response = self.client.post(self.edit, self.edit_data(selling_price="120"), **POPUP)
        self.assertEqual(response.status_code, 204)
        self.switch.refresh_from_db()
        self.assertEqual(self.switch.selling_price, 120)
        self.assertEqual(self.client.post(self.edit, self.edit_data(name=""), **POPUP).status_code, 200)
        self.assertTrue(verify_all().ok)

    def test_add_product_in_the_popup_goes_to_the_new_product(self):
        data = self.edit_data(name="Three-way Switch", barcode="", opening_stock="0")
        response = self.client.post(reverse("inventory:product_create"), data, **POPUP)
        self.assertEqual(response.status_code, 204)
        new = self.switch.__class__.objects.get(name="Three-way Switch")
        self.assertEqual(response["X-Popup-Go"], reverse("inventory:product_detail", args=[new.pk]))

    def test_without_permission_the_page_reloads_with_the_message(self):
        self.client.force_login(make_user("Cashier"))
        response = self.client.get(self.edit, HTTP_REFERER="http://testserver/products/", **POPUP)
        self.assertEqual(response.status_code, 204)
        self.assertIn("You do not have permission", self.client.get(reverse("inventory:product_list")).content.decode())

    def test_signed_out_goes_to_the_sign_in_page(self):
        self.client.logout()
        response = self.client.get(self.edit, **POPUP)
        self.assertEqual(response.status_code, 302)  # the script then opens the normal page

    def test_normal_requests_are_unchanged(self):
        data = {"action": "ADD_PURCHASE", "quantity": "1", "reason": "Delivery"}
        self.assertEqual(self.client.post(self.adjust, data).status_code, 302)

    def test_users_access_page_in_the_popup(self):
        owner = make_user("Owner")
        cashier = make_user("Cashier")
        self.client.force_login(owner)
        listing = self.client.get(reverse("staff_list")).content.decode()
        self.assertIn(reverse("staff_detail", args=[cashier.pk]), popup_links(listing))
        self.assertIn("data-popup-body", self.client.get(reverse("staff_detail", args=[cashier.pk])).content.decode())


class PopupSectionTests(TestCase):
    """Forms on the page itself open in the popup; deleting and the like ask in a popup first."""

    def setUp(self):
        self.owner = make_user("Owner")
        self.client.force_login(self.owner)
        self.switch = make_product(stock="10", name="Two-way Switch")

    def test_product_page(self):
        page = self.client.get(reverse("inventory:product_detail", args=[self.switch.pk])).content.decode()
        self.assertIn('data-popup-open="pack-add"', page)
        self.assertIn('id="pack-add" data-popup-section=', page)
        self.assertIn('data-popup-confirm="Turn off Two-way Switch?', page)  # it has stock: Turn Off, not Delete
        unused = make_product(name="Unused Switch")
        page = self.client.get(reverse("inventory:product_detail", args=[unused.pk])).content.decode()
        self.assertIn('data-popup-confirm="Delete Unused Switch', page)
        self.assertNotIn("confirm(", page)

    def test_selling_unit_added_from_the_popup_form(self):
        response = self.client.post(reverse("inventory:pack_add", args=[self.switch.pk]),
                                    {"name": "box", "contains": "10", "selling_price": "900"})
        self.assertEqual(response.status_code, 302)
        page = self.client.get(reverse("inventory:product_detail", args=[self.switch.pk])).content.decode()
        pack = self.switch.packs.get()
        self.assertIn(f'data-popup-open="pack-{pack.pk}"', page)
        self.assertIn(f'id="pack-{pack.pk}" data-popup-section=', page)

    def test_bill_and_customer_pages(self):
        from sales import counter

        counter.add(self.switch, "1")
        sale = counter.checkout(cashier=self.owner, payment_method="CREDIT", customer_name="Hari",
                                customer_phone="9800000001")
        page = self.client.get(reverse("sales:sale_detail", args=[sale.pk])).content.decode()
        self.assertIn('data-popup-open="receive-payment"', page)
        self.assertIn("data-popup-confirm=\"Void bill", page)
        page = self.client.get(reverse("sales:customer_detail", args=[sale.customer_id])).content.decode()
        self.assertIn('data-popup-open="customer-payment"', page)
        self.assertNotIn("confirm(", page)

    def test_categories_and_users(self):
        page = self.client.get(reverse("inventory:category_list")).content.decode()
        self.assertIn('data-popup-open="add-category"', page)
        page = self.client.get(reverse("staff_list")).content.decode()
        self.assertIn('data-popup-open="add-person"', page)

    def test_a_category_with_mistakes_opens_its_popup_again(self):
        response = self.client.post(reverse("inventory:category_list"), {"name": ""})
        self.assertContains(response, "errorlist")
        self.assertContains(response, 'data-popup-section="Add a category"')

    def test_cart_and_return_slip_ask_in_the_popup_not_the_browser_box(self):
        from sales import counter

        counter.add(self.switch, "1")
        page = self.client.get(reverse("sales:pos_counter")).content.decode()
        self.assertIn('data-popup-confirm="Clear the cart?', page)
        self.assertNotIn("data-confirm=", page)
        sale = counter.checkout(cashier=self.owner, payment_method="CASH", customer_name="Walk-in")
        page = self.client.get(reverse("sales:sale_return", args=[sale.pk])).content.decode()
        self.assertIn('data-popup-confirm="Save this and print the slip?', page)

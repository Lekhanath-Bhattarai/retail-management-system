"""Staff accounts whose person chooses the password at the first sign-in (D33)."""

from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from core.accounts import FIRST_LOGIN
from core.testing import make_product, make_user, sell

NEW_PASSWORD = "Pipe-and-Wire-2083"


class FirstSignInTests(TestCase):
    def setUp(self):
        call_command("add_staff", "samrachana", role="Owner", stdout=StringIO())
        call_command("add_staff", "cashier", role="Cashier", stdout=StringIO())
        self.User = get_user_model()

    def sign_in(self, username, password="", **extra):
        return self.client.post(reverse("login"), {"username": username, "password": password}, **extra)

    def test_accounts_are_made_without_a_password(self):
        owner = self.User.objects.get(username="samrachana")
        self.assertFalse(owner.is_superuser)  # an Owner, not the developer's Super Admin (D36)
        self.assertEqual([g.name for g in owner.groups.all()], ["Owner"])
        self.assertFalse(owner.has_usable_password())
        cashier = self.User.objects.get(username="cashier")
        self.assertFalse(cashier.is_superuser)
        self.assertEqual([g.name for g in cashier.groups.all()], ["Cashier"])
        with self.assertRaisesRegex(CommandError, "already an account"):
            call_command("add_staff", "cashier", role="Manager", stdout=StringIO())
        call_command("add_staff", "cashier", role="Manager", skip_existing=True, stdout=StringIO())
        self.assertEqual([g.name for g in self.User.objects.get(username="cashier").groups.all()], ["Cashier"])

    def test_first_sign_in_asks_for_a_password_then_it_is_a_normal_account(self):
        self.assertRedirects(self.sign_in("samrachana"), reverse("first_password"))
        self.assertContains(self.client.get(reverse("first_password")), "Welcome, samrachana")

        mismatch = self.client.post(reverse("first_password"), {"new_password1": NEW_PASSWORD, "new_password2": "other"})
        self.assertEqual(mismatch.status_code, 200)
        self.client.post(reverse("first_password"), {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD})
        self.assertEqual(self.client.get(reverse("inventory:dashboard")).status_code, 200)  # signed in

        self.client.logout()
        self.assertTrue(self.User.objects.get(username="samrachana").check_password(NEW_PASSWORD))
        self.assertEqual(self.sign_in("samrachana").status_code, 200)  # empty password no longer works
        self.assertRedirects(self.sign_in("samrachana", NEW_PASSWORD), reverse("inventory:dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("first_password")), reverse("login"), fetch_redirect_response=False)

    def test_weak_password_is_refused(self):
        self.sign_in("cashier")
        response = self.client.post(reverse("first_password"), {"new_password1": "12345678", "new_password2": "12345678"})
        self.assertContains(response, "too common")
        self.assertEqual(self.User.objects.get(username="cashier").password, FIRST_LOGIN)

    def test_only_on_the_shop_computer(self):
        phone = {"REMOTE_ADDR": "192.168.1.23"}
        self.assertRedirects(self.sign_in("samrachana", **phone), reverse("login"), fetch_redirect_response=False)
        self.client.get(reverse("first_password"), **phone)
        self.assertEqual(self.User.objects.get(username="samrachana").password, FIRST_LOGIN)

    def test_other_accounts_sign_in_as_before(self):
        user = make_user("Cashier")
        self.assertEqual(self.sign_in(user.username).status_code, 200)  # no password: refused, no setup page
        self.assertRedirects(self.sign_in(user.username, "test-pass-123"), reverse("inventory:dashboard"), fetch_redirect_response=False)


class BillSignatureTests(TestCase):
    @override_settings(BARCODES={**settings.BARCODES, "SHOP_NAME": "Bishal Electronics"})
    def test_bill_is_printed_by_the_shop_not_the_cashier(self):
        cashier = make_user("Cashier")
        sale = sell(cashier, make_product(stock="5"))
        self.client.force_login(make_user(superuser=True))
        page = self.client.get(reverse("sales:sale_detail", args=[sale.pk])).content.decode()
        self.assertIn("Printed by Bishal Electronics", page)
        self.assertNotIn(cashier.username, page.split("Printed by")[1][:200])

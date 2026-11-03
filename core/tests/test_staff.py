"""Roles, the Users page, Backups and Maintenance access (D36)."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from core.accounts import FIRST_LOGIN
from core.roles import role_of
from core.testing import make_user


class RoleTests(TestCase):
    def test_add_staff_roles(self):
        call_command("add_staff", "boss", "--role", "Owner", stdout=StringIO())
        call_command("add_staff", "dev", "--role", "Super Admin", stdout=StringIO())
        boss, dev = (get_user_model().objects.get(username=name) for name in ("boss", "dev"))
        self.assertEqual((role_of(boss), boss.is_superuser, boss.is_staff), ("Owner", False, False))
        self.assertEqual((role_of(dev), dev.is_superuser), ("Super Admin", True))
        self.assertEqual(boss.password, FIRST_LOGIN)
        self.assertTrue(boss.has_perm("core.manage_staff"))
        self.assertTrue(boss.has_perm("sales.void_sale"))

    def test_cashier_may_print_labels(self):
        cashier = make_user("Cashier")
        self.assertTrue(cashier.has_perm("inventory.print_labels"))
        self.assertFalse(cashier.has_perm("inventory.add_product"))


class StaffPageTests(TestCase):
    def setUp(self):
        self.owner = make_user("Owner")
        self.dev = make_user(superuser=True)
        self.cashier = make_user("Cashier")
        self.client.force_login(self.owner)

    def save(self, person, role, extra=(), active=True):
        data = {"role": role, "extra": list(extra)}
        if active:
            data["is_active"] = "on"
        return self.client.post(reverse("staff_detail", args=[person.pk]), data)

    def test_only_owner_and_super_admin_see_users(self):
        self.assertEqual(self.client.get(reverse("staff_list")).status_code, 200)
        self.client.force_login(self.cashier)
        self.assertRedirects(self.client.get(reverse("staff_list")), reverse("inventory:dashboard"), fetch_redirect_response=False)
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(reverse("staff_list")).status_code, 200)

    def test_owner_adds_a_cashier_who_chooses_the_password(self):
        self.client.post(reverse("staff_list"), {"username": "sita", "role": "Cashier", "full_name": "Sita Sharma"})
        sita = get_user_model().objects.get(username="sita")
        self.assertEqual((role_of(sita), sita.password, sita.first_name), ("Cashier", FIRST_LOGIN, "Sita"))
        self.client.post(reverse("staff_list"), {"username": "SITA", "role": "Cashier"})
        self.assertEqual(get_user_model().objects.filter(username__iexact="sita").count(), 1)

    def test_owner_cannot_make_or_touch_a_super_admin(self):
        self.client.post(reverse("staff_list"), {"username": "hacker", "role": "Super Admin"})
        self.assertFalse(get_user_model().objects.filter(username="hacker").exists())
        self.save(self.cashier, "Super Admin")
        self.cashier.refresh_from_db()
        self.assertFalse(self.cashier.is_superuser)
        self.save(self.dev, "Cashier")
        self.dev.refresh_from_db()
        self.assertTrue(self.dev.is_superuser)

    def test_nobody_changes_their_own_account(self):
        self.save(self.owner, "Cashier", active=False)
        self.owner.refresh_from_db()
        self.assertEqual(role_of(self.owner), "Owner")
        self.assertTrue(self.owner.is_active)

    def test_role_extra_permissions_and_turning_off(self):
        self.save(self.cashier, "Cashier", extra=["sales.add_salereturn", "sales.void_sale"])
        cashier = get_user_model().objects.get(pk=self.cashier.pk)
        self.assertTrue(cashier.has_perm("sales.add_salereturn"))
        self.assertFalse(cashier.has_perm("sales.view_reports"))
        self.save(cashier, "Manager", extra=["sales.void_sale"], active=False)  # Manager has void already
        cashier = get_user_model().objects.get(pk=self.cashier.pk)
        self.assertEqual(role_of(cashier), "Manager")
        self.assertFalse(cashier.is_active)
        self.assertFalse(cashier.user_permissions.exists())

    def test_unknown_permission_is_refused(self):
        self.save(self.cashier, "Cashier", extra=["auth.delete_user"])
        self.assertFalse(get_user_model().objects.get(pk=self.cashier.pk).user_permissions.exists())

    def test_super_admin_changes_another_super_admin(self):
        other = make_user(superuser=True)
        self.client.force_login(other)
        self.save(self.dev, "Owner")
        dev = get_user_model().objects.get(pk=self.dev.pk)
        self.assertEqual((role_of(dev), dev.is_staff), ("Owner", False))
        self.client.force_login(dev)  # now an Owner: the remaining Super Admin is out of reach
        self.assertNotContains(self.client.get(reverse("staff_list")), f'href="{reverse("staff_detail", args=[other.pk])}"')

    def test_owner_never_sees_that_a_super_admin_exists(self):
        page = self.client.get(reverse("staff_list")).content.decode()
        self.assertNotIn(self.dev.username, page)
        self.assertNotIn("Super Admin", page)
        self.assertEqual(self.client.get(reverse("staff_detail", args=[self.dev.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("staff_reset_password", args=[self.dev.pk])).status_code, 404)
        self.assertNotIn("Super Admin", self.client.get(reverse("backups")).content.decode())
        self.client.force_login(self.dev)
        self.assertIn(self.dev.username, self.client.get(reverse("staff_list")).content.decode())

    def test_clear_password(self):
        self.client.post(reverse("staff_reset_password", args=[self.cashier.pk]))
        self.assertEqual(get_user_model().objects.get(pk=self.cashier.pk).password, FIRST_LOGIN)


class SystemPageAccessTests(TestCase):
    def setUp(self):
        self.owner = make_user("Owner")
        self.dev = make_user(superuser=True)

    def test_maintenance_is_super_admin_only(self):
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse("maintenance")), reverse("inventory:dashboard"), fetch_redirect_response=False)
        self.client.force_login(self.dev)
        self.assertEqual(self.client.get(reverse("maintenance")).status_code, 200)
        page = self.client.post(reverse("maintenance")).content.decode()
        self.assertIn("No problems found", page)

    def test_owner_has_backups_but_not_restore(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("backups")).status_code, 200)
        response = self.client.post(reverse("backup_restore_check"), {"file": "x.dump"}, follow=True)
        self.assertContains(response, "Restoring a backup is done by the developer")
        self.client.force_login(make_user("Manager"))
        self.assertRedirects(self.client.get(reverse("backups")), reverse("inventory:dashboard"), fetch_redirect_response=False)

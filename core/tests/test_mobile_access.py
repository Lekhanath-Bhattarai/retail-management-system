"""Opening the system on phones: Mobile page, QR card, home-screen icon (D18)."""

from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from core.network import _is_lan, local_name, site_url
from core.testing import make_user

ADDRESSES = mock.patch("core.views.lan_addresses", return_value=["192.168.1.50", "172.17.0.1"])
NAME = mock.patch("core.views.local_name", return_value="protocool.local")


@ADDRESSES
@NAME
class MobilePageTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user("Cashier"))

    def test_name_address_first_number_address_as_backup(self, *_):
        page = self.client.get(reverse("mobile_access")).content.decode()
        self.assertIn("http://protocool.local/", page)  # port 80: no number in the address
        self.assertIn("http://192.168.1.50/", page)  # backup QR for Android phones
        self.assertIn("http://172.17.0.1/", page)  # other adapter, for the technician
        self.assertEqual(page.count("<svg"), 2)  # main and backup QR codes, made on this PC
        self.assertIn("3 steps", page)
        self.assertIn(reverse("mobile_card"), page)

    def test_printable_card(self, *_):
        card = self.client.get(reverse("mobile_card")).content.decode()
        self.assertIn("Scan to open the shop system", card)
        self.assertIn("http://protocool.local/", card)
        self.assertIn("http://192.168.1.50/", card)
        self.assertIn("window.print()", card)

    def test_warns_when_phones_are_off(self, *_):
        with override_settings(MOBILE_ACCESS=False):
            self.assertContains(self.client.get(reverse("mobile_access")), "Phones are switched off")
        with override_settings(MOBILE_ACCESS=True):
            self.assertNotContains(self.client.get(reverse("mobile_access")), "Phones are switched off")

    def test_button_next_to_logout_on_every_page(self, *_):
        self.assertContains(self.client.get(reverse("inventory:dashboard")), reverse("mobile_access"))

    def test_login_required(self, *_):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("mobile_access")).status_code, 302)
        self.assertEqual(self.client.get(reverse("mobile_card")).status_code, 302)


class NoNetworkTests(TestCase):
    @mock.patch("core.views.lan_addresses", return_value=[])
    def test_no_network(self, _addresses):
        self.client.force_login(make_user("Cashier"))
        self.assertContains(self.client.get(reverse("mobile_access")), "not connected to a network")
        self.assertEqual(self.client.get(reverse("mobile_card")).status_code, 404)


class HomeScreenIconTests(TestCase):
    """'Add to Home screen' works before login too, so no login is needed for these."""

    @override_settings(BARCODES={"SHOP_NAME": "Bishal Electronic"})
    def test_manifest_has_shop_name_and_icons(self):
        manifest = self.client.get(reverse("web_manifest")).json()
        self.assertEqual(manifest["name"], "Bishal Electronic")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual({icon["sizes"] for icon in manifest["icons"]}, {"192x192", "512x512"})

    def test_icon_is_a_png(self):
        response = self.client.get(reverse("app_icon", args=[192]))
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(response.content.startswith(b"\x89PNG"))
        self.assertEqual(self.client.get(reverse("app_icon", args=[64])).status_code, 404)

    def test_every_page_links_them(self):
        page = self.client.get(reverse("login")).content.decode()
        self.assertIn(reverse("web_manifest"), page)
        self.assertIn(reverse("app_icon", args=[180]), page)


class AddressTests(TestCase):
    def test_name_address_on_windows_and_mac(self):
        for hostname in ("PROTOCOOL", "Shop-MacBook-Air.local"):
            with mock.patch("socket.gethostname", return_value=hostname):
                self.assertEqual(local_name(), hostname.lower().removesuffix(".local") + ".local")
        with mock.patch("socket.gethostname", return_value="shop pc"):
            self.assertIsNone(local_name())

    def test_port_80_is_left_out(self):
        self.assertEqual(site_url("protocool.local", 80), "http://protocool.local/")
        self.assertEqual(site_url("192.168.1.50", "8765"), "http://192.168.1.50:8765/")

    def test_only_private_ipv4(self):
        for address, expected in [
            ("192.168.1.50", True), ("10.0.0.7", True), ("172.20.1.2", True),
            ("127.0.0.1", False), ("169.254.3.4", False), ("8.8.8.8", False),
        ]:
            with self.subTest(address):
                self.assertEqual(_is_lan(address), expected)

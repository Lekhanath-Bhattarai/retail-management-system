"""https for phones (D22): the shop certificate, the server's https marking, the setup page."""

import ipaddress
import tempfile
from pathlib import Path
from unittest import mock

from cryptography import x509
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core.serve import mark_https
from core.testing import make_user
from core.tls import ensure_certificates


class CertificateTests(SimpleTestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def make(self, ips=("192.168.1.20", "127.0.0.1")):
        return ensure_certificates(self.folder, shop="Bishal Electronic", dns_names=["shop-pc.local"], ips=list(ips))

    def load(self, path):
        return x509.load_pem_x509_certificate(path.read_bytes())

    def test_server_certificate_covers_the_names_and_is_signed_by_the_shop_ca(self):
        files = self.make()
        ca, cert = self.load(files.ca_cert), self.load(files.cert)
        cert.verify_directly_issued_by(ca)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        self.assertEqual(san.get_values_for_type(x509.DNSName), ["shop-pc.local"])
        self.assertEqual({str(ip) for ip in san.get_values_for_type(x509.IPAddress)}, {"192.168.1.20", "127.0.0.1"})
        self.assertIn("Bishal Electronic", ca.subject.rfc4514_string())

    def test_ca_is_limited_to_local_names_and_private_addresses(self):
        ca = self.load(self.make().ca_cert)
        constraints = ca.extensions.get_extension_for_class(x509.NameConstraints)
        self.assertTrue(constraints.critical)
        permitted = constraints.value.permitted_subtrees
        self.assertIn(x509.DNSName("local"), permitted)
        self.assertIn(x509.IPAddress(ipaddress.ip_network("192.168.0.0/16")), permitted)
        self.assertNotIn(x509.DNSName("com"), permitted)

    def test_kept_while_valid_renewed_when_the_address_changes_ca_never(self):
        first = self.make()
        ca_before, cert_before = first.ca_cert.read_bytes(), first.cert.read_bytes()
        self.make()
        self.assertEqual(first.cert.read_bytes(), cert_before)
        self.make(ips=("192.168.1.99", "127.0.0.1"))  # router gave the PC a new address
        self.assertNotEqual(first.cert.read_bytes(), cert_before)
        self.assertEqual(first.ca_cert.read_bytes(), ca_before)  # phones keep trusting it


class MarkHttpsTests(SimpleTestCase):
    def test_only_requests_from_the_tls_front_are_https(self):
        seen = []
        app = mark_https(lambda environ, start: seen.append(dict(environ)), backend_port=51000, public_port=443)
        app({"SERVER_PORT": "51000", "wsgi.url_scheme": "http"}, None)
        app({"SERVER_PORT": "80", "wsgi.url_scheme": "http"}, None)
        self.assertEqual((seen[0]["wsgi.url_scheme"], seen[0]["SERVER_PORT"]), ("https", "443"))
        self.assertEqual((seen[1]["wsgi.url_scheme"], seen[1]["SERVER_PORT"]), ("http", "80"))


class PhoneSetupPageTests(TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        ensure_certificates(self.folder, shop="Shop", dns_names=["shop-pc.local"], ips=["192.168.1.20"])
        self.client.force_login(make_user("Cashier"))
        patches = [
            mock.patch("core.views.lan_addresses", return_value=["192.168.1.20"]),
            mock.patch("core.views.local_name", return_value="shop-pc.local"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_certificate_download(self):
        with override_settings(TLS_DIR=str(self.folder)):
            response = self.client.get(reverse("mobile_certificate"))
        self.assertEqual(response["Content-Type"], "application/x-x509-ca-cert")
        self.assertIn(b"BEGIN CERTIFICATE", response.content)
        self.assertNotIn(b"PRIVATE KEY", response.content)

    def test_no_certificate_when_https_is_off(self):
        with override_settings(TLS_DIR=""):
            self.assertEqual(self.client.get(reverse("mobile_certificate")).status_code, 404)

    def test_setup_steps_and_switch_script_only_when_https_is_on(self):
        with override_settings(HTTPS_PORT=443, TLS_DIR=str(self.folder), MOBILE_ACCESS=True):
            page = self.client.get(reverse("mobile_access"))
        self.assertContains(page, "https://shop-pc.local/")
        self.assertContains(page, "Download Shop Certificate")
        self.assertContains(page, "js/https-upgrade.js")
        self.assertContains(page, "http://shop-pc.local/")  # the QR stays http: opens on every phone

        with override_settings(HTTPS_PORT=0):
            page = self.client.get(reverse("mobile_access"))
        self.assertNotContains(page, "Download Shop Certificate")
        self.assertNotContains(page, "js/https-upgrade.js")

    def test_page_opened_over_https_still_gives_http_addresses(self):
        with override_settings(HTTPS_PORT=443, HTTP_PORT=80, TLS_DIR=str(self.folder), MOBILE_ACCESS=True):
            page = self.client.get(reverse("mobile_access"), secure=True)
        self.assertContains(page, "http://shop-pc.local/")
        self.assertNotContains(page, "js/https-upgrade.js")  # already secure

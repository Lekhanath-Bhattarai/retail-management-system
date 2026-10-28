"""
The system must work with no internet: every page loads only local files, and
the built stylesheet contains every class the templates and forms use.
If the class test fails, run scripts\\build_css.ps1 and commit static/css/app.css.
"""

import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from core.testing import make_product, make_user, sell

CSS_FILE = Path(settings.BASE_DIR) / "static" / "css" / "app.css"
CLASS_SOURCES = [
    *Path(settings.BASE_DIR, "templates").rglob("*.html"),
    *Path(settings.BASE_DIR).glob("*/forms.py"),
]
# Classes styled elsewhere (inline <style> in base.html), not by Tailwind.
NOT_TAILWIND = {"no-print"}
TEMPLATE_WORDS = {"if", "elif", "else", "endif", "not", "and", "or", "in", "with", "endwith", "for", "endfor"}
TOKEN = re.compile(r"^[a-z0-9!\-:/\[\]#%]+(\.\d+[a-z0-9\-\]]*)?$")
# Template attribute: class="..."
HTML_CLASS_ATTR = re.compile(r'class="([^"]*)"')
# Python string literal made only of class-like words separated by single spaces
# (e.g. INPUT_CLASSES in forms.py). Unambiguous, so it runs in linear time.
PY_CLASS_STRING = re.compile(r'"([a-z0-9:/.\[\]-]+(?: [a-z0-9:/.\[\]-]+)+ ?)"')


def used_classes() -> set[str]:
    classes = set()
    for path in CLASS_SOURCES:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".html":
            text = re.sub(r"\{%.*?%\}|\{\{.*?\}\}", " ", text)  # drop template tags
            values = HTML_CLASS_ATTR.findall(text)
        else:
            # Skip plain sentences such as error messages: class lists are mostly "x-y" words.
            values = [v for v in PY_CLASS_STRING.findall(text) if 2 * sum("-" in t for t in v.split()) >= len(v.split())]
        for value in values:
            for token in value.split():
                if token.startswith("bc-"):  # barcodes app, styled by static/barcodes/barcodes.css
                    continue
                if token.startswith(("ph-", "pos-", "ch-")):  # static/css/phone.css, pos.css, chalan.css
                    continue
                if token not in TEMPLATE_WORDS and token not in NOT_TAILWIND and TOKEN.match(token):
                    classes.add(token)
    return classes


def css_selector(cls: str) -> str:
    return "." + re.sub(r"([:/\.\[\]#%!])", r"\\\1", cls)


class OfflineAssetTests(TestCase):
    def test_every_page_uses_only_local_resources(self):
        owner = make_user(superuser=True)
        product = make_product(stock="5")
        sale = sell(owner, product)
        self.client.force_login(owner)
        pages = [
            reverse("inventory:dashboard"), reverse("inventory:product_list"),
            reverse("inventory:product_detail", args=[product.pk]), reverse("inventory:product_create"),
            reverse("inventory:stock_adjust", args=[product.pk]), reverse("inventory:category_list"),
            reverse("inventory:movement_list"), reverse("sales:pos_counter"), reverse("sales:sale_list"),
            reverse("sales:sale_detail", args=[sale.pk]), reverse("sales:sales_report"),
        ]
        for url in pages:
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                external = re.findall(r'(?:src|href)=["\'](https?:)?//[^"\']+', html)
                self.assertEqual(external, [], f"{url} loads something from the internet")
                self.assertIn("/static/css/app.css", html)
        self.client.logout()
        login = self.client.get(reverse("login")).content.decode()
        self.assertNotRegex(login, r'(?:src|href)=["\'](https?:)?//')

    def test_stylesheet_contains_every_class_used(self):
        self.assertTrue(CSS_FILE.exists(), "static/css/app.css missing: run scripts\\build_css.ps1")
        css = CSS_FILE.read_text(encoding="utf-8")
        classes = used_classes()
        self.assertGreater(len(classes), 100)  # sanity: the extractor found the templates' classes
        missing = sorted(c for c in classes if css_selector(c) not in css)
        self.assertEqual(missing, [], "classes used in templates but missing from app.css")

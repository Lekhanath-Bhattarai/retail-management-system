"""Talks to the host project's product model, using the field names from conf.py.

Works on any database Django supports (no PostgreSQL-only features).
"""

from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.db.models import Case, IntegerField, Q, Value, When
from django.urls import reverse
from django.utils.module_loading import import_string

from . import conf

MIN_WORD_LENGTH = 3


def model():
    path = conf.get("PRODUCT_MODEL")
    if not path:
        raise ImproperlyConfigured('Set BARCODES = {"PRODUCT_MODEL": "app_label.Model"} in settings.py.')
    return apps.get_model(path)


def queryset():
    return model()._default_manager.filter(**conf.get("ACTIVE_FILTER"))


def _value(product, setting):
    name = conf.get(setting)
    return getattr(product, name) if name else None


def label_value(product):
    """What the label's barcode carries: the product's barcode, else its own code."""
    return (_value(product, "BARCODE_FIELD") or _value(product, "CODE_FIELD") or "").strip()


def find_product(text):
    """The one product whose barcode or code is exactly `text` (a scan), else None."""
    text = (text or "").strip()
    if not text:
        return None
    match = Q(**{conf.get("BARCODE_FIELD"): text})
    if conf.get("CODE_FIELD"):
        match |= Q(**{f"{conf.get('CODE_FIELD')}__iexact": text})
    found = list(queryset().filter(match)[:2])
    if len(found) == 1:
        return found[0]
    extra = conf.get("EXTRA_LOOKUP")
    if not found and extra:
        return import_string(extra)(text)
    return None


def search_fields():
    fields = conf.get("SEARCH_FIELDS")
    if fields:
        return fields
    names = [conf.get(s) for s in ("NAME_FIELD", "CODE_FIELD", "BARCODE_FIELD", "BRAND_FIELD")]
    return [n for n in names if n]


def search_by_words(words, limit=10):
    """Best matches for a loose bag of words (e.g. text read from a photo).

    Not every word has to match: products are ranked by how many words they contain,
    so OCR noise does not hide the right product.
    """
    words = [w for w in dict.fromkeys(w.lower() for w in words) if len(w) >= MIN_WORD_LENGTH][:15]
    if not words:
        return []
    hits = []
    for word in words:
        contained = Q()
        for name in search_fields():
            contained |= Q(**{f"{name}__icontains": word})
        hits.append(Case(When(contained, then=Value(1)), default=Value(0), output_field=IntegerField()))
    score = hits[0]
    for hit in hits[1:]:
        score = score + hit
    name = conf.get("NAME_FIELD")
    return list(queryset().annotate(bc_score=score).filter(bc_score__gt=0).order_by("-bc_score", name)[:limit])


def detail_url(product):
    name = conf.get("DETAIL_URL")
    return reverse(name, args=[product.pk]) if name else None


def to_json(product):
    price = _value(product, "PRICE_FIELD")
    return {
        "id": product.pk,
        "code": _value(product, "CODE_FIELD") or "",
        "barcode": _value(product, "BARCODE_FIELD") or "",
        "name": str(_value(product, "NAME_FIELD")),
        "price": str(price) if price is not None else None,
        "url": detail_url(product),
    }

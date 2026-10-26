"""
Product search, the same on every screen (POS, products, dashboard, stock movements,
bills): every word typed must match the name, SKU, barcode, brand or model number,
in any order ("tee 110 single" finds "Rijalco Single Tee 110 mm"). Closest first:
the exact code, then names with more of the words as whole words ("nipple 1/2" puts
1/2" before 1-1/2"), then names starting with the text, then the rest by name.
"""

import re

from django.db.models import Case, IntegerField, Q, QuerySet, Value, When

FIELDS = ("name", "sku", "barcode", "brand", "model_number")
MAX_QUERY_LENGTH = 100
# A whole word in a name: after the start, a space, ( or ", and before the end, a space, ) or ".
WORD_BEFORE = r'(^|[[:space:]("])'
WORD_AFTER = r'($|[[:space:])"])'


def _whole_word(word: str) -> str:
    """PostgreSQL regex for `word` as a whole word; ASCII punctuation in it is literal."""
    return WORD_BEFORE + re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", word) + WORD_AFTER


def clean_query(q: str) -> str:
    return " ".join((q or "").split())[:MAX_QUERY_LENGTH]


def word_match(word: str, prefix: str = "") -> Q:
    """A product (reached through `prefix`, e.g. "product__") with `word` in any search field."""
    match = Q()
    for field in FIELDS:
        match |= Q(**{f"{prefix}{field}__icontains": word})
    return match


def search_products(products: QuerySet, q: str) -> QuerySet:
    """`products` narrowed to those matching every word of `q`, closest first."""
    q = clean_query(q)
    if not q:
        return products.order_by("name")
    words = q.split()
    for word in words:
        products = products.filter(word_match(word))
    whole_words = Value(0)
    for word in words:
        whole_words = whole_words + Case(
            When(name__iregex=_whole_word(word), then=Value(1)), default=Value(0), output_field=IntegerField()
        )
    return products.annotate(
        search_exact_code=Case(
            When(Q(sku__iexact=q) | Q(barcode__iexact=q), then=Value(0)), default=Value(1), output_field=IntegerField()
        ),
        search_whole_words=whole_words,
        search_name_start=Case(When(name__istartswith=q, then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by("search_exact_code", "-search_whole_words", "search_name_start", "name")

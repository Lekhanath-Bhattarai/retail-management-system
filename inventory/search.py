"""
Product search, the same on every screen (POS, products, dashboard, stock movements,
bills): every word typed must match the name, SKU, barcode, vendor code (D28), brand or
model number, in any order ("tee 110 single" finds "Rijalco Single Tee 110 mm"). Closest
first: the exact code (SKU, barcode or vendor code), then names with more of the words as
whole words ("nipple 1/2" puts 1/2" before 1-1/2"), then names starting with the text,
then the rest by name.
Sizes match however they are written (D26): "40mm" finds "40 mm", "90 degree" finds
"90°", "1/2 inch" finds 1/2".
"""

import re

from django.db.models import Case, CharField, F, Func, IntegerField, Q, QuerySet, Value, When
from django.db.models.functions import Lower, Trim
from django.db.models.lookups import Contains, Regex, StartsWith

FIELDS = ("name", "sku", "barcode", "vendor_code", "brand", "model_number")
MAX_QUERY_LENGTH = 100
# A whole word in a name: after the start, a space, ( or ", and before the end, a space, ) or ".
WORD_BEFORE = r'(^|[[:space:]("])'
WORD_AFTER = r'($|[[:space:])"])'

# One spelling for sizes, applied to the words typed (Python) and to the product
# fields (PostgreSQL regexp_replace) alike, on lowercase text. The patterns use only
# syntax both understand.
SPELLINGS = (
    (r"(\d)\s*(?:degrees|degree|deg)(?![a-z])", r"\1°"),
    (r"(\d)\s+°", r"\1°"),
    (r"(\d)\s*(?:inches|inch)(?![a-z])", r'\1"'),
    (r'(\d)\s+"', r'\1"'),
    (r"(\d)\s*(?:metres|meters|metre|meter|mtrs|mtr)(?![a-z])", r"\1m"),
    (r"(\d)\s*sq\.?\s*mm(?![a-z])", r"\1sqmm"),
    (r"(\d)\s+(mm|cm|m|ft|kg|g|ml|ltr|l|kw|w|v|amp|a|mah|core)(?![a-z])", r"\1\2"),
)


def normalize(text: str) -> str:
    """'90 Degree Elbow 40 mm' -> '90° elbow 40mm'."""
    text = text.lower()
    for pattern, replacement in SPELLINGS:
        text = re.sub(pattern, replacement, text)
    return text


def normalized(field: str) -> Func:
    """The same as normalize(), done by the database on a product field."""
    expression = Lower(F(field))
    for pattern, replacement in SPELLINGS:
        expression = Func(
            expression, Value(pattern), Value(replacement), Value("g"),
            function="REGEXP_REPLACE", output_field=CharField(),
        )
    return expression


def same_name(products: QuerySet, name: str) -> QuerySet:
    """Products whose name is this one however it is spelled: case, spaces, 40mm / 40 mm, 45 degree / 45°."""
    expression = Func(normalized("name"), Value(r"\s+"), Value(" "), Value("g"),
                      function="REGEXP_REPLACE", output_field=CharField())
    return products.annotate(same_name_key=Trim(expression)).filter(same_name_key=" ".join(normalize(name).split()))


def _whole_word(word: str) -> str:
    """PostgreSQL regex for `word` as a whole word; ASCII punctuation in it is literal."""
    return WORD_BEFORE + re.sub(r"([!-/:-@\[-`{-~])", r"\\\1", word) + WORD_AFTER


def clean_query(q: str) -> str:
    return " ".join((q or "").split())[:MAX_QUERY_LENGTH]


def word_match(word: str, prefix: str = "") -> Q:
    """A product (reached through `prefix`, e.g. "product__") with `word` in any search field."""
    word = normalize(word)
    match = Q()
    for field in FIELDS:
        match |= Q(Contains(normalized(f"{prefix}{field}"), word))
    return match


def search_products(products: QuerySet, q: str) -> QuerySet:
    """`products` narrowed to those matching every word of `q`, closest first."""
    q = clean_query(q)
    if not q:
        return products.order_by("name")
    # "90 degree" is one size: normalise the whole text before splitting it into words.
    words = normalize(q).split()
    for word in words:
        products = products.filter(word_match(word))
    name = normalized("name")
    whole_words = Value(0)
    for word in words:
        whole_words = whole_words + Case(
            When(Regex(name, _whole_word(word)), then=Value(1)), default=Value(0), output_field=IntegerField()
        )
    return products.annotate(
        search_exact_code=Case(
            When(Q(sku__iexact=q) | Q(barcode__iexact=q) | Q(vendor_code__iexact=q), then=Value(0)),
            default=Value(1), output_field=IntegerField(),
        ),
        search_whole_words=whole_words,
        search_name_start=Case(When(StartsWith(name, normalize(q)), then=Value(0)), default=Value(1), output_field=IntegerField()),
    ).order_by("search_exact_code", "-search_whole_words", "search_name_start", "name")

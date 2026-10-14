# Project Notes

## Decisions

### D1 — Stack: Django + PostgreSQL (2026-10-15)
Single Django application with server-rendered templates instead of React + Flask.
Reason: built-in authentication, password hashing, CSRF protection, migrations,
admin panel and atomic transactions; one language and one codebase for a beginner
working to a one-week demo deadline. Python 3.12, PostgreSQL 17.

### D2 — Bills are not tax invoices (2026-10-15)
Printed bills are marked "Not a Tax Invoice". Official VAT/PAN invoicing in Nepal
requires IRD-certified billing software and tax office approval; out of scope
unless confirmed and separately agreed.

### D3 — Stock is a ledger (2026-10-15)
Every stock change (opening, sale, adjustment, cancellation) is recorded as a
movement row. Current quantity must always be reproducible from the movements.

### D4 — Money and quantities use Decimal (2026-10-15)
Never floats. Quantities are decimal because cable is sold in fractional metres.

### D5 — Sale lines snapshot price and cost (2026-10-15)
Each sale line stores unit selling price and unit cost at the moment of sale.
Profit reports use these stored values, never current product prices.

### D6 — Django 5.2 LTS (2026-10-15)
Long-term support release (security fixes until April 2028). Chosen for stability
and documentation over newer non-LTS releases. Exact versions pinned in requirements.txt.

## Requirements status

**Confirmed:** Inventory management is needed (owner's original request).

**Prototype assumptions (not confirmed):** Basic POS/billing; cable sold by the metre;
one owner and staff users; cash/other payment only.

**Open questions for owner:** Counter computer and internet reliability; official tax
invoice vs internal bill; VAT registration; number of users; product count and existing
spreadsheet; unit conversions.

**Deferred:** Credit and partial payments, returns/exchanges, suppliers and purchases,
serial/warranty tracking, Nepali (BS) dates, data import, deployment.

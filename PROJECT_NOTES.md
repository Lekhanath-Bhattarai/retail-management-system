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

### D7 — The database enforces integrity, not only the code (2026-10-26)
Money and stock rules live in PostgreSQL triggers and constraints (see the
`*_ledger_triggers` and `core` migrations), so they hold for Django, the admin,
psql and any future program. Two roles: `rms_owner` owns tables and runs
migrations; the running app connects as `rms_app`, which cannot update or delete
ledger rows, write `current_stock`, write the audit log or bill counters, or
disable triggers. Setup: `scripts/db/create_roles.sql`.

### D8 — Ledger tables are append-only and hash-chained (2026-10-26)
Stock movements, sales, sale lines, voids, payments and the audit log can only be
inserted. Mistakes are corrected with new rows (void, refund, adjustment). Each
row stores SHA-256(previous hash + row content); `manage.py verify_integrity`
recomputes every chain and re-checks every bill, stock balance, bill number and
privilege. Rules for chained tables, forever: never rename or retype a column,
never rename a chain name; new columns must be nullable with no default.

### D9 — Bills are numbered gaplessly per Nepal fiscal year (2026-10-26)
`BILL-<FY>-<6 digits>`, e.g. `BILL-2083-84-000123`, assigned by the database inside
the sale transaction, so a failed sale never consumes a number. Fiscal years are
stored in a table once computed (the BS calendar library covers to BS 2100).

### D10 — Bill rules (2026-10-26)
A finished bill never changes. A void is a separate record that returns the stock
(REVERSAL movements) and refunds every payment by method. Credit (udharo) bills
need a customer phone; settlements are separate payments, so the cash book shows
the day money was actually received. Lines, stock and counter payment must be
written in the same transaction as the bill; reversals and refunds with the void.
Discounts have no fixed limit; every discount is recorded with the cashier.

### D11 — Roles (2026-10-26)
Cashier: POS, bills, receive credit payments, view stock. Manager: also void,
reports and profit, products, categories, stock adjustments, audit log. Owner:
Django superuser. Defined in `core/roles.py` and re-applied on every migrate.

### D12 — Service layer (2026-10-26)
All writes go through `inventory/services.py` and `sales/services.py`. Views,
admin, commands and any future API or desktop client call these; they lock rows
in a fixed order (per-bill lock, then products by id) so counters cannot deadlock.

### D13 — One-click desktop launcher (2026-10-26)
`RetailManagement.exe` (PyInstaller, standard library only) starts PostgreSQL,
Waitress and a Chrome `--app` window with its own profile, so it knows when the
last app window closes. On close: stop server, verify integrity, pg_dump (custom
format, verified with pg_restore --list, written as .partial then renamed),
retention, copy to extra folders, stop PostgreSQL if it started it. Also backs up
every 2 h while open and at start if the newest backup is over 24 h old, because
a PC switched off with the window open never runs the closing backup.
Retention: all from the last 2 days, newest per day for 30 days, first per month
for 2 years, first per year forever, and always the newest.

### D14 — Fully offline screens (2026-10-26)
The Tailwind Play CDN script (internet, styles generated in the browser) is replaced
by `static/css/app.css`, built by the Tailwind 3.4.17 standalone CLI (same version the
CDN served, default theme, so the look is unchanged). The CLI is downloaded once by
`scripts/build_css.ps1` and checked against the release SHA-256; it is not committed.
`app.css` is committed. `core/tests/test_offline_assets.py` fails if any page loads an
internet resource or uses a class missing from `app.css` (then rebuild the CSS).
The first `app.css` (2026-10-26) was captured from the CDN script itself, run in headless
Chrome on one page with every class; screenshots with the old CDN and the new file were
pixel-identical (dashboard, POS).

### D15 — Production copy separate from development (2026-10-26)
The shop runs from `C:\RMS`, installed and updated by `scripts/install_production.ps1`:
its own code copy, `.venv`, PostgreSQL cluster (port 5433, data checksums, `builtin`
C.UTF-8 collation so Windows updates cannot change sort order or break indexes),
database `rms` with no demo data, random passwords, `DEBUG=False`, app on port 8765.
The dev folder and dev cluster (5432, `rms_dev`) stay for development and tests;
different ports mean the two can never be mixed up. Updates copy code only; the
database and backups are never touched, migrations run on the next start.
Passwords live in `C:\RMS\app\.env` and `C:\RMS\secrets`, readable only by the shop's
Windows user. `scripts/restore_backup.ps1` restores into a scratch database and runs
the integrity check (monthly drill), or with `-Replace` swaps it in and keeps the old
database renamed. Restores keep the hash chains, because pg_restore creates triggers
after loading data. Both paths were tested on 2026-10-26, including a dev backup with
sales, voids and payments.

## Requirements status

**Confirmed:** Inventory management is needed (owner's original request).

**Confirmed (2026-10-26):** Single shop, no branches or stock locations. Windows.
In-house only (not exposed to the internet). Our own system, not ERPNext/Odoo.
Discounts decided by the cashier at the moment, no fixed limit.

**Prototype assumptions (not confirmed):** Basic POS/billing; cable sold by the metre.

**Open questions for owner:** Counter computer and internet reliability; official tax
invoice vs internal bill; VAT registration; number of users; product count and existing
spreadsheet; unit conversions.

**Done in backend:** Credit and partial payments (no screen yet for partial amounts).

**Deferred:** Returns/exchanges (credit notes), suppliers and purchases, day-end close
per counter, serial/warranty tracking, Nepali (BS) date display, barcode lookup,
data import, PostgreSQL as a Windows service (only needed for several counter PCs),
encrypted off-site backup copy.

**Needs a screen change (not done, screens frozen):** hide cost/profit from cashiers
on product and dashboard pages; void reason input; partial settlement amount;
instant in-place editing of product fields.

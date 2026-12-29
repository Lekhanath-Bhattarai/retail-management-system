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
database `rms` with no demo data, random passwords, `DEBUG=False`, app on port 80 (fallback 8765, D18).
The dev folder and dev cluster (5432, `rms_dev`) stay for development and tests;
different ports mean the two can never be mixed up. Updates copy code only; the
database and backups are never touched, migrations run on the next start.
Passwords live in `C:\RMS\app\.env` and `C:\RMS\secrets`, readable only by the shop's
Windows user. `scripts/restore_backup.ps1` restores into a scratch database and runs
the integrity check (monthly drill), or with `-Replace` swaps it in and keeps the old
database renamed. Restores keep the hash chains, because pg_restore creates triggers
after loading data. Both paths were tested on 2026-10-26, including a dev backup with
sales, voids and payments.

### D16 — Barcodes (2026-10-26)
The `barcodes` app comes from the barcode kit (`C:\rentall\barcode_kit`, taken from the
older IMS), wired to `inventory.Product` through `BARCODES` in settings. Owner asked for
it, so the screens changed for this: camera button on the search boxes, a barcode field
on the product form, barcode and Print Label on the product page, Print Labels on the
product list. The kit's "Fill from a photo" feature was removed entirely at the owner's
request (2026-10-26): panel, endpoint, script and the text-to-fields guessing.
- `Product.barcode`: optional; when filled it is unique (partial unique index) and
  printable ASCII (CHECK). The form also refuses a barcode equal to another product's
  SKU and the reverse, so a scan always finds exactly one product. Changes are audited
  like every product field.
- POS search box posts to `pos_scan`: an exact barcode/SKU adds one to the cart (POST +
  CSRF, like every cart change); anything else is a normal search. Product search: an
  exact barcode/SKU opens the product.
- Photo reading (zxing-cpp) and text reading (RapidOCR) run on this PC, offline. Live
  camera scan works only in Chrome on Android over https/localhost; elsewhere the camera
  button takes a photo.
- Printing labels: users with `inventory.add_product` (Manager, owner). Scanning and
  lookup: every logged-in user.
- `core_apply_app_privileges()` now grants rms_app UPDATE on every product column except
  id, current_stock and created_at, read from the table (migration core 0004), so new
  product columns need no privilege change.
- Label shop name: `SHOP_NAME` in `.env`.

### D17 — Product codes: SKU, barcode, old codes (2026-10-26)
Modelled on ERPNext/Odoo. Every product has a fixed internal id; bills, stock and
history link to it, never to a code, so changing a code never breaks records.
A product answers to its **SKU** (the shop's own code, exactly one), its **barcode**
(manufacturer's, optional, D16) and its **old codes** (former SKUs on printed labels).
- **One code, one product**: a SKU or barcode may not be another product's SKU, barcode
  or active old code (any case). Form message first (`services.code_owner`), then the
  trigger `inventory_product_codes_check()` (serialized by an advisory lock), and
  `verify_integrity` checks it. A scan can never find two products.
- **Superseded by D28 (2026-10-28): the SKU is now fixed once saved.** Before that:
  SKU editable any time, also after sales (owner's choice; a lock was tried and
  dropped). The trigger `inventory_product_sku_change()` logs every change in
  `inventory_productskuhistory` (append-only, with the Django user; also for changes
  made outside the app) and keeps the old SKU as an active old code.
- **Old codes** (`inventory_productoldcode`) keep scanning (`BARCODES["EXTRA_LOOKUP"]`
  = `find_by_old_code`). While active, no other product may use the code. To give it to
  another product, a manager presses Remove on the product page (owner's choice over
  moving it automatically): recorded and audited, never deleted; labels with it stop
  scanning. A product taking back one of its own old codes removes it automatically.
  rms_app may only read these tables and set removed_at/removed_by.
- **Old bills** show the SKU of their day (`SaleLineItem.sku_at_sale`, from the log);
  the bill tables are unchanged.
- **Automatic SKU**: SKU left empty when adding a product → `auto_sku()`: the first word
  of the name with English letters plus a running number from the sequence
  `inventory_product_sku_seq` (starts at 1001, never repeats): `PHILIPS-1001`. Names
  without English letters (Nepali) → `ITEM-1001`. Codes already in use are skipped.

### D18 — Phones on the shop Wi-Fi (2026-10-26)
Owner wants to use the system on phones. Still in-house only: the shop LAN, never the
internet.
- Made for people with no computer knowledge: one simple address, no port number, a QR
  code, a printed card at the counter, and a home-screen icon.
- **Address**: `http://<computer name>.local` (owner's choice; here
  `http://protocool.local`), answered by Windows' own mDNS responder; it never changes,
  so a printed card stays valid. Works on iPhones and many Android phones; the number
  address `http://192.168.x.x` (works everywhere, may change after a router restart) is
  shown as a backup QR code. The number address used for the default route comes first;
  Docker/VirtualBox/WSL addresses are listed for the technician only.
- **Port 80**, so addresses have no number. The launcher falls back to 8765
  (`fallback_port`) if another program holds 80, and remembers the port it used.
- `"mobile_access": true` in `rms_launcher.json`: Waitress listens on `0.0.0.0`; the
  PC's own window still uses 127.0.0.1. The launcher passes `RMS_MOBILE_ACCESS=1`;
  settings add this PC's private IPv4 addresses and `<name>.local` to ALLOWED_HOSTS,
  read at server start (a new address needs a restart).
- "Mobile" button right of Logout → `/mobile/`: QR codes (segno, made offline), 3 steps,
  "Add to Home screen", and a section for whoever looks after the PC. `/mobile/card/`:
  printable A5 card for the counter. `/manifest.webmanifest` and `/icons/<size>.png`
  (shop's first letter, made with Pillow) give the home-screen icon its name and picture.
- Windows Firewall: `C:\RMS\Allow Phones (run once).cmd` (made by the installer) asks
  for administrator rights and allows TCP 80 and 8765 inbound on **Private** networks
  only.
- Plain http on the LAN: passwords cross the Wi-Fi unencrypted (protected only by the
  Wi-Fi's WPA2 password). So: strong user passwords, customers on a guest Wi-Fi. Live
  camera scanning needs https, so phones use the photo fallback. If https is wanted
  later: a local certificate (e.g. mkcert) installed on each phone.

### D19 — Searchable Category with instant add (2026-10-26)
Owner wants to search categories and add a missing one while adding a product.
`static/js/searchable-select.js` turns any `<select data-searchable>` into a
type-to-search box (no library, offline); the real `<select>` stays in the form and is
what gets submitted. With `data-add-url` on a surrounding element, a name that is not in
the list shows "+ Add category …": POST to `inventory:category_quick_add` (needs
`inventory.add_category`; audited like every category change). A name that exists in any
capitalisation is selected instead of duplicated; a turned-off one must be turned on in
Categories. Reusable for other dropdowns: add `data-searchable` to the widget.

### D20 — Phone layout (2026-10-26)

Phones use the same pages in Chrome (Android) or Safari; no separate app. Below 640px,
`static/css/phone.css` (hand-written, `ph-` classes, loaded after `app.css`; the offline
class test skips `ph-`) puts the header on two short rows (buttons; menu you swipe
sideways), hides the Mobile button, keeps table columns readable with sideways scroll,
and on the POS shows a bar fixed at the bottom with the cart total and "View Cart & Pay".
Wider screens are unchanged. Not an APK: the browser already gives a home-screen icon
(D18), and an app would need installing outside the Play Store on every phone.

### D21 — One shared counter cart (2026-10-26)

The shop has one counter, so the POS cart lives in the database (`sales.CounterCart`,
always row 1, and `CounterCartLine`), not in each browser's session: the PC and any
phone scanning into it see and change the same items; either can complete the sale
(the cashier on the bill is whoever pressed Complete Sale). `sales/counter.py` locks the
cart row for every change, so two screens adding at once both count, and checkout bills
and empties the cart in one transaction. A second Complete Sale within 2 minutes of an
empty cart shows the bill just made ("already billed"). Screens poll `sales:pos_cart`
every 1.5 s (204 when unchanged) and replace only the cart panel, so the checkout form
keeps what was typed. Customer, payment and discount belong to the screen that bills.
Cart rows are not ledger rows and not audited; they are freely changed until checkout.

### D22 — https for phones, live camera scanning (2026-10-26)

Phones allow the live camera barcode reader only on https pages. The launcher now
starts `core.serve`: Waitress for http (unchanged) plus, with `mobile_access`, a small
standard-library TLS front on port 443 (fallback 8443; busy ports mean no https, never
a failed start) passing requests to a second, local-only Waitress listener whose
requests are marked https. `core/tls.py` makes a shop CA once (`C:\RMS\secrets\tls`,
20 years, name-constrained to `*.local`, the PC's name and private addresses, so a
stolen key cannot impersonate real websites) and re-issues the server certificate
whenever the PC's name or addresses change. Each phone installs `ca.crt` once (steps on
the Mobile page). QR codes stay http so every phone opens them; a phone that trusts the
certificate switches to https by itself (`https-upgrade.js` probes the https address).
On https, the POS shows "Scan Items with Camera" (Chrome on Android): continuous
scanning into the shared cart; the same box held in view counts once. iPhones keep the
photo button. The firewall script opens 443 and 8443 too (run it again once).

### D23 — The cart as the place to adjust a sale; checkout popup (2026-10-26)

Wholesale prices vary, so the cart is fully editable before billing: every line's
quantity, unit, rate (price per that unit) and a note. The POS lists products only after
a search (no quick-select); matches pop up while typing (`sales:pos_search`: every word
must match name, SKU, barcode or brand; exact code first). ↑/↓ + Enter or a click adds;
Enter without choosing is the normal scan/search, so USB scanners are unaffected. Units: the product's own, saved **selling units** on the
product page (`inventory.ProductPack`: 1 box = 100 pcs at its own price; audited, turned
off rather than deleted), or **Other unit** typed at the counter (1 coil = 90 m). Stock
always moves in the product's own unit (2 box = 200 pcs); whole-number units stay whole.
Changing a line's unit sets that unit's normal price; every other save keeps the rate.
The same product may sit in the cart twice in different units. Price rule: anyone may
change a rate; a rate lowered under the cost price needs `sales.sell_below_cost`
(Manager, owner), checked when it is typed and again by whoever completes the sale.

Bill lines keep what was sold: new nullable columns on `SaleLineItem` (older rows keep
their hash, D8): `sold_unit`, `sold_unit_contains`, `sold_quantity`, `sold_unit_price`,
`description`, and `list_price` = the normal price of the unit sold. The total check
became `sales_line_total_math_valid_v2`: own unit, total = quantity x rate; other unit,
quantity = sold quantity x size and total = sold quantity x sold rate. Reports list
every line sold at a changed price (last 30 days) with the difference.

Checkout opens a review popup: items, customer, payment (Cash / eSewa / Bank / Credit),
discount as amount or %, note, grand total, cash received and change. It checks the
obvious mistakes (credit without phone, discount above subtotal, too little cash)
before sending; the server checks everything again. Without JavaScript the same form
shows on the page.

### D24 — One product search everywhere (2026-10-27)
Owner asked for the POS search on every screen. `inventory/search.py` is the one search:
every word typed must match name, SKU, barcode, brand or model number, in any order
("tee 110 single"). Closest first: exact code, then names with more of the words as whole
words (so `nipple 1/2` puts 1/2" before 1-1/2"; sizes in names made plain substring
ranking wrong), then names starting with the text, then by name. Used by the POS
(`sales:pos_search`, `pos_counter`), Products, Stock Movements (an exact code shows only
that product's movements) and Sales history (bill, customer, phone or a product on the
bill, via `Exists`, so one row per bill).
Matches pop up while typing on the Dashboard, Products and Stock Movements boxes
(`static/js/product-search.js`, endpoint `inventory:product_search`, needs
`inventory.view_product`): a pick opens the product, or on Stock Movements filters to it.
Enter without a pick still submits, so USB scanners are unaffected.

### D25 — Chalani bill printed at checkout (2026-10-28)
Owner asked for a printed bill at every POS checkout. The shop is VAT-registered and keeps
writing VAT tax invoices by hand, so the system prints a **chalani bill** (delivery note
and receipt), never a tax invoice (D2 still holds). Checkout opens the bill page with
`?print=1` and the print dialog opens at once; each print is two A4 pages, Customer Copy
and Shop Copy (the shop keeps the signed one). Layout: `templates/sales/_chalan.html`,
`static/css/chalan.css`; Nepali date and amount in words (lakh/crore): `sales/chalan.py`.
No database change: the bill number, lines and totals are the existing ones.
Checked against the law (VAT Rules 2053 as amended to 2072; Consumer Protection Act 2075):
- Rule 17: a VAT-registered seller must issue a tax invoice for every supply, titled
  "Tax Invoice", naming type, size, model and brand. The chalan therefore never says
  "Tax Invoice", has no VAT line, states "Not a tax invoice · कर बीजक होइन", and has a
  blank **VAT Bill No.** line for the handwritten invoice's number, so the two papers
  match up. Rule 18(6): abbreviated invoices only up to Rs 500, so the handwritten tax
  invoice is still needed for almost every sale.
- Lines show brand and model as Rule 17 asks of the invoice, so both papers agree.
- Shop PAN/VAT number (`SHOP_PAN` in `.env`), BS date (with AD and time), gapless bill
  number per fiscal year (D9); blank lines for the customer's address and PAN.
- Consumer Protection Act s.12(g): a bill for every sale. s.14: return or exchange within
  7 days with the bill, 15 days for sealed goods with the seal unbroken; the footer says
  so (the old footer offered exchange only, narrower than the law).
- Rule 23: records kept 6 years; bills are permanent in the database and backups (D7, D10).
Not confirmed with the IRD or an auditor: whether a non-tax delivery note from unregistered
software is acceptable to the local tax office. The chalan is kept clearly separate from
the tax invoice for that reason.

### D26 — Sizes match however they are written (2026-10-28)
Owner asked for "90 degree" to find "90°" and "40mm" to find "40 mm". `inventory/search.py`
brings the words typed and the product fields to one spelling before comparing
(`SPELLINGS`): degree/deg → °, inch → ", meter/mtr → m, sq mm → sqmm, and a number
followed by a unit standing alone (mm, cm, m, ft, kg, g, ml, l, ltr, w, kw, v, a, amp,
mah, core) loses the space. The query is normalised as a whole before it is split into
words, so "90 degree" is one word. The fields are normalised by PostgreSQL
(`regexp_replace` with the same patterns), so stored names never change; ranking uses the
normalised name too. About 50 ms for the slowest search on the 522 products.

### D27 — Docker for the development database only (2026-10-28)
Development happens on Windows and on a Mac, which had different PostgreSQL versions
(18 vs Homebrew 17). `compose.yaml` runs `postgres:18.6`, the production version, made
like `install_production.ps1` does (builtin C.UTF-8, data checksums) with the roles from
`scripts/db/create_roles.sql`, on 127.0.0.1:5434 (`DB_HOST=127.0.0.1`: on Windows,
`localhost` tries ::1 first and that connection hangs). Python stays outside Docker: the
packages are pinned in `requirements.txt`, and tests and `runserver` keep working the same.
Production is **not** in Docker: on Windows Home it needs Docker Desktop and WSL2 (heavy,
slow to start), the ledger would live inside a hidden virtual machine (harder to back up
to USB, lost if Docker Desktop is reset), and phone access (D18, D22) needs the PC's own
addresses, ports 80/443 and certificate, which Docker's network hides. `.gitattributes`
keeps `*.sh` at LF so the scripts run on the Mac and in Docker from a Windows checkout.

### D28 — Fixed codes, vendor code, new sizes, price changes (2026-10-28)
The owner's rules once the real product list (937 items) was in:
- **SKU fixed once saved; barcode fixed once filled in** (an empty barcode may be filled
  in once, e.g. scanned later). Trigger `inventory_product_fixed_codes()` (migration
  inventory 0007) refuses any other change from any writer; `update_product`, the form
  (SKU shown read-only, barcode disabled) and the admin (read-only) say so first. A wrong
  code is fixed by turning the product off and adding it again. Old codes and the SKU log
  of D17 stay for changes made before this.
- **SKU = name part + running number.** The add form asks only for an optional *SKU name*
  (e.g. RIJALCO; empty = the first word of the product name); `auto_sku()` adds the next
  number of `inventory_product_sku_seq` and skips any number already at the end of a code
  under any name, so a number is never used twice. Full SKUs can still come from code
  (`create_product(product)` with `sku` set), e.g. imports and tests.
- **Vendor code** (`Product.vendor_code`): the supplier's own code, optional, not unique
  (several items may share one), never a scan code. Searched like the other codes
  (an exact vendor code ranks first), shown in the search pop-ups, the product list and
  the product page only when filled in.
- **Add another size**: the product page's button opens the add form filled in from that
  product (`?copy=<id>`: name, SKU name, category, brand, unit, prices, description; not
  barcode, vendor code or stock); the new size gets its own number.
- **Price changes**: *Change Prices* on the product list works on the products the list
  shows (its search and filters): raise or lower selling and/or cost price by % and/or
  Rs, or set selling = cost + markup, rounded up to paisa / 1 / 5 / 10 Rs, with box and
  carton prices moving in the same proportion. A preview first, then Apply: one
  transaction, every row audited. Prices of 0 (not set) stay 0. A new supplier list:
  type it into `_price_list_data.py`, then `load_price_lists --update-prices --dry-run`
  to see the changes and without `--dry-run` to save them (selling lists set the selling
  price; dealer lists set the cost and keep the markup).

### D29 — Customer accounts and udharo (2026-10-29)
For regular (B2B) customers who buy on credit:
- **A customer is a phone number.** Checkout already links every bill with a phone to one
  `Customer`; bills without a phone stay walk-in and have no account. Names on
  bills are snapshots, so a typo on one bill does not split the account.
- **Customers** (`/customers/`): everyone with an account, highest udharo first, with bills,
  total bought and last purchase. In Sales History and on a bill, the customer's name opens
  their account. Totals and balances leave out voided bills (`sales/customers.py`).
- **Account page**: the bills (BS and AD date, total, paid, due, status), or the
  **statement (khata)**: every bill, payment and void in time order with a running
  balance, by date range with an opening balance, printable. A bill paid at the counter is
  one line; one customer payment over several bills is one line.
- **Receive Payment** on the account: one amount, applied to the oldest unpaid credit bills
  first (`services.receive_customer_payment`), one SETTLEMENT per bill noted "Customer
  payment of NPR …", all or nothing, never more than the total due. Locks: the customer,
  then each bill by primary key. No new tables or migrations.
- **POS**: typing a known phone at checkout shows the customer's name and udharo and fills
  in the name (`sales:pos_customer`).


### D30 — One product per name (2026-10-29)
*Add Another Size* (D28) is now **+ Add Similar Product**: the same filled-in form also
serves another angle or another company. The product form refuses a name that another
product already has (also a turned-off one, which it says how to find), compared however
it is spelled (`search.same_name`: case, spaces and the D26 size spellings, so "110mm" =
"110 mm"). A product's own unchanged name is not checked, so older duplicates can still be
edited. Imports skip existing names already (`load_price_lists`).

### D31 — Returns and warranty replacements on a bill (2026-10-29)
A void cancels a whole bill and puts all its stock back: right for a bill made by
mistake, wrong when one item of several comes back. Now:
- **The bill never changes.** A `SaleReturn` (RET-<FY>-<6 digits>, gapless, own counter
  `return`) with `SaleReturnLine`s points at bill lines; both append-only and chained
  (`sale_return`, `sale_return_line`). Managers and owner (`sales.add_salereturn`).
- **Return**: per line a quantity in the bill's unit and a condition. *Good*: SALE_RETURN
  movement, back in stock. *Damaged*: SALE_RETURN then DAMAGED, so stock is unchanged but
  the ledger shows both. The value is what the line was paid: its total less its share of
  the bill discount (`line_values`; parts of a line add up to it exactly). The bill now
  counts for `total − returned`: a credit bill owes less; money already paid beyond that is
  refunded (Payment kind RETURN, negative, by the method chosen).
- **Warranty replacement**: a REPLACEMENT movement takes the good item out of stock; the
  faulty one never enters stock: *claim from supplier* or *written off*. No money moves.
  The claim itself (what the supplier sends back) is received as a normal stock purchase.
- **Database rules** (`sales_sale_problems`, sales 0005): a return is written in one
  transaction with its lines, movements and refund; return lines match their bill line,
  product, movement type and quantity; never more returned than sold; returns' refunds
  equal the RETURN payments; payments within `0..total − returned` (equal for paid bills);
  a voided bill has no returns, and a bill with returns cannot be voided.
- **Shown**: on the bill (list of slips, net total), a printed slip (customer and shop
  copy), the khata statement (value off, refund back on), customer totals and Reports
  (revenue less returns; good returns come off the cost of goods, replacements written off
  add the cost of the item given).
- **Not done**: serial numbers and warranty periods (the counter decides), tracking open
  supplier claims, the VAT credit note (handwritten with the VAT bill, if one was issued).

### D32 — Backups page: back up now, extra folders, encrypted cloud copies, restore (2026-11-03)
Owner asked for backups the shop can manage itself, off the PC in case it fails. A
**Backups** menu item, owner (superuser) only:
- **The launcher still does all the work.** It has the database owner's password and the
  PostgreSQL tools; the running app (rms_app) must not. The page writes
  `logs/backup_request.json`; the launcher takes it within a second (its window loop),
  answers in `logs/backup_status.json` (job state and message, last backup and each copy's
  result), and the page follows it. Without the launcher (dev server) the page says so.
- **Back Up Now**: the same verified backup as on close, while billing goes on.
- **Extra folders**: picked on the page (a folder browser of this PC's drives, USB drives
  and cloud folders: a web page cannot get a real path from the browser's own picker),
  saved in `backup_settings.json` next to `rms_launcher.json`, read at every backup,
  with the same retention. `extra_backup_dirs` in `rms_launcher.json` still works.
- **Google Drive / OneDrive** through their desktop apps' synced folders (found on Windows
  and Mac and offered as one click), not their web APIs: no app registration, Google
  review, tokens that expire, or upload code; the cloud app retries when the internet is
  down.
- **Encryption** (`core/backup_crypto.py`), on by default for every added folder: AES-256-GCM
  in 1 MiB chunks with a per-file key (HKDF), chunk number and last-chunk flag in the nonce,
  the header authenticated, so a changed, cut-off or reordered file is refused. The key is a
  random 160-bit **recovery key** (32 base32 characters, printed on a recovery sheet), made
  once when the first encrypted folder is added and never replaced from the page (old copies
  need it); kept in `secrets/backup-recovery-key.txt`. The main copy on this PC stays plain
  for a fast restore. The launcher encrypts with `manage.py backup_file` (it is standard
  library only); a key typed for a restore reaches it in an environment variable, never a
  command line (those are logged).
- **Restore**, two steps. *Check*: a backup from any listed folder, or an uploaded file
  (USB, downloaded from Drive), is decrypted if needed, restored into a separate database
  and integrity-checked; the page shows its last bill and counts (`manage.py backup_summary`).
  *Restore*: the owner's password and typing RESTORE; the launcher backs up the current
  data, stops the server, renames the live database to `<db>_before_restore_<time>`
  (never deleted), renames the checked one in, migrates, restarts. A failed rename puts the
  live database back. Run as the database owner (CREATEDB), no superuser needed.
- **Only on the shop PC**: folder picking, the recovery sheet and restores refuse
  requests from phones on the Wi-Fi (D18).
- **Warning**: the owner sees a red notice on every page when the newest backup is over
  26 h old (the launcher backs up at start after 24 h).
- Tested 2026-11-03 against PostgreSQL 17 on a throwaway database: backup, encrypted copy,
  check, restore and a wrong key.

### D33 — Staff choose their own password at the first sign-in (2026-11-03)
`manage.py add_staff <username> --role Owner|Manager|Cashier` makes an account with the
password `!set-at-first-login`: unusable (Django never accepts it) and marking "not chosen
yet". On the sign-in page that username with an empty password opens *Choose your
password* (Django's password rules); then it is a normal account. Only on the shop
computer (as the Backups restore, D32), so nobody on the Wi-Fi claims an account first;
until then anyone at the shop PC could, so the person signs in soon after the account is
made. Go-live 2026-11-03: owner `samrachana`, `cashier`; the developer's `aash` stays for
testing. Bills and return slips say "Printed by <shop name>", not the cashier's username
(owner's request); the cashier stays on the bill page and in Reports.

### D34 — Bill layout, customer address (2026-11-03)
Owner found the chalan cluttered and asked for it "more professional". Now a plain
black-on-white shop bill: centred shop name, address and phones, the title चलानी बिल; customer
(name, address, phone) left, bill number, BS date and payment right; S.N., Particulars,
Qty (with unit), Rate, Amount; amount in words beside the totals; two signature lines; a
two-line footer (return policy, "Printed by <shop>", "This is not a tax invoice").
Removed at the owner's request: the shop PAN/VAT number. Also removed: the bilingual
label pairs, the coloured "not a tax invoice" box (the footer line keeps that statement,
D25), product codes from the print (still on screen, the code of the bill's day, D28), the blank VAT Bill No. / customer PAN lines. Model numbers stay (D25).
Amounts have thousands separators. Printing uses a zero page margin so the browser has no
room for its own header and footer (page address, date, "1/2"); the bill keeps its own
margin. Return slips use the same layout.
**Customer address** ("location"): typed at the POS, filled from the customer record when
the phone is known, printed on the bill and slip. `Sale.customer_address` is nullable
(sales 0006): empty is NULL, so bills made before it keep their hashes (D7);
`Customer.address` takes the latest address given.

### D35 — One-click Windows install from a GitHub ZIP (2026-11-03)
The owner installs on a Windows laptop first, then the shop PC, with no developer tools.
`Install Retail Management.cmd` (repo root, CRLF, stored as-is by `.gitattributes`) runs
`scripts/install_production.ps1` with `-ExecutionPolicy Bypass`, which now needs only
64-bit Windows 10/11 and internet:
- **Downloads what is missing**, pinned by SHA-256, into `C:\RMS\downloads`: Python
  3.12.10 (the last 3.12 with a Windows installer), installed quietly for this user into
  `C:\RMS\python` (no administrator, not on PATH); PostgreSQL 18.6 binaries ZIP (unpacked
  with Windows' `tar`, without pgAdmin and docs). The Visual C++ runtime PostgreSQL needs
  is installed only when missing (one UAC prompt), checked by Microsoft's Authenticode
  signature since its link always serves the newest build.
- **No exe**: the shortcut runs `C:\RMS\Retail Management.pyw` with the app's `pythonw`,
  which sets `RMS_LAUNCHER_DIR` and runs `launcher/rms_launcher.py`. Nothing to build with
  PyInstaller, nothing for antivirus to flag; same launcher as the exe and the Mac app.
  Icon: the shop's first letter (`scripts/make_icon.py`). Desktop and Start menu.
- **First install** also loads the price lists and adds `samrachana` (owner) and `cashier`
  with passwords chosen at the first sign-in (D33); asks once for the shop phone(s) for
  bills (kept out of the public repo) and whether to allow phones (firewall rule).
  `rms_launcher.json` is written last and marks the install complete: a run that stopped
  part-way is finished by the next one, each step skipping what is done (`add_staff
  --skip-existing`, `load_price_lists` skips existing names).
- No git needed: a ZIP has no commit, so `RELEASE.txt` says "downloaded copy". Updating =
  new ZIP, same double-click; data and backups untouched.
- Not tested on Windows from this Mac (no PowerShell here): first run on the test laptop.

### D36 — Roles: Owner group, Super Admin, Users page, Maintenance (2026-11-03)
Owner asked for a super admin role for the developer, with backup and maintenance, and for
control over what each user may do. Replaces the "Owner = Django superuser" part of D11.
- **Cashier, Manager, Owner** are groups (`core/roles.py`, reset on every migrate). Owner =
  Manager + delete categories + `core.manage_staff` (Users page) + `core.manage_backups`
  (Backups page: Back Up Now, folders, recovery sheet). The permissions live on `core.Access`,
  a model without a table.
- **Super Admin** = superuser: the developer. Everything, plus what only it may do: restore a
  backup, **Maintenance** (`/maintenance/`: what is installed, database size, the full
  integrity check on demand, the end of `rms.log`) and the admin panel (`is_staff`).
- **Users** (`/users/`, `core/staff.py`): add a person (no password typed: they choose it at
  the first sign-in on the shop PC, D33), change the role, tick **extra permissions** on top of
  the role (`GRANTABLE`, e.g. returns for one cashier), turn an account off (bills and history
  stay), **Clear Password** (choose a new one at the next sign-in). An Owner cannot see into,
  make or change a Super Admin; nobody changes their own account; the last active Super Admin
  is never demoted. Users, groups and permissions were already audited by `core_audit_row()`.
- `add_staff --role Owner` now makes an Owner (group), `--role "Super Admin"` a superuser. The
  installer takes `-Developer <name>` to add a Super Admin on a first install.
- **Existing installs**: an owner made before this is still a superuser, i.e. Super Admin. To
  give them the Owner role, the developer signs in as Super Admin and sets it on the Users page.

### D37 — Every product has a barcode; a scannable barcode on screen (2026-11-03)
- **Shop barcode, given automatically** (owner: "already set up, no button to press"): a
  product without the maker's barcode gets EAN-13 `20` + its fixed id in 10 digits + check
  digit, when it is saved (`services.shop_barcode`, `create_product`); products that existed
  got theirs in migration inventory 0010 (`inventory_shop_barcode()` in SQL, the same number).
  GS1 prefixes 20–29 are for in-store use only, so a maker's barcode never clashes; the id never
  changes, so the number is unique and needs no counter. A code already in use is skipped.
- **The maker's barcode may replace the shop one, once** (Edit, scan it in): otherwise D28's
  "barcode fixed once filled in" would lock out the box's own barcode. `inventory_product_fixed_codes()`
  allows exactly that change; the trigger `c_shop_barcode_replaced` keeps the shop barcode as an
  old code (D17), so labels already printed keep scanning. A maker's barcode stays fixed.
- **Printing labels**: now `inventory.print_labels`, Cashier and up (was Manager).
- **Product page barcode**: drawn at 2 px per bar module and 80 px tall (`{% barcode_screen %}`),
  never stretched, white quiet zone, the digits underneath; it was squeezed into 220 px, so bars
  fell on fractions of a pixel and phones and scanners read it badly off the monitor.

### D38 — Duplicate a product (2026-11-03)
*+ Add Similar Product* (D30) is now **Duplicate** on every product page: the add form filled
from the product, the same name included (also vendor code), only to save typing. The form
refuses the unchanged name ("already exists. Change the name to create the new product",
D30), so what is saved is a completely new product with its own name, SKU, barcode and no
stock. Its **selling units** (box, carton…) are copied, prices scaled to the new selling price.

### D39 — Price changes: the bill shows the rate, the log shows the change (2026-11-03)
The POS always starts at the normal price (D23). Whoever types another rate is recorded:
`CounterCartLine.price_set_by` while in the cart, then `SaleLineItem.price_changed_by` on the
bill (nullable, no default: older rows keep their hash, D8); back at the normal price, nobody.
The bill (printed and on screen) shows only the rate charged; the "normal" hint is gone.
**Price Changes** (`/reports/price-changes/`, `sales.view_reports`): every changed line, date
range, person and product filters, below/above-normal totals; Reports links to it and its "By"
column now shows who changed the rate (older bills: the cashier).

### D40 — Udharo part paid at the counter; the account on the bill (2026-11-03)
"Bill 500, pays 300, 200 udharo" in one step:
- **Checkout**: Credit shows *Paid now* and *Paid by* (Cash/eSewa/Bank), due on this bill, and
  for a known phone the udharo before and after this bill. Cash received short of the total
  offers *Rest as udharo*. `services.checkout(paid_now=, paid_now_method=)` writes a SALE
  payment on the credit bill; paid in full it is simply a bill paid by that method.
- **Database**: sales 0007 drops only the rule "credit bill has a counter payment" from
  `sales_sale_problems()`; the counter payment must still be written with the bill and the
  payments stay within 0..total less returns. Returns, voids and the khata already worked on
  amounts paid, so a part-paid bill refunds and settles like any other.
- **Bill**: Paid now (method), Due on this bill; *Returned since / Paid since / Due now* when
  something happened later; and a box *Customer account (udharo)*: before this bill, this bill,
  total due, from the khata's own running balance (`customers.bill_account`), so the paper and
  the statement always agree. Also shown for a cash bill of a customer who owes.
- **Receive Payment** on a bill now takes an amount (empty = all due); customer and sales
  lists say "Part paid"; Reports shows what is still due on credit bills.

### D41 — Delete a product; Super Admin hidden (2026-11-04)
- **Delete** on the product page (`inventory.delete_product`: Owner, or given on the Users
  page) only for a product never used: no stock movement, bill line, old code or SKU change
  (`services.product_history`); its selling units and any cart line go with it, audited. The
  database refuses the rest anyway (PROTECT foreign keys), because bills and the stock ledger
  must stay complete (D3, D8). Such a product shows **Turn Off** instead (no longer sold,
  searched or scanned; bills and history stay) and **Turn On** to bring it back.
- **Owners do not see that a Super Admin exists** (owner's request): Super Admin accounts are
  left out of the Users page and the Price Changes people list for everyone but a Super Admin,
  their pages answer 404, and the Backups/Maintenance messages speak of "the developer".

### D42 — Small changes in a popup, like the checkout (2026-11-04)
- Owner's request: every small change opens in a popup over the page, in the look of the POS
  checkout (narrow card, title and Cancel on top, one column, one big green button), instead
  of going to another page. `static/js/popup-form.js` + `static/css/popup.css`, three kinds:
- **A form page in a popup** (`<a data-popup>`): Edit, Adjust Stock / Restock, + Add Product
  and Duplicate (`data-popup="go"`: afterwards the new product's page), a person's access on
  the Users page. The page is fetched with `X-Popup: 1` and its `[data-popup-body]` shown;
  saving posts the same way, mistakes come back into the popup. A redirect (saved, or no
  permission) becomes 204 + `X-Popup-Go` (`core.middleware.PopupMiddleware`) and the page
  reloads with the message; sign-in redirects are left alone, so the normal page opens.
- **A form on the page in a popup** (`data-popup-section` + its `data-popup-open` button):
  + Add Selling Unit and Edit for each unit, Receive Payment (bill and customer), + Add
  Category, + Add Person. They post the normal way; a section with mistakes reopens.
- **Asking first** (`data-popup-confirm`, instead of the browser's confirm box): Delete,
  Turn Off, Remove unit / old code / category, Void, Receive Payment, Clear Password, Stop
  copying backups, Save prices.
- Kept as pages: Return / Replace (a full slip) and Change Prices (a preview of many products).
- Without the script every form shows and works on its page as before. The searchable
  Category box and the barcode camera button are set up in the popup too
  (`rmsSearchableSelects`, `rmsBarcodeInputs`).

### D43 — Checkout: udharo split over methods, "payment received?", Wallet (2026-11-04)
- **Udharo received now, split**: the Credit box has Cash / Wallet / Bank amounts side by side
  (`paid_now_CASH`, `paid_now_ESEWA`, `paid_now_BANK`) and sums up Grand total, Received now,
  Remaining on udharo. `services.checkout(paid_now_split=)` writes one SALE payment per method
  (D40's database rules already allow several). Paid in full over several methods, the bill
  becomes a paid bill under the method that paid the most, still one payment per method, so
  voids refund each method; the khata and the bill say "Cash + Wallet".
- **Confirm asks "Has the payment been received?"** with the amounts by method, change to give,
  and what goes on udharo. *No* turns a paid bill into udharo (nothing paid now), or sets an
  udharo bill's received-now to 0; either way the cashier confirms again.
- **eSewa is shown as "Wallet"** (eSewa, Khalti, any phone wallet). Labels only (sales 0008):
  the stored value stays `ESEWA`, so old bills and hashes are unchanged.
- The popup keeps its header and its footer (totals, Confirm) in view; the middle scrolls.

### D44 — Sticker printing page: settings on the left, live preview (2026-11-04)
Owner asked for a label page a non-technical person can use. `barcodes:labels` is now a
settings panel in four numbered steps with the real pages beside it, redrawn as anything
changes (`barcodes/static/barcodes/labels.js`; the view draws the same pages on first load).
1. **Paper**: picture cards for the A4 sheets and label printer rolls, plus **My own sticker
   size** (width and height in mm, on A4 or a label printer; A4 fits as many as the page allows,
   centred).
2. **How many**: same for all, one per item in stock, or a count for each product (0 leaves it out).
3. **What shows**: switches for shop name, product name, price and the number under the
   barcode; Normal or Bigger writing. A warning appears when the writing does not fit the sticker.
4. **Partly used sheet**: tap the first empty sticker on a map of the sheet; the ones before it stay blank.
The print button says how many stickers and sheets. Settings stay in the address bar, and the
browser remembers the paper and what shows (not the counts). Older `per_stock=1` links still work.

### D45 — Decimals for every unit; amount boxes made for typing (2026-11-04)
- **Every unit takes decimals** (owner's choice): 2.5 box, 0.5 pcs, 1.25 roll, not only m and
  kg. `Product.FRACTIONAL_UNITS`, `allows_fractional_quantity` and
  `validate_quantity_for_unit` are gone; inventory 0013 drops only the whole-number check
  from `inventory_movement_apply()`. Quantities still have at most 3 decimals: a manual stock
  movement with more is refused, never rounded (D4).
- **Amount boxes** (`static/js/number-input.js`, every page): each `<input type="number">`
  becomes a text box with no up/down arrows and no mouse-wheel changes. It takes digits and
  one point only, a minus only where `min` allows it, and the decimals its `step` allows (0.01
  money, 0.001 quantity). An exact number shows without decimals (50.00 → 50, 12.500 →
  12.5); min/max still stop the form with a plain message; focus selects the value. Boxes
  arriving later (popups, the POS cart) are handled too. Templates keep `type="number"`, so
  without the script they are ordinary number boxes.
- Totals and bills keep two decimals (NPR 750.00). Stock messages no longer print 10 as `1E+1`.


### D46 — Bills on a receipt printer (80 / 58 mm) (2026-11-17)
The owner bought a small roll printer (receipts like a supermarket's, and barcode stickers).
The bill and return slip get a **Paper** choice next to Print: *A4 (2 copies)*, *Receipt
printer 80 mm*, *Receipt printer 58 mm* (`templates/sales/_paper_choice.html`). It is kept
in the browser (`localStorage`), so each counter PC chooses once and the print right after
checkout uses it; `BILL_PAPER` in `.env` is the starting choice (default `a4`).
`static/js/bill-paper.js` puts `paper-80` / `paper-58` on the page and sets `@page`: A4 for
A4; for a receipt no size, so the printer driver's roll decides the length. The receipt
layout is CSS only (`static/css/chalan.css`, section "Receipt printer"): one column at
`--receipt-width` (72 mm / 48 mm printable), dashed rules, totals before the amount in words,
one copy; 58 mm drops the Rate column. Same content as the A4 bill (D25, D34): nothing is
left out that the law or the udharo needs. Stickers needed no change: the sticker page already
has label-printer rolls and a custom size (D44). Setup and fixes: `PRINTERS.md`.
Signature lines removed from bills and return slips (owner's request), except the
customer's on an udharo bill: the signed shop copy is the proof of the debt.


### D47 — Sticker rolls with 2 stickers side by side (2026-11-17)
The shop's Xprinter XP-365B roll has two columns of stickers. The sticker page printed one
sticker per page, so only one column was used and the print drifted onto the next sticker.
**My own sticker size → On a label printer** now also asks **Stickers side by side** (1–4) and
**Space between them** (mm). One row is one page: `--pw` wide (stickers + gaps,
`labels.roll_width`) and one sticker high, sent as `@page size`; the last row is filled
with blanks so every page has the same width. The panel tells the paper size to set in the
printer driver (one row). Presets are unchanged (one sticker across). Setup: `PRINTERS.md`.
The XP-365B driver then printed the row turned 90° whatever its Orientation said. For rolls the
page has **Normal / Turn right / Turn left** (`turn=90|270`): the page goes out tall and narrow
(sticker height × row width) with each sticker turned a quarter in CSS (print only; the preview
stays upright), so the driver's own turn puts the row the right way round.


### D48 — Sticker page only for the shop's roll (2026-11-17)
Once the XP-365B printed correctly (D47; the real fault was the driver's Stock height, 2.50 in
typed for 2.5 cm, not the system), the owner asked to keep only that roll. The sticker page now
has two choices: **Both stickers** (2 per row) and **One sticker only** (left sticker of each
row, the right one empty). Gone: A4 sheets, other roll sizes, own size, side-by-side count,
Turn, partly used sheet. The roll is `labels.ROLL` (35 × 25 mm, 2 across, 2 mm gap: 72 × 25 mm
rows); old links with another `layout` print on it. Working driver settings: `PRINTERS.md`.

### D49 — Receipt: one copy per print; barcode scanner first (2026-11-18)
A receipt roll is one strip, so the two copies are printed separately: **Print Customer Copy**
(also the print after checkout) and **Print Shop Copy** (`body.print-shop-copy`, set by
`bill-paper.js`); each receipt names its copy at the top and starts `--receipt-left` from the
left edge. Its length is the driver's: Stock type "Continuous – Variable Length". A4 unchanged.
The shop has a wireless barcode scanner, so the button next to every `[data-barcode-scan]` box is
now **Scan** for the scanner (box turns green and waits); the camera is "Use camera instead".
A scanner is told from typing by key speed (under 50 ms a key): a scan with the cursor in no box
goes to the page's scan box, and in a `fill` box (product form) the scanner's Enter does not
save the form. The POS phone button "Scan Items with Camera" is unchanged.

### D50 — Stickers: left or right only, a safe edge, choose the products (2026-11-18)
Printing 8 at a time cut the shop name or number on some rows: the roll shifts a little from
row to row and the writing filled the sticker to its edges. Every sticker now keeps a blank edge
(`--safe`, 2.2 mm) and the writing is a little smaller. Three choices: Both, **Left sticker
only** (was "One sticker only"; old `layout=single` links = left) and **Right sticker only**.
The product list has a tick box per product (and "all on this page"); ticks are kept on this
computer across searches (`label-pick.js`, localStorage `rms.labelPick`) and used up when
printed. "Print Labels (n chosen)" prints those; with none ticked it prints the page, as before.

### D51 — Sticker writing centred (2026-11-18)
After calibrating, long prints still cut the number under the barcode on the first rows: it was
pinned to the sticker's bottom edge. The writing now sits together in the middle, the number
right under the bars, and the bars are 7 mm high (5 mm with a 2-line name), so both edges stay
blank and a little drift cuts nothing.
Then (2026-11-19) a long name still pushed the number off on Windows: the price is now 2.9 mm
(3.6 mm with Bigger writing) and the bars may shrink to 4 mm. PRINTERS.md section 1 is the
whole printer setup for a new computer (one XP-365B added twice: Stickers and Receipt, COM4).

### D52 — Stickers: no blank row after each row (2026-12-29)
The printed page was exactly 25 mm high, but the driver's paper is 0.98 in (24.89 mm, less after
rounding), so Chrome put the overflow on an extra blank page after every row. In print the page
is now 1 mm shorter than the row (`labels.css`); the sticker layout is unchanged.


### D53 — The roll's stickers are 20 mm high, not 25 (2026-12-29)
Prints crept about 3 mm further along on every row. Measured from photos against the 7 mm bars, the
stickers are about 35 × 20 mm with a 2 mm gap. `labels.ROLL` is now 20 mm high (72 × 20 mm rows; replaces the size in
D48) and the writing a little tighter to fit. The driver paper "Barcode" is 71.9 × 20 mm, Die-Cut Labels.


### D54 — Receipt: item table with lines, clear of the right edge (2026-12-29)
On 80 mm paper the receipt is 68 mm wide, 5 mm from the left (`chalan.css`), and the item table has a
line around every cell, so Rate and Amount are easy to tell apart. The two Windows printers are named
**Barcode** and **Receipt**; the printer itself stays in LABEL mode for both (`PRINTERS.md`).


### D55 — Printer setup by double-click (2026-12-29)
`Setup Printers.cmd` (`scripts/setup_printers.ps1`) makes the Barcode and Receipt printers on a shop
PC and sets the driver's papers; it backs up the old paper sizes and never prints. The sticker size
in it must match `labels.ROLL`. The driver, LABEL mode and calibrating stay manual.


## Requirements status

**Confirmed:** Inventory management is needed (owner's original request).

**Confirmed (2026-10-26):** Single shop, no branches or stock locations. Windows.
In-house only (not exposed to the internet). Our own system, not ERPNext/Odoo.
Discounts decided by the cashier at the moment, no fixed limit.

**Prototype assumptions (not confirmed):** Basic POS/billing; cable sold by the metre.

**Open questions for owner:** Counter computer and internet reliability; official tax
invoice vs internal bill; VAT registration; number of users; product count and existing
spreadsheet; unit conversions.

**Done:** Credit and partial payments; a partial amount is received on the customer's account (D29).

**Deferred:** Suppliers and purchases, day-end close
per counter, serial/warranty tracking, Nepali (BS) date display, data import as an app
feature (the owner's price lists are code instead: `manage.py load_price_lists`, loaded into
production 2026-10-27; the owner's Excel copy is only their backup, never read by the app.
Each product records its PDF page (`SOURCE_PAGE`); `manage.py price_list_workbook` writes
an Index, a sheet per PDF page and All Products (links open the PDF, no images), kept with it in `C:\RMS\documents\price-lists`), PostgreSQL as a Windows service (only needed for several counter PCs).

**Needs a screen change (not done, screens frozen):** hide cost/profit from cashiers
on product and dashboard pages; void reason input; instant in-place editing of product
fields. (Partial settlement amount: done, D40.)

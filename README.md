# Retail Management System

Inventory and billing system for an electronics and hardware shop in Nepal.
In-house only (shop LAN), single shop, Windows. Also runs on a Mac (see
[Mac](#mac)).

**Status:** Ready for use. The shop runs the production copy in `C:\RMS` (see
[Production](#production-crms)); this folder is for development.

## Technology

- Python 3.12
- Django 5.2 (LTS)
- PostgreSQL 18 (17 works if created with `initdb --data-checksums`)

## Integrity in one paragraph

Sales, payments, voids, stock movements and the audit log can only be **added**,
never edited or deleted. This is enforced inside PostgreSQL, so it also holds
for the admin panel and direct database access. Stock is recalculated by the
database from the movement history. Bill numbers are gapless per fiscal year.
Every ledger row is hash-chained, so changes made by someone with full database
rights are **detected** by `python manage.py verify_integrity`. See decisions
D7–D12 in [PROJECT_NOTES.md](PROJECT_NOTES.md).

## Setup (development)

1. Install PostgreSQL 18 and create the roles and database (run as the
   PostgreSQL superuser):

   ```powershell
   psql -U postgres -h localhost -v db_name=rms_dev -v owner_password=... -v app_password=... -f scripts/db/create_roles.sql
   ```

2. Python environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in the values (`DB_USER=rms_owner`
   for migrations and tests).

4. Create tables, the owner login and demo data:

   ```powershell
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py createsuperuser
   .\.venv\Scripts\python.exe manage.py ensure_fiscal_year --next
   .\.venv\Scripts\python.exe manage.py seed_demo_inventory
   .\.venv\Scripts\python.exe manage.py seed_demo_sales
   .\.venv\Scripts\python.exe manage.py verify_integrity
   ```

   The shop's real product list (519 items from the supplier price lists, the same as
   production; stock 0) loads with:

   ```powershell
   .\.venv\Scripts\python.exe manage.py load_price_lists
   ```

   Running it again adds nothing twice. The data is in
   `inventory/management/commands/_price_list_data.py`.

5. Staff accounts: create users in the admin panel and put each in the
   **Cashier** or **Manager** group. The owner is the superuser.

To start over on a dev machine: `scripts/dev/reset_dev_db.ps1`.

## Desktop app (RetailManagement.exe)

Double-click **Retail Management** on the desktop: it starts PostgreSQL, the
app server (Waitress, as the limited `rms_app` role) and opens the system in its
own Chrome window. Closing every app window stops the server, runs the integrity
check, takes a verified backup and stops PostgreSQL. While open it also backs up
every 2 hours, and at start if the newest backup is older than 24 hours.

- Build or rebuild: `.\scripts\build_launcher.ps1 -PgBin <pg bin> -PgData <pg data>`
  (add `-DesktopShortcut` only on a development PC, since it points the desktop icon
  at this folder instead of `C:\RMS`). `install_production.ps1` copies the exe to `C:\RMS`.
- Settings: `rms_launcher.json` next to the exe (port, backup folders, browser,
  `mobile_access`, ...). A setting left out uses the production default (port 80 with
  fallback 8765, backups in `C:\RMS\backups`, phones off). The dev copy in `launcher\dist` uses port
  8000 and `C:\rms-backups`, so it can run next to production.
- Backups are also copied to every folder in `extra_backup_dirs` (e.g. a USB drive
  `E:\RMS-backups`) when that drive is plugged in.
- Logs: `logs\launcher.log`, `logs\server.log`, `logs\postgres.log`, `logs\rms.log`. Only for
  finding problems; sales, stock and the audit trail are in the database. Each log starts
  fresh past 5 MB and keeps 3 old files (`rms.log`: 5), so they never fill the disk; the
  app window's browser cache is capped at 50 MB. Deleting them (app closed) is safe.
- Launcher tests: `.venv\Scripts\python.exe -m unittest launcher.test_launcher` (Mac: `.venv/bin/python`)

## Mac

The app and its tests run on macOS too; the desktop launcher works the same way
(Chrome window; closing it runs the integrity check and the backup).

1. Install with [Homebrew](https://brew.sh): `brew install python@3.12 postgresql@17`, then
   `brew services start postgresql@17`, and Google Chrome (or Microsoft Edge).
2. Set up the database and `.env` as in [Setup](#setup-development), using
   `python3.12 -m venv .venv` and `.venv/bin/python` in place of `.\.venv\Scripts\python.exe`.
   In `psql`, connect as your Mac user (Homebrew's superuser), not `-U postgres`.
3. Make the app: `./scripts/mac/make_app.sh` (add `--desktop` to put it on the Desktop;
   otherwise it is in `~/Applications`, so Launchpad and Spotlight find it). It finds
   Homebrew PostgreSQL by itself; otherwise pass `--pg-bin` and `--pg-data`.
4. Double-click **Retail Management**. Settings: `launcher/dist/rms_launcher.json`
   (backups go to `~/rms-backups`; a USB drive is `/Volumes/<drive name>/RMS-backups`
   in `extra_backup_dirs`). Logs: `logs/`.

Differences from Windows:

- The app runs from this folder: after moving it, run `make_app.sh` again.
- Port 80 (phone address without a number) works only with `"mobile_access": true`;
  with phones off, macOS gives it to administrators only and the app uses the fallback
  port.
- Phones: if the macOS firewall is on, answer **Allow** when it asks about Python
  (System Settings → Network → Firewall → Options).
- Other scripts: `./scripts/build_css.sh` and `./scripts/dev/reset_dev_db.sh`. The
  production install, restore and firewall scripts are Windows only; restore a backup
  with `pg_restore` (see `scripts/restore_backup.ps1` for the steps).

## Production (C:\RMS)

Install, or update after code changes (close the shop system first):

```powershell
.\scripts\build_css.ps1
.\scripts\build_launcher.ps1
.\scripts\install_production.ps1
```

The first run creates a new database with random passwords and prints the owner
login (also saved in `C:\RMS\secrets\owner-login.txt`; change the password at
`http://protocool.local/admin/password_change/`, then delete that file). Later runs
update the code only; the database and backups are never touched. Details: D15
in [PROJECT_NOTES.md](PROJECT_NOTES.md).

| What | Where |
|------|-------|
| Open the system | Desktop: **Retail Management** (`C:\RMS\RetailManagement.exe`) |
| Admin panel (staff, roles) | `http://protocool.local/admin/` (on this PC also `http://127.0.0.1/admin/`) |
| Backups | `C:\RMS\backups`, plus `E:\RMS-backups` when a USB drive is at E: |
| Settings | `C:\RMS\rms_launcher.json` |
| Logs | `C:\RMS\app\logs` |
| Price lists behind the products | `C:\RMS\documents\price-lists`: the PDF and `Price_List_Sources.xlsx` (a sheet per PDF page) |

**Backups on the same disk do not survive a dead disk or a stolen PC.** Keep a
USB drive at E: (or change `extra_backup_dirs`) and keep a second one at home.

Restore drill (monthly), or restore after a disaster:

```powershell
.\scripts\restore_backup.ps1 -Dump C:\RMS\backups\<file>.dump            # test only
.\scripts\restore_backup.ps1 -Dump E:\RMS-backups\<file>.dump -Replace   # make it live
```

On a new PC: install Python 3.12, copy this folder, unzip PostgreSQL 18, run the three
commands above (the last with `-PgSource <unzipped pgsql folder>`), then restore the
newest backup with `-Replace`. Backups hold the database only: copy
`C:\RMS\documents` to the backup drive as well, and back again on the new PC.

`Price_List_Sources.xlsx` lists every product typed from the price lists, one sheet per page of
the PDF (links open the PDF), with its name and SKU in the system. Rebuild it after adding price
lists (`_price_list_data.py`, `page(n)` before each section):

```powershell
.\.venv\Scripts\python.exe manage.py price_list_workbook C:\RMS\documents\price-lists\Price_List_Sources.xlsx
```

## Phones and tablets

Phones on the shop Wi-Fi open `http://<computer name>.local` (here
`http://protocool.local`), or the number address shown under it. Click **Mobile** (top
right, next to Logout) for the QR code, and **Print QR Card for the Counter** for a card
anyone can scan. First time only, on this PC: double-click
`C:\RMS\Allow Phones (run once).cmd` and answer Yes (Windows Firewall). Turn phones off
with `"mobile_access": false` in `C:\RMS\rms_launcher.json`. Details: D18 in
[PROJECT_NOTES.md](PROJECT_NOTES.md).

On a phone the screens switch to a phone layout: swipe the menu sideways, and at the POS
the cart total stays at the bottom (tap **View Cart & Pay**). Details: D20.

**Phone as barcode scanner:** the counter has one cart, shared by the PC and every phone
(D21). Set up each phone once (Mobile page → *Scan barcodes with the phone camera*:
download and install the shop certificate), then at the POS tap **Scan Items with
Camera**: every barcode the camera sees goes into the cart, also on the PC's screen.
After updating to this version, run `C:\RMS\Allow Phones (run once).cmd` once more.
Details: D22.

## Adding products

- **Category:** type to search; if it does not exist yet, choose **+ Add category "…"**
  and it is created and selected on the spot (managers and owner). Details: D19 in
  [PROJECT_NOTES.md](PROJECT_NOTES.md).

## Selling at the counter

- Scan, or start typing: matching products pop up (↑/↓ + Enter, or click / **+ 1 box**).
  Nothing is listed until you search.
- In the cart, change any line's **unit**, **qty**, **rate** or **note**; it saves when you
  leave the box. Units: the product's own, its saved selling units (product page →
  *Selling Units*, e.g. 1 box = 100 pcs), or **Other unit…** (type e.g. coil = 90 m).
- A rate below cost needs a manager or the owner. Every changed rate is on the bill
  screen and in **Reports → Sold at a Changed Price**.
- **Checkout →** opens the review: customer, payment, discount (amount or %), cash
  received and change. **Confirm Sale & Print Bill** makes the bill. Details: D23.
- The **chalani bill** prints at once: two A4 pages, Customer Copy and Shop Copy (have the
  customer sign the shop copy). It is not a tax invoice: write the VAT bill by hand as
  before, and its number on the chalan's **VAT Bill No.** line. Shop name, address, phone
  and PAN come from `SHOP_NAME`, `SHOP_ADDRESS`, `SHOP_PHONE`, `SHOP_PAN` in `.env`.
  Details: D25.

## Barcodes

- **USB scanner:** plug it in, no setup. Scanning at the POS adds the product to the
  cart; scanning in a product search opens the product.
- **Camera:** the camera button next to the search boxes. Live scanning works in Chrome
  on Android; on a PC it takes a webcam photo, which the system reads (offline).
- **New product:** scan the box into the Barcode field (USB scanner or camera button).
  SKU is your own code: leave it empty and one is made from the name, e.g.
  `PHILIPS-1001`.
- **Changing a SKU:** allowed any time, also after sales. Every change is recorded,
  old bills keep showing the old SKU, and the old SKU stays an "old code" so printed
  labels keep scanning. To give an old code to another product, remove it on the
  product page first (managers).
- **Labels:** Print Label (product page) or Print Labels (product list, all products
  shown). Products without a barcode get their SKU as the barcode.
- Set the shop name printed on labels with `SHOP_NAME=...` in `.env`.

Details: D16 in [PROJECT_NOTES.md](PROJECT_NOTES.md).

## Styles (offline)

Screens use `static/css/app.css` only; nothing loads from the internet. After adding or
changing CSS classes in templates or forms, rebuild it:

```powershell
.\scripts\build_css.ps1      # Mac: ./scripts/build_css.sh
```

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py test      # Mac: .venv/bin/python manage.py test
```

Requires `DB_USER` to be a role with `CREATEDB` (rms_owner). The suite includes
tamper-detection and two-counter concurrency tests against real PostgreSQL.

## Important

Bills printed by this system are internal sales bills, **not official tax invoices**.

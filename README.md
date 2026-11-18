# Retail Management System

Inventory and billing system for an electronics and hardware shop in Nepal.
In-house only (shop LAN), single shop, Windows. Also runs on a Mac (see
[Mac](#mac)).

**Status:** Ready for use. The shop runs the production copy in `C:\RMS` (see
[Production](#production-crms)); this folder is for development.

**Installing on a Windows PC** (shop or test laptop, no developer tools): see
[INSTALL-WINDOWS.md](INSTALL-WINDOWS.md). Download the ZIP from GitHub, extract it,
double-click **Install Retail Management**.

**Receipt printer and barcode stickers:** see [PRINTERS.md](PRINTERS.md).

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
   PostgreSQL superuser). Or skip this step and use the
   [database in Docker](#development-database-in-docker):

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

5. Staff accounts: on the **Users** page (Owner or Super Admin), or
   `manage.py add_staff <name> --role Cashier|Manager|Owner|"Super Admin"`. Owner = all shop
   work and the Users page; Super Admin (the superuser made in step 4) = the developer, also
   restore, Maintenance and the admin panel (D36).

To start over on a dev machine: `scripts/dev/reset_dev_db.ps1`.

## Development database in Docker

The same PostgreSQL as production (18.6, C.UTF-8, data checksums, the `rms_owner` and
`rms_app` roles) on every developer PC, Windows or Mac, without installing PostgreSQL.
Only the database runs in Docker; the app runs as usual. Development only: the shop PC
does not use Docker (D27 in [PROJECT_NOTES.md](PROJECT_NOTES.md)).

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. In `.env`: `DB_NAME=rms_dev`, `DB_HOST=127.0.0.1` (not `localhost`: on Windows that
   tries IPv6 first, which Docker does not answer, and hangs), `DB_PORT=5434` (so it never
   clashes with a PostgreSQL already installed on 5432, or production on 5433), and a
   `DB_SUPERUSER_PASSWORD`.
3. Build the database with demo data (asks for the owner login's password):

   ```powershell
   .\scripts\dev\reset_docker_db.ps1      # Mac: ./scripts/dev/reset_docker_db.sh
   ```

   Run it again whenever you want to start over. Add the real product list with
   `manage.py load_price_lists` as in step 4 above.

Day to day: `docker compose up -d --wait` starts the database (Docker Desktop also starts
it by itself), `docker compose stop` stops it; the data is kept until the next reset. Then
run the app (`manage.py runserver`) and the tests as usual. `docker compose logs db` shows
the database log. To go back to your own PostgreSQL, set `DB_HOST` and `DB_PORT` back in
`.env`.

The desktop launcher starts its own PostgreSQL from `-PgBin`/`-PgData`; for the Docker
database, use `manage.py runserver` instead.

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

Install, or update after code changes (close the shop system first): double-click
**Install Retail Management** in this folder, or

```powershell
.\scripts\install_production.ps1
```

It downloads Python 3.12, PostgreSQL 18 and the Visual C++ runtime when missing (D35).
The first run creates a new database with random passwords, loads the price lists and
makes the `samrachana` (owner) and `cashier` accounts, whose passwords are chosen at the
first sign-in on that PC (D33). Later runs update the code only; the database and
backups are never touched. Details: D15, D35 in [PROJECT_NOTES.md](PROJECT_NOTES.md).

### Shipping an update (checklist)

Run these in the development folder on the shop PC. The shop PC never uses Docker (D27).

1. **Everything is in `main`.** Each of you works on a branch and merges it into `main` on
   GitHub. Then here:

   ```powershell
   git checkout main
   git pull
   git status          # must say "nothing to commit": the installer refuses uncommitted code
   ```

2. **Tests pass:**

   ```powershell
   .\.venv\Scripts\python.exe manage.py test
   .\.venv\Scripts\python.exe -m unittest launcher.test_launcher
   .\.venv\Scripts\python.exe manage.py check --deploy   # only the DEBUG warning of the dev .env
   ```

3. **Note new migrations** (`git diff --stat <last shop tag> -- */migrations`). They run
   by themselves when the app next opens, and cannot be undone without restoring a backup.
4. **Close the shop system** at a quiet time: close the Retail Management window and wait
   until it is gone (it runs the integrity check and a backup). Check that today's backup
   is in `C:\RMS\backups` and on the USB drive.
5. **Install:** `.\scripts\build_css.ps1` if styles changed, then
   `.\scripts\install_production.ps1`.

6. **Check it:** open **Retail Management** (new migrations run now).
   `C:\RMS\app\RELEASE.txt` shows the commit that was installed. Log in, search a product
   at the POS, open an old bill, open Reports, and open the system on a phone. Do not make
   a test sale: bills can never be deleted. If the update changed phone access, run
   `C:\RMS\Allow Phones (run once).cmd` again.
7. **Mark what the shop runs:**

   ```powershell
   git tag shop-2026-10-28        # today's date
   git push origin --tags
   ```

**Going back** if the new version misbehaves: close the system, `git checkout <previous
shop tag>`, and run the installer again. If the update had **migrations**,
the old code may not work with the new database. Then also restore the backup taken in
step 4 (`restore_backup.ps1 ... -Replace`, below), which **loses every sale made since the
update**, so write those down first. Afterwards `git checkout main`.

New data such as price lists (`manage.py load_price_lists`) is loaded into production only
when the owner asks for it: run it from `C:\RMS\app` with that folder's `.venv`, while the
system is open.

| What | Where |
|------|-------|
| Open the system | Desktop or Start menu: **Retail Management** (`C:\RMS\Retail Management.pyw`) |
| Admin panel (staff, roles) | `http://protocool.local/admin/` (on this PC also `http://127.0.0.1/admin/`) |
| Backups | `C:\RMS\backups`, plus the USB and cloud folders added on the **Backups** page (D32) |
| Settings | `C:\RMS\rms_launcher.json` |
| Logs | `C:\RMS\app\logs` |
| Price lists behind the products | `C:\RMS\documents\price-lists`: the PDF and `Price_List_Sources.xlsx` (a sheet per PDF page) |

**Backups on the same disk do not survive a dead disk or a stolen PC.** Add a USB drive
or a Google Drive / OneDrive folder on the **Backups** page, and keep the recovery sheet at
home.

Restore drill (monthly), or restore after a disaster:

```powershell
.\scripts\restore_backup.ps1 -Dump C:\RMS\backups\<file>.dump            # test only
.\scripts\restore_backup.ps1 -Dump E:\RMS-backups\<file>.dump -Replace   # make it live
```

On a new PC: run the installer (INSTALL-WINDOWS.md), then restore the newest backup on
the **Backups** page (or with `restore_backup.ps1 ... -Replace`). Backups hold the database only: copy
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
- **SKU:** type only a name part (e.g. RIJALCO) or leave it empty; the system adds a
  running number that is never used twice (RIJALCO-1021). The SKU cannot be changed once
  saved, and a barcode cannot be changed once filled in (D28).
- **Vendor code:** optional, the supplier's own code. Searching it finds the item; it is
  shown only when filled in.
- **A new size, angle or company of a product:** open the closest product and press
  **+ Add Similar Product**: the form comes filled in; change the size or angle in the name
  (for another company also the brand and SKU name) and the prices. A name that already
  exists is refused (D30).
- **Prices went up:** search the products in the product list (e.g. "berger"), press
  **Change Prices**, type e.g. 5 (%), check the preview, press Apply. The same page sets
  selling = cost + markup for dealer price lists.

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
  before. Shop name and address default to Bishal Electronics and Hardware, Kageshwari,
  Bistagau; `SHOP_NAME`, `SHOP_ADDRESS` and `SHOP_PHONE` in `.env` change them.
  Details: D25, D34.
- **Items came back** (managers and owner): on the bill, **↩ Return / Replace Items**.
  *Return* (e.g. extra pipes): enter how many of each item and whether it is good (back
  in stock) or damaged (written off); the customer gets the money back, or on a udharo
  bill it comes off what they owe. *Warranty replacement* (e.g. a faulty TV): a good one
  leaves stock, the faulty one is claimed from the supplier or written off; no money.
  Each prints a slip (RET-…) for the customer and the shop. The bill never changes, so
  **Void** is only for a bill made by mistake, and not possible once items came back.
  For an exchange, return the item, then sell the new one as usual. Details: D31.

## Barcodes

- **Barcode scanner (wireless or USB):** plug in its receiver, no setup. Press **Scan** next
  to a box (the box turns green: "Ready: scan the barcode now"), or just scan: a scan while
  the cursor is in no box goes to the page's scan box. At the POS it adds the product to the
  cart; in a product search it opens the product.
- **Camera:** press **Scan**, then **Use camera instead**. Live scanning works in Chrome
  on Android; on a PC it takes a webcam photo, which the system reads (offline).
- **New product:** press **Scan** next to the Barcode field and scan the box. The code stays
  in the field and the cursor moves on; the product is saved only with **Save**.
  SKU is your own code: leave it empty and one is made from the name, e.g.
  `PHILIPS-1001`.
- **Changing a SKU:** allowed any time, also after sales. Every change is recorded,
  old bills keep showing the old SKU, and the old SKU stays an "old code" so printed
  labels keep scanning. To give an old code to another product, remove it on the
  product page first (managers).
- **Labels:** Print Label (product page) or Print Labels (product list, all products
  shown). Products without a barcode get their SKU as the barcode.
- Labels print the shop name (`SHOP_NAME`, see above).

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

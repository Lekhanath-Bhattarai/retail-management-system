# Retail Management System

Inventory and billing system for an electronics and hardware shop in Nepal.
In-house only (shop LAN), single shop, Windows.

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
  (this dev copy; add `-DesktopShortcut` only on a development PC, since it points
  the desktop icon at this folder instead of `C:\RMS`)
- Settings: `launcher\dist\rms_launcher.json` (port, backup folders, browser, ...)
- Backups: `C:\rms-backups`, copied to every folder in `extra_backup_dirs`
  (e.g. a USB drive `E:\rms-backups`) when that drive is plugged in.
- Logs: `logs\launcher.log`, `logs\server.log`, `logs\postgres.log`
- Launcher tests: `.venv\Scripts\python.exe -m unittest launcher.test_launcher`

## Production (C:\RMS)

Install, or update after code changes (close the shop system first):

```powershell
.\scripts\build_css.ps1
.\scripts\build_launcher.ps1
.\scripts\install_production.ps1
```

The first run creates a new database with random passwords and prints the owner
login (also saved in `C:\RMS\secrets\owner-login.txt`; change the password at
`http://127.0.0.1:8765/admin/password_change/`, then delete that file). Later runs
update the code only; the database and backups are never touched. Details: D15
in [PROJECT_NOTES.md](PROJECT_NOTES.md).

| What | Where |
|------|-------|
| Open the system | Desktop: **Retail Management** (`C:\RMS\RetailManagement.exe`) |
| Admin panel (staff, roles) | `http://127.0.0.1:8765/admin/` |
| Backups | `C:\RMS\backups`, plus `E:\RMS-backups` when a USB drive is at E: |
| Settings | `C:\RMS\rms_launcher.json` |
| Logs | `C:\RMS\app\logs` |

**Backups on the same disk do not survive a dead disk or a stolen PC.** Keep a
USB drive at E: (or change `extra_backup_dirs`) and keep a second one at home.

Restore drill (monthly), or restore after a disaster:

```powershell
.\scripts\restore_backup.ps1 -Dump C:\RMS\backups\<file>.dump            # test only
.\scripts\restore_backup.ps1 -Dump E:\RMS-backups\<file>.dump -Replace   # make it live
```

On a new PC: install Python 3.12, copy this folder, unzip PostgreSQL 18, run the three
commands above (the last with `-PgSource <unzipped pgsql folder>`), then restore the
newest backup with `-Replace`.

## Styles (offline)

Screens use `static/css/app.css` only; nothing loads from the internet. After adding or
changing CSS classes in templates or forms, rebuild it:

```powershell
.\scripts\build_css.ps1
```

## Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```

Requires `DB_USER` to be a role with `CREATEDB` (rms_owner). The suite includes
tamper-detection and two-counter concurrency tests against real PostgreSQL.

## Important

Bills printed by this system are internal sales bills, **not official tax invoices**.

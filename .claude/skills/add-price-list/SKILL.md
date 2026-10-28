---
name: add-price-list
description: Enter a supplier price list (PDF or photo) into the shop system the way the owner wants it - every product and size typed into _price_list_data.py with its PDF file and page, loaded with load_price_lists, Price_List_Sources.xlsx rebuilt. Use when someone gives a price list, catalogue page, rate list or photo of prices and asks to add, enter or update those products, or says a list has new prices or new sizes.
---

# Add a supplier price list

The shop's products come from supplier price lists. They are typed into code, not imported
from Excel. The Excel workbook is generated from the code, as a reference for finding the
original page again.

| What | Where |
|---|---|
| The data | `inventory/management/commands/_price_list_data.py` |
| Loads it into a database | `manage.py load_price_lists [--update-prices] [--dry-run]` |
| Writes the reference workbook | `manage.py price_list_workbook <out.xlsx>` |
| The owner's PDFs and the workbook (shop PC) | `C:\RMS\documents\price-lists\` |
| Decisions | `PROJECT_NOTES.md`: D24 (search), D28 (fixed codes, price changes) |

Read the top of `_price_list_data.py` first. Copy the style of the sections already there:
Rijalco (`swr`, `cpvc`) and Berger (`berger`, `berger_items`).

## 1. Read the list completely

- **Text inside the PDF:** check it first. Most lists are scans with no text, so render
  each page with pymupdf at about 2000 px tall and read the images.
- **Dense tables:** crop them into parts and zoom in. Read every number twice.
  A wrong price gets sold at the counter.
- **Sideways pages:** rotate them before reading.
- **For each page, note:** the supplier, what is on it, the date or "effective from",
  and whether prices include 13% VAT.
- **Dealer price or selling price:** "Dealer price list" with no MRP column, or
  "VAT extra", means the price is the shop's **buying** price. An MRP column is the
  selling price.
- **Unreadable price:** use `None` and tell the owner. Never guess a number.
- **"-" on the list:** means that size does not exist, so use `None`.
- **Nothing to load:** skip the cover, contact and terms pages.

## 2. Type it into `_price_list_data.py`

1. **New PDF:**
   - Add a constant for its file name and put it in `SOURCE_FILES`.
   - Add one `PAGES[(file, page)]` row per page that has products:
     `(supplier, what is on it, list/date, VAT text)`.
   - VAT text is "Yes", "MRP", "No, add 13%" or "Not stated".
2. **At the start of each section,** call `source_file(FILE)` and `page(n)`.
   Each product then records exactly where it is printed.
3. **One block per product**, with its sizes:
   `add(category, name, brand, unit, extra_unit, description, [(size, price, pack_qty), ...])`.
   - **Name:** `"<Brand> <Product> [base/shade]"`. The size is added after it, so each
     size becomes its own product, e.g. "Rijalco Single Y 75 mm".
   - **Sizes:** write them as printed ("75 mm", "3/4\" (20 mm)", "0.9/1 L", "40 kg").
   - **Unit:** pcs, m, roll, box, pkt, ctn, set, pair or kg.
   - **Extra unit and pack qty:** fill them only when the list gives a pack quantity
     (ctn, box, bundle, case). The pack price is filled as qty × price.
   - **Category:** reuse a name from `CATEGORIES`. Add a new one there only if none fits.
4. **Dealer (buying) prices:** add each block name to `COST_FROM_LIST`
   (`berger()` does this already). Their cost price is then set too.
5. **A product printed twice** (two pages, same price): enter it once and say so in a
   comment.

## 3. Check before loading

Run a quick script on the data module and confirm:
- no duplicate full names (`" ".join(f"{name} {size}".split())`);
- every block has a `SOURCE_PAGE` that is in `PAGES`;
- every category is in `CATEGORIES`;
- the item count for each page is what you read.

Then update the counts and sheet names in `inventory/tests.py`, `LoadPriceListsTests`.
If the PDF is new, add its sheet prefix to `SHEET_PREFIX` in `price_list_workbook.py`,
and add any page warnings to `NOTES`.

## 4. Load into the development database and test

```powershell
.\.venv\Scripts\python.exe manage.py load_price_lists                            # adds new products only
.\.venv\Scripts\python.exe manage.py load_price_lists --update-prices --dry-run  # a list with new prices: preview
.\.venv\Scripts\python.exe manage.py load_price_lists --update-prices            # save the new prices
.\.venv\Scripts\python.exe manage.py test inventory sales barcodes core --noinput
```

- **Rules the loader keeps (D28):**
  - It never adds a name twice.
  - It never changes a SKU or barcode. They are fixed once saved.
  - It never touches stock.
- **A new size of an existing product** is just another size row. It gets its own SKU number.
- **Price changes:** show the owner the `--dry-run` list before saving.

## 5. Commit and share

- Commit only your own files. Other people work in this repo too, so check `git status`
  and `git diff` before `git add`.
- **Never commit the PDFs or the Excel file.** The GitHub repo is public.
- Push the branch and open a pull request into `main`.

## 6. The shop PC (only when the owner says to)

Production is `C:\RMS`: database `rms`, port 5433, settings in `C:\RMS\app\.env`.

1. **Start the database** if the app is closed:
   `pg_ctl start` (see `start_postgres` in `launcher/rms_launcher.py`).
2. **Back up first:** `pg_dump -F c` into `C:\RMS\backups\rms_rms_<date>_<time>.dump`.
   Check it with `pg_restore --list`.
3. **Load and check:** run `load_price_lists` (with `--update-prices --dry-run` first for
   price changes), with `DB_NAME`, `DB_PORT`, `DB_USER` and `DB_PASSWORD` taken from
   `C:\RMS\app\.env`. Then run `verify_integrity`.
4. **Documents:** copy the new PDF into `C:\RMS\documents\price-lists\` and rebuild
   `Price_List_Sources.xlsx` there with `price_list_workbook`.
   If Excel has the file open, ask the owner to close it.
5. **Stop the database again** if you started it.

## Tell the owner

- How many products were added, and on which pages.
- What was skipped and why (unreadable, "-", printed twice).
- Prices changed (from the dry run).
- Anything to check: VAT not included, dealer prices that need a selling price
  (offer *Change Prices*: selling = cost + markup), odd sizes printed on the list.

from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from inventory.models import Product

from . import _price_list_data as data

FONT = "Arial"
HEAD = PatternFill("solid", start_color="1F3864", end_color="1F3864")
WARN = PatternFill("solid", start_color="FFF2CC", end_color="FFF2CC")
MISSING = PatternFill("solid", start_color="FFC7CE", end_color="FFC7CE")
BOX = Border(*(Side(style="thin", color="BFBFBF"),) * 4)
LINK = Font(name=FONT, size=10, color="0563C1", underline="single")
WRAP = Alignment(wrap_text=True, vertical="top")

# Shown on the Index and on the page's sheet: what the owner should check on that page.
NOTES = {
    3: "CPVC pipe: the list gives one price per size but says pipes come in 3 m and 6 m lengths. "
       "Check which length the price is for.",
    4: 'Brass Threaded Female Tee 1x1-1/4" is printed with 32x15 mm, which does not match; typed as printed.',
    7: "Johnson prices do NOT include 13% VAT.",
    8: "Johnson prices do NOT include 13% VAT.",
    9: "Johnson prices do NOT include 13% VAT.",
    10: "Johnson prices do NOT include 13% VAT. Items 1-16 were not in the PDF.",
    11: "Johnson prices do NOT include 13% VAT.",
    12: 'Reducer Tee 6"x4": price smudged on the scan, not loaded into the system. Add it in the app.',
    13: "Old net price list (2078). Check whether these are selling or buying prices.",
}
PAGE_COLUMNS = [
    ("#", 5), ("Product", 42), ("Size", 26), ("Price (Rs)", 11), ("Pack unit", 9), ("Pack qty", 9),
    ("Pack price (Rs)", 13), ("Name in the shop system", 52), ("SKU", 15), ("Category", 18), ("In the system", 22),
]


def font(**kw):
    return Font(name=FONT, size=kw.pop("size", 10), **kw)


def pdf_page(page):
    return f"PDF page {page}"


def sheet_name(page):
    return f"Page {page:02d}"


def header_row(ws, row, columns):
    for col, (text, width) in enumerate(columns, start=1):
        c = ws.cell(row=row, column=col, value=text)
        c.font = font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BOX
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[row].height = 30


def put(ws, row, values, start=1, number_columns=()):
    for col, value in enumerate(values, start=start):
        c = ws.cell(row=row, column=col, value=value)
        c.font = font()
        c.border = BOX
        if col in number_columns:
            c.number_format = "#,##0"


def link(cell, target, text):
    cell.value, cell.hyperlink, cell.font = text, target, LINK


class Command(BaseCommand):
    help = (
        f"Writes Price_List_Sources.xlsx: for every page of {data.SOURCE_FILE} the products typed from it, "
        "with their name and SKU in the shop system. Keep it in the folder with the PDF; its links open it."
    )

    def add_arguments(self, parser):
        parser.add_argument("out", help=r"e.g. C:\RMS\documents\price-lists\Price_List_Sources.xlsx")

    def handle(self, *args, out, **options):
        self.sku = dict(Product.objects.values_list("name", "sku"))
        wb = Workbook()
        self.index(wb.active)
        for page in data.PAGES:
            self.page_sheet(wb.create_sheet(sheet_name(page)), page)
        count = self.all_products(wb.create_sheet("All Products"))
        wb.save(out)
        self.stdout.write(self.style.SUCCESS(f"Saved {Path(out).resolve()} ({count} items)"))

    def items(self, page):
        """(block, size, price, qty, name in the system, SKU or "") for every size printed on `page`."""
        for block in data.BLOCKS:
            if data.SOURCE_PAGE[block[1]] == page:
                for size, price, qty in block[6]:
                    name = " ".join(f"{block[1]} {size}".split())
                    yield block, size, price, qty, name, self.sku.get(name, "")

    def index(self, ws):
        ws.title = "Index"
        ws["A1"] = "Price lists behind the shop's products"
        ws["A1"].font = font(size=14, bold=True, color="1F3864")
        ws["A2"] = (f"Source file: {data.SOURCE_FILE} (in this folder). Every product in the shop system is listed "
                    f"on the sheet of the page it was typed from; the PDF link opens the original. "
                    f"Made {date.today():%Y-%m-%d} from the shop system. Keep this folder together.")
        ws["A2"].font = font(color="595959")
        ws["A2"].alignment = WRAP
        ws.merge_cells("A2:J2")
        ws.row_dimensions[2].height = 42
        header_row(ws, 4, [("Page", 7), ("Supplier", 14), ("What is on it", 40), ("List / date", 36),
                           ("Prices incl. 13% VAT", 14), ("Products", 10), ("Sizes (items)", 12),
                           ("Open sheet", 12), ("In the PDF", 14), ("Check", 60)])
        row = 5
        for page, (supplier, what, source, vat) in data.PAGES.items():
            items = list(self.items(page))
            put(ws, row, [page, supplier, what, source, vat, len({i[0][1] for i in items}), len(items)])
            link(ws.cell(row=row, column=8), f"#'{sheet_name(page)}'!A1", sheet_name(page))
            link(ws.cell(row=row, column=9), data.SOURCE_FILE, pdf_page(page))
            note = ws.cell(row=row, column=10, value=NOTES.get(page, ""))
            note.font = font()
            if page in NOTES:
                note.fill = WARN
            for col in range(1, 11):
                ws.cell(row=row, column=col).border = BOX
                ws.cell(row=row, column=col).alignment = WRAP
            row += 1
        ws.cell(row=row, column=5, value="Total").font = font(bold=True)
        for col, letter in ((6, "F"), (7, "G")):
            ws.cell(row=row, column=col, value=f"=SUM({letter}5:{letter}{row - 1})").font = font(bold=True)
        link(ws.cell(row=row + 2, column=1), "#'All Products'!A1", "All products on one sheet")
        link(ws.cell(row=row + 3, column=1), data.SOURCE_FILE, f"Open the whole PDF ({data.SOURCE_FILE})")
        ws.freeze_panes = "A5"

    def page_sheet(self, ws, page):
        supplier, what, source, vat = data.PAGES[page]
        ws["A1"] = f"Page {page} — {supplier}: {what}"
        ws["A1"].font = font(size=13, bold=True, color="1F3864")
        ws["A2"] = f"{source} · Prices incl. 13% VAT: {vat}"
        ws["A2"].font = font(color="595959")
        link(ws["A3"], data.SOURCE_FILE, f"Open the original: {data.SOURCE_FILE}, page {page}")
        link(ws["E3"], "#'Index'!A1", "Back to Index")
        if page in NOTES:
            ws["A4"] = NOTES[page]
            ws["A4"].font = font(bold=True, color="9C5700")
            ws["A4"].fill = WARN
            ws.merge_cells("A4:K4")
        header_row(ws, 6, PAGE_COLUMNS)
        row = 7
        for n, (block, size, price, qty, name, sku) in enumerate(self.items(page), start=1):
            pack = bool(block[4] and qty and qty > 1)
            status = "Yes" if sku else ("No: price unreadable" if price is None else "No")
            put(ws, row, [n, block[1], size or "-", price, block[4] if pack else "", qty if pack else "",
                          qty * price if pack and price is not None else "", name, sku, block[0], status],
                number_columns=(4, 7))
            if not sku:
                for col in range(1, len(PAGE_COLUMNS) + 1):
                    ws.cell(row=row, column=col).fill = MISSING
            row += 1
        ws.freeze_panes = "C7"
        ws.auto_filter.ref = f"A6:K{row - 1}"

    def all_products(self, ws):
        header_row(ws, 1, [("Page", 7), ("Supplier", 14), ("Category", 18), ("Name in the shop system", 60),
                           ("SKU", 15), ("Price (Rs)", 11), ("Pack", 22), ("In the PDF", 13)])
        row = 2
        for page, (supplier, *_) in data.PAGES.items():
            for block, size, price, qty, name, sku in self.items(page):
                pack = f"1 {block[4]} = {qty}" if block[4] and qty and qty > 1 else ""
                put(ws, row, [page, supplier, block[0], name, sku or "(not in system)", price, pack], number_columns=(6,))
                link(ws.cell(row=row, column=8), data.SOURCE_FILE, pdf_page(page))
                row += 1
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:H{row - 1}"
        return row - 2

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
BERGER_NOTE = ("Dealer price = your buying price, VAT extra. Loaded as cost price; the selling price is the "
               "same until you set yours.")
NOTES = {
    (data.RIJALCO_PDF, 3): "CPVC pipe: the list gives one price per size but says pipes come in 3 m and 6 m lengths. "
       "Check which length the price is for.",
    (data.RIJALCO_PDF, 4): 'Brass Threaded Female Tee 1x1-1/4" is printed with 32x15 mm, which does not match; typed as printed.',
    (data.RIJALCO_PDF, 7): "Johnson prices do NOT include 13% VAT.",
    (data.RIJALCO_PDF, 8): "Johnson prices do NOT include 13% VAT.",
    (data.RIJALCO_PDF, 9): "Johnson prices do NOT include 13% VAT.",
    (data.RIJALCO_PDF, 10): "Johnson prices do NOT include 13% VAT. Items 1-16 were not in the PDF.",
    (data.RIJALCO_PDF, 11): "Johnson prices do NOT include 13% VAT.",
    (data.RIJALCO_PDF, 12): 'Reducer Tee 6"x4": price smudged on the scan, not loaded into the system. Add it in the app.',
    (data.RIJALCO_PDF, 13): "Old net price list (2078). Check whether these are selling or buying prices.",
    (data.BERGER_PDF, 2): BERGER_NOTE + " Sizes as printed (0.9/1 L etc.): white/P0 bases come in 1/4/10/20 L, "
                          "W1 & P1 in 0.9/3.6/9/18/20 L, other bases in 0.9/3.6/9/18 L.",
    (data.BERGER_PDF, 3): BERGER_NOTE + " Sizes as printed: see the base note on page 2.",
    (data.BERGER_PDF, 4): BERGER_NOTE + " Waterproof Putty is printed here and on page 6; it is one product.",
    (data.BERGER_PDF, 5): BERGER_NOTE + " Swimming pool enamel, road marking and Robbiazac are made to order only.",
    (data.BERGER_PDF, 6): BERGER_NOTE + " Waterproof Putty: see page 4.",
    (data.BERGER_PDF, 7): BERGER_NOTE,
    (data.BERGER_POPULAR_PDF, 1): BERGER_NOTE,
    (data.EVOKE_PHOTO, 1): ("A photo of the list. MRP; VAT not stated. Basin Mixer and Nozzle Bib Cock are handwritten "
                            "on it. One price for the Fusion, Alive, Font and Eva designs."),
    (data.NEPATOP_PDF, 1): ("Dealer price = your buying price, VAT extra. Loaded as cost price; the selling price is the "
                            "same until you set yours. Pipes per metre (3 m lengths)."),
    (data.PIDILITE_PDF, 1): "Page 2 (Dr. Fixit) is the same as the Rijalco PDF page 6, same prices: not entered twice.",
    (data.ASIAN_PDF, 1): ("MRP loaded as selling price, Landing as cost price. Pack sizes are printed without a unit: "
                          "litres assumed (kg for textures)."),
    (data.ASIAN_PDF, 2): ("Where a size is printed as 1 twice, the second (about half the price) was taken as 500 ml. "
                          "Touch Wood's smallest size is printed as 0: not loaded. Crack Seal MRP 863 vs landing 270: "
                          "check. Premium Gloss EB20 1 L costs more than EB1-EB16 1 L, as printed."),
    (data.ASIAN_PDF, 3): ("AMPRO small tin MRP 667 is more than its 1 L (663): not loaded, check. Tractor Emulsion "
                          "Advance TA 13 prints 5 L where the other bases have 4 L. Machine colourants and Exterior "
                          "Wall Putty (K) have no MRP: landing price used as both cost and selling price."),
    (data.ASTRAL_PDF, 1): "A scan. MRP incl. VAT. Resibond SL Grey 85 ml is printed on page 2; listed here with its 20 ml.",
    (data.NEPATOP_FITTINGS_PDF, 1): ("Dealer price = your buying price, VAT extra; selling price the same until you set "
                                     "yours. The second Reducer Tee row's first size is printed 25*20*20 again (221.20): "
                                     "not loaded, check the size."),
    (data.EVOKE_PDF, 1): ("MRP; VAT not stated. Page 2 (Evoke Lite) is the same as the photo list: not entered twice. "
                          "S/L Basin Mixer Cube is printed twice at the same price."),
}
SHEET_PREFIX = {data.RIJALCO_PDF: "Page", data.BERGER_PDF: "Berger", data.BERGER_POPULAR_PDF: "Berger Popular",
                data.EVOKE_PHOTO: "Evoke", data.NEPATOP_PDF: "Nepatop", data.PIDILITE_PDF: "Pidilite",
                data.ASIAN_PDF: "Asian Paints", data.ASTRAL_PDF: "Astral", data.NEPATOP_FITTINGS_PDF: "Nepatop Fittings",
                data.EVOKE_PDF: "Evoke Ranges"}
PAGE_COLUMNS = [
    ("#", 5), ("Product", 42), ("Size", 26), ("Price (Rs)", 11), ("Pack unit", 9), ("Pack qty", 9),
    ("Pack price (Rs)", 13), ("Name in the shop system", 52), ("System code", 15), ("Category", 18), ("In the system", 22),
]


def font(**kw):
    return Font(name=FONT, size=kw.pop("size", 10), **kw)


def pdf_page(source):
    return f"PDF page {source[1]}"


def sheet_name(source):
    """("DPL 2082-83.pdf", 2) -> "Berger 02"."""
    file, page = source
    return f"{SHEET_PREFIX[file]} {page:02d}"


def price_type(name):
    return "Dealer (cost)" if name in data.COST_FROM_LIST else "Selling"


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
        "Writes Price_List_Sources.xlsx: for every page of the price-list PDFs the products typed from it, "
        "with their name and system code in the shop system. Keep it in the folder with the PDFs; its links open them."
    )

    def add_arguments(self, parser):
        parser.add_argument("out", help=r"e.g. C:\RMS\documents\price-lists\Price_List_Sources.xlsx")

    def handle(self, *args, out, **options):
        self.sku = dict(Product.objects.values_list("name", "sku"))
        wb = Workbook()
        self.index(wb.active)
        for source in data.PAGES:
            self.page_sheet(wb.create_sheet(sheet_name(source)), source)
        count = self.all_products(wb.create_sheet("All Products"))
        wb.save(out)
        self.stdout.write(self.style.SUCCESS(f"Saved {Path(out).resolve()} ({count} items)"))

    def items(self, source):
        """(block, size, price, qty, name in the system, SKU or "") for every size printed on `source` (file, page)."""
        for block in data.BLOCKS:
            if data.SOURCE_PAGE[block[1]] == source:
                for size, price, qty, *_ in block[6]:
                    name = " ".join(f"{block[1]} {size}".split())
                    yield block, size, price, qty, name, self.sku.get(name, "")

    def index(self, ws):
        ws.title = "Index"
        ws["A1"] = "Price lists behind the shop's products"
        ws["A1"].font = font(size=14, bold=True, color="1F3864")
        ws["A2"] = (f"Source files: {', '.join(data.SOURCE_FILES)} (in this folder). Every product in the shop "
                    f"system is listed on the sheet of the page it was typed from; the PDF link opens the original. "
                    f"Made {date.today():%Y-%m-%d} from the shop system. Keep this folder together.")
        ws["A2"].font = font(color="595959")
        ws["A2"].alignment = WRAP
        ws.merge_cells("A2:K2")
        ws.row_dimensions[2].height = 42
        header_row(ws, 4, [("PDF file", 30), ("Page", 7), ("Supplier", 14), ("What is on it", 40), ("List / date", 36),
                           ("Prices incl. 13% VAT", 14), ("Products", 10), ("Sizes (items)", 12),
                           ("Open sheet", 12), ("In the PDF", 14), ("Check", 60)])
        row = 5
        for source, (supplier, what, listed, vat) in data.PAGES.items():
            items = list(self.items(source))
            put(ws, row, [*source, supplier, what, listed, vat, len({i[0][1] for i in items}), len(items)])
            link(ws.cell(row=row, column=9), f"#'{sheet_name(source)}'!A1", sheet_name(source))
            link(ws.cell(row=row, column=10), source[0], pdf_page(source))
            note = ws.cell(row=row, column=11, value=NOTES.get(source, ""))
            note.font = font()
            if source in NOTES:
                note.fill = WARN
            for col in range(1, 12):
                ws.cell(row=row, column=col).border = BOX
                ws.cell(row=row, column=col).alignment = WRAP
            row += 1
        ws.cell(row=row, column=6, value="Total").font = font(bold=True)
        for col, letter in ((7, "G"), (8, "H")):
            ws.cell(row=row, column=col, value=f"=SUM({letter}5:{letter}{row - 1})").font = font(bold=True)
        link(ws.cell(row=row + 2, column=1), "#'All Products'!A1", "All products on one sheet")
        for n, file in enumerate(data.SOURCE_FILES, start=3):
            link(ws.cell(row=row + n, column=1), file, f"Open {file}")
        ws.freeze_panes = "A5"

    def page_sheet(self, ws, source):
        file, page = source
        supplier, what, listed, vat = data.PAGES[source]
        ws["A1"] = f"{file}, page {page} — {supplier}: {what}"
        ws["A1"].font = font(size=13, bold=True, color="1F3864")
        ws["A2"] = f"{listed} · Prices incl. 13% VAT: {vat}"
        ws["A2"].font = font(color="595959")
        link(ws["A3"], file, f"Open the original: {file}, page {page}")
        link(ws["E3"], "#'Index'!A1", "Back to Index")
        if source in NOTES:
            ws["A4"] = NOTES[source]
            ws["A4"].font = font(bold=True, color="9C5700")
            ws["A4"].fill = WARN
            ws.merge_cells("A4:K4")
        header_row(ws, 6, PAGE_COLUMNS)
        row = 7
        for n, (block, size, price, qty, name, sku) in enumerate(self.items(source), start=1):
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
        header_row(ws, 1, [("PDF file", 30), ("Page", 7), ("Supplier", 14), ("Category", 18),
                           ("Name in the shop system", 60), ("System code", 15), ("Price (Rs)", 11), ("Price type", 13),
                           ("Pack", 16), ("In the PDF", 13)])
        row = 2
        for source, (supplier, *_) in data.PAGES.items():
            for block, size, price, qty, name, sku in self.items(source):
                pack = f"1 {block[4]} = {qty}" if block[4] and qty and qty > 1 else ""
                put(ws, row, [*source, supplier, block[0], name, sku or "(not in system)", price,
                              price_type(block[1]), pack], number_columns=(7,))
                link(ws.cell(row=row, column=10), source[0], pdf_page(source))
                row += 1
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:J{row - 1}"
        return row - 2

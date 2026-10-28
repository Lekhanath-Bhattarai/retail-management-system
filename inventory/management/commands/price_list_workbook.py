from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from inventory.models import Product

from . import _price_list_data as data

FONT = "Arial"
HEAD = PatternFill("solid", start_color="1F3864", end_color="1F3864")
MISSING = PatternFill("solid", start_color="FFC7CE", end_color="FFC7CE")
BOX = Border(*(Side(style="thin", color="BFBFBF"),) * 4)
COLUMNS = [
    ("Page", 7), ("Supplier", 14), ("Category", 18), ("Name in the shop system", 60), ("SKU", 15),
    ("Price (Rs)", 11), ("Pack", 16), ("Prices incl. 13% VAT", 14),
]


def font(**kw):
    return Font(name=FONT, size=kw.pop("size", 10), **kw)


class Command(BaseCommand):
    help = (
        "Writes one Excel list of every product typed from the price lists, with the page of "
        f"{data.SOURCE_FILE} it is printed on and its SKU in the shop system."
    )

    def add_arguments(self, parser):
        parser.add_argument("out", help=r"e.g. C:\RMS\documents\price-lists\Price_List_Products.xlsx")

    def handle(self, *args, out, **options):
        sku = dict(Product.objects.values_list("name", "sku"))
        wb = Workbook()
        ws = wb.active
        ws.title = "Products"
        ws["A1"] = f"Products from the price lists · Page = page number in {data.SOURCE_FILE}"
        ws["A1"].font = font(size=13, bold=True, color="1F3864")
        ws["A2"] = f"Made {date.today():%Y-%m-%d} from the shop system. Red rows are not in the system."
        ws["A2"].font = font(color="595959")
        for col, (text, width) in enumerate(COLUMNS, start=1):
            c = ws.cell(row=4, column=col, value=text)
            c.font = font(bold=True, color="FFFFFF")
            c.fill = HEAD
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = BOX
            ws.column_dimensions[c.column_letter].width = width

        row = 5
        for page, (supplier, _what, _source, vat) in data.PAGES.items():
            for block in data.BLOCKS:
                if data.SOURCE_PAGE[block[1]] != page:
                    continue
                extra = block[4]
                for size, price, qty in block[6]:
                    name = " ".join(f"{block[1]} {size}".split())
                    pack = f"1 {extra} = {qty}" if extra and qty and qty > 1 else ""
                    values = [page, supplier, block[0], name, sku.get(name, "(not in system)"), price, pack, vat]
                    for col, value in enumerate(values, start=1):
                        c = ws.cell(row=row, column=col, value=value)
                        c.font = font()
                        c.border = BOX
                        if name not in sku:
                            c.fill = MISSING
                    ws.cell(row=row, column=6).number_format = "#,##0"
                    row += 1
        ws.freeze_panes = "A5"
        ws.auto_filter.ref = f"A4:H{row - 1}"
        wb.save(out)
        self.stdout.write(self.style.SUCCESS(f"Saved {Path(out).resolve()} ({row - 5} items)"))

import json

from django.core.management.base import BaseCommand
from django.db.models import Max

from inventory.models import Product
from sales.models import Customer, Sale, SaleReturn


class Command(BaseCommand):
    help = (
        "What a database holds, as JSON: the Backups page shows it before a restore, so the "
        "owner can see it is the right backup (D32). The launcher runs it on the restored copy."
    )

    def handle(self, *args, **options):
        last_bill = Sale.objects.order_by("-created_at").first()
        product_change = Product.objects.aggregate(at=Max("updated_at"))["at"]
        summary = {
            "products": Product.objects.count(),
            "customers": Customer.objects.count(),
            "bills": Sale.objects.count(),
            "returns": SaleReturn.objects.count(),
            "last_bill": last_bill.bill_number if last_bill else "",
            "last_bill_at": last_bill.created_at.isoformat() if last_bill else "",
            "last_product_change": product_change.isoformat() if product_change else "",
        }
        self.stdout.write(json.dumps(summary))

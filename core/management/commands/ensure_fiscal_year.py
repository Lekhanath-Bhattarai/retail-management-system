import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import FiscalYear


class Command(BaseCommand):
    help = "Create the Nepal fiscal year for today (and optionally the next one) if missing."

    def add_arguments(self, parser):
        parser.add_argument("--next", action="store_true", help="Also create next fiscal year.")

    def handle(self, *args, **options):
        fy = FiscalYear.objects.ensure_for(timezone.localdate())
        self.stdout.write(f"Current: FY {fy.code} ({fy.start_date} to {fy.end_date})")
        if options["next"]:
            nxt = FiscalYear.objects.ensure_for(fy.end_date + datetime.timedelta(days=1))
            self.stdout.write(f"Next:    FY {nxt.code} ({nxt.start_date} to {nxt.end_date})")

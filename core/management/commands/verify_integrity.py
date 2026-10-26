import logging

from django.core.management.base import BaseCommand, CommandError

from core.integrity import verify_all

logger = logging.getLogger("rms.integrity")


class Command(BaseCommand):
    help = (
        "Check hash chains, stock ledger, every bill, bill numbering and database "
        "privileges. Exits with an error if anything is wrong. Run nightly."
    )

    def handle(self, *args, **options):
        report = verify_all()

        for chain, (seq, row_hash) in report.chain_heads.items():
            self.stdout.write(f"  {chain:<15} {seq:>8} rows   head {row_hash[:16] or '-'}")

        if report.ok:
            logger.info("Integrity check passed: %s", report.counts)
            self.stdout.write(self.style.SUCCESS("Integrity check passed. All records are consistent."))
            return

        for problem in report.problems:
            logger.error("Integrity problem: %s", problem)
            self.stderr.write(self.style.ERROR(problem))
        raise CommandError(f"Integrity check FAILED with {len(report.problems)} problem(s).")

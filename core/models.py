import datetime

from django.db import IntegrityError, models, transaction
from django.db.models import F, Q
from django.db.models.functions import Now

from .fiscal import fiscal_year_for


class ChainedRecord(models.Model):
    """
    Abstract base for append-only ledger tables.

    A BEFORE INSERT trigger (core_chain_insert) fills these columns: each row
    stores the SHA-256 of its own content plus the previous row's hash, so any
    later edit, deletion or insertion in the middle breaks the chain and is
    reported by `manage.py verify_integrity`.

    Rules for chained tables (see D8 in PROJECT_NOTES.md):
    - never rename or retype an existing column;
    - new columns must be nullable with no default, so old rows hash the same.
    """

    chain_seq = models.BigIntegerField(unique=True, db_default=0, editable=False)
    prev_hash = models.CharField(max_length=64, db_default="", editable=False)
    row_hash = models.CharField(max_length=64, db_default="", editable=False)

    class Meta:
        abstract = True


class FiscalYearManager(models.Manager):
    def covering(self, day: datetime.date):
        return self.filter(start_date__lte=day, end_date__gte=day).first()

    def ensure_for(self, day: datetime.date) -> "FiscalYear":
        """Return the fiscal year containing `day`, creating it if needed."""
        existing = self.covering(day)
        if existing:
            return existing
        code, start, end = fiscal_year_for(day)
        try:
            with transaction.atomic():
                return self.create(code=code, start_date=start, end_date=end)
        except IntegrityError:
            # Another counter created it at the same moment.
            return self.get(code=code)


class FiscalYear(models.Model):
    """Nepal fiscal year (1 Shrawan to the last day of Asar). Append-only."""

    code = models.CharField(max_length=7, unique=True, help_text="e.g. 2083-84")
    start_date = models.DateField(unique=True)
    end_date = models.DateField(unique=True)
    created_at = models.DateTimeField(db_default=Now(), editable=False)

    objects = FiscalYearManager()

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gt=F("start_date")),
                name="core_fy_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"FY {self.code}"


class DocumentSequence(models.Model):
    """
    Gapless counters, one per document type and fiscal year.

    Only the database trigger that numbers bills writes to this table; the
    app role has no INSERT/UPDATE privilege on it. Because the counter is
    incremented inside the same transaction as the bill insert, a rolled-back
    sale also rolls back its number, so numbers never skip.
    """

    name = models.CharField(max_length=32)
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT)
    last_value = models.BigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["name", "fiscal_year"], name="core_docseq_name_fy_uniq"
            ),
            models.CheckConstraint(
                condition=Q(last_value__gte=0), name="core_docseq_non_negative"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} {self.fiscal_year.code}: {self.last_value}"


class Access(models.Model):
    """No table: only holds the permissions for the Users and Backups pages (D36)."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ("manage_staff", "Can add staff and set their roles and permissions"),
            ("manage_backups", "Can back up now and choose backup folders"),
        ]


class AuditLog(ChainedRecord):
    """
    Row-level change history written by the core_audit_row() trigger for
    products, categories, customers, users, groups and permissions.
    Append-only and hash-chained.
    """

    class Action(models.TextChoices):
        INSERT = "I", "Created"
        UPDATE = "U", "Changed"
        DELETE = "D", "Deleted"

    occurred_at = models.DateTimeField(db_default=Now(), editable=False)
    table_name = models.CharField(max_length=63)
    row_pk = models.CharField(max_length=64)
    action = models.CharField(max_length=1, choices=Action.choices)
    old_data = models.JSONField(null=True, blank=True)
    new_data = models.JSONField(null=True, blank=True)
    app_user_id = models.BigIntegerField(
        null=True, blank=True, help_text="Django user who made the change, if known."
    )
    db_user = models.CharField(max_length=63, help_text="PostgreSQL role that ran the change.")
    txid = models.BigIntegerField(help_text="PostgreSQL transaction id.")

    class Meta:
        ordering = ["-chain_seq"]
        indexes = [
            models.Index(fields=["table_name", "row_pk"], name="core_audit_table_row_idx"),
            models.Index(fields=["-occurred_at"], name="core_audit_time_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} {self.table_name}#{self.row_pk}"

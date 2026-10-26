from django.contrib import admin

from .models import AuditLog, DocumentSequence, FiscalYear


class ReadOnlyAdmin(admin.ModelAdmin):
    """Ledger and history rows are written only by the system."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(FiscalYear)
class FiscalYearAdmin(ReadOnlyAdmin):
    list_display = ("code", "start_date", "end_date", "created_at")


@admin.register(DocumentSequence)
class DocumentSequenceAdmin(ReadOnlyAdmin):
    list_display = ("name", "fiscal_year", "last_value")


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("chain_seq", "occurred_at", "action", "table_name", "row_pk", "app_user_id", "db_user")
    list_filter = ("action", "table_name")
    search_fields = ("row_pk",)
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_view_permission(self, request, obj=None):
        return request.user.has_perm("core.view_auditlog")

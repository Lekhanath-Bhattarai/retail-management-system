from django.contrib import admin

from core.admin import ReadOnlyAdmin

from .models import Category, Product, ProductOldCode, ProductSkuHistory, StockMovement


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "is_active", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)


class StockMovementInline(admin.TabularInline):
    model = StockMovement
    extra = 0
    can_delete = False
    readonly_fields = (
        "movement_type",
        "quantity_change",
        "previous_quantity",
        "new_quantity",
        "reason",
        "reference",
        "notes",
        "performed_by",
        "created_at",
    )

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name",
        "category",
        "brand",
        "unit",
        "cost_price",
        "selling_price",
        "current_stock",
        "reorder_threshold",
        "is_active",
    )
    list_filter = ("category", "unit", "is_active")
    search_fields = ("sku", "barcode", "vendor_code", "name", "brand", "model_number")
    readonly_fields = ("current_stock", "created_at", "updated_at")
    inlines = [StockMovementInline]

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None:
            fields.append("sku")  # fixed once saved (D28, DB trigger enforces too)
            if obj.barcode:
                fields.append("barcode")
            if obj.stock_movements.exists():
                fields.append("unit")  # locked once stock history exists (DB trigger enforces too)
        return fields

    def save_model(self, request, obj, form, change):
        from .services import create_product, update_product

        if change:
            update_product(obj, changed_by=request.user)
        else:
            create_product(obj, created_by=request.user)
    fieldsets = (
        (
            "Product Identification",
            {
                "fields": (
                    "name",
                    "sku",
                    "barcode",
                    "vendor_code",
                    "category",
                    "brand",
                    "model_number",
                    "description",
                    "is_active",
                )
            },
        ),
        (
            "Pricing (NPR)",
            {
                "fields": ("unit", "cost_price", "selling_price"),
            },
        ),
        (
            "Stock & Thresholds (Updated via Stock Movements Only)",
            {
                "fields": ("current_stock", "reorder_threshold"),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
            },
        ),
    )


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "product",
        "movement_type",
        "quantity_change",
        "previous_quantity",
        "new_quantity",
        "reason",
        "reference",
        "performed_by",
    )
    list_filter = ("movement_type", "created_at")
    search_fields = ("product__sku", "product__name", "reason", "reference", "notes")
    readonly_fields = (
        "product",
        "movement_type",
        "quantity_change",
        "previous_quantity",
        "new_quantity",
        "reason",
        "reference",
        "notes",
        "performed_by",
        "created_at",
    )

    def has_add_permission(self, request):
        # Stock movements must go through Product.record_stock_movement()
        # so current_stock and the ledger remain transactionally synchronized.
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProductSkuHistory)
class ProductSkuHistoryAdmin(ReadOnlyAdmin):
    """Every SKU change, written by the database (D17)."""

    list_display = ("changed_at", "product", "old_sku", "new_sku", "changed_by")
    search_fields = ("old_sku", "new_sku", "product__name")


@admin.register(ProductOldCode)
class ProductOldCodeAdmin(ReadOnlyAdmin):
    """Former SKUs that still scan; removed from the product page (D17)."""

    list_display = ("code", "product", "created_at", "removed_at", "removed_by")
    list_filter = (("removed_at", admin.EmptyFieldListFilter),)
    search_fields = ("code", "product__name", "product__sku")

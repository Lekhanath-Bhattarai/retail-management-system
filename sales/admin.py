from django.contrib import admin

from core.admin import ReadOnlyAdmin

from .models import Customer, Payment, Sale, SaleLineItem, SaleVoid


class SaleLineItemInline(admin.TabularInline):
    model = SaleLineItem
    extra = 0
    can_delete = False
    readonly_fields = ("product", "quantity", "unit_selling_price", "unit_cost_price", "line_total", "stock_movement")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class PaymentInline(admin.TabularInline):
    model = Payment
    extra = 0
    can_delete = False
    readonly_fields = ("kind", "method", "amount", "received_by", "received_at", "notes")

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Sale)
class SaleAdmin(ReadOnlyAdmin):
    list_display = ("bill_number", "created_at", "customer_name", "total_amount", "payment_method_at_sale", "cashier")
    list_filter = ("payment_method_at_sale", "fiscal_year")
    search_fields = ("bill_number", "customer_name", "customer_phone")
    inlines = [SaleLineItemInline, PaymentInline]


@admin.register(SaleVoid)
class SaleVoidAdmin(ReadOnlyAdmin):
    list_display = ("sale", "voided_by", "voided_at", "reason")


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = ("sale", "kind", "method", "amount", "received_by", "received_at")
    list_filter = ("kind", "method")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "is_active", "created_at")
    search_fields = ("name", "phone")
    list_filter = ("is_active",)

    def has_delete_permission(self, request, obj=None):
        return False

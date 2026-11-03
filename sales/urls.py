from django.urls import path
from . import views

app_name = "sales"

urlpatterns = [
    path("pos/", views.pos_counter, name="pos_counter"),
    path("pos/scan/", views.pos_scan, name="pos_scan"),
    path("pos/scan/live/", views.pos_scan_live, name="pos_scan_live"),
    path("pos/cart/", views.pos_cart, name="pos_cart"),
    path("pos/search/", views.pos_search, name="pos_search"),
    path("pos/add/<int:product_id>/", views.pos_add_item, name="pos_add_item"),
    path("pos/line/<int:line_id>/", views.pos_line_update, name="pos_line_update"),
    path("pos/line/<int:line_id>/remove/", views.pos_line_remove, name="pos_line_remove"),
    path("pos/clear/", views.pos_clear_cart, name="pos_clear_cart"),
    path("pos/checkout/", views.pos_checkout, name="pos_checkout"),
    path("sales/", views.sale_list, name="sale_list"),
    path("sales/<int:pk>/", views.sale_detail, name="sale_detail"),
    path("sales/<int:pk>/void/", views.sale_void, name="sale_void"),
    path("sales/<int:pk>/settle/", views.sale_settle_credit, name="sale_settle_credit"),
    path("sales/<int:pk>/return/", views.sale_return, name="sale_return"),
    path("returns/<int:pk>/", views.return_detail, name="return_detail"),
    path("pos/customer/", views.pos_customer, name="pos_customer"),
    path("customers/", views.customer_list, name="customer_list"),
    path("customers/<int:pk>/", views.customer_detail, name="customer_detail"),
    path("customers/<int:pk>/payment/", views.customer_receive_payment, name="customer_receive_payment"),
    path("reports/", views.sales_report, name="sales_report"),
    path("reports/price-changes/", views.price_changes, name="price_changes"),
]
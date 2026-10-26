from django.urls import path
from . import views

app_name = "sales"

urlpatterns = [
    path("pos/", views.pos_counter, name="pos_counter"),
    path("pos/add/<int:product_id>/", views.pos_add_item, name="pos_add_item"),
    path("pos/update/<int:product_id>/", views.pos_update_item, name="pos_update_item"),
    path("pos/clear/", views.pos_clear_cart, name="pos_clear_cart"),
    path("pos/checkout/", views.pos_checkout, name="pos_checkout"),
    path("sales/", views.sale_list, name="sale_list"),
    path("sales/<int:pk>/", views.sale_detail, name="sale_detail"),
    path("sales/<int:pk>/void/", views.sale_void, name="sale_void"),
    path("sales/<int:pk>/settle/", views.sale_settle_credit, name="sale_settle_credit"),
    path("reports/", views.sales_report, name="sales_report"),
]
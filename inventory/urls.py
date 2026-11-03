from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("products/", views.product_list, name="product_list"),
    path("products/search/", views.product_search, name="product_search"),
    path("products/prices/", views.price_change, name="price_change"),
    path("products/add/", views.product_create, name="product_create"),
    path("products/<int:pk>/", views.product_detail, name="product_detail"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/adjust/", views.stock_adjust, name="stock_adjust"),
    path("products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path("products/<int:pk>/status/", views.product_status, name="product_status"),    path(
        "products/<int:pk>/old-codes/<int:code_pk>/remove/",
        views.old_code_remove,
        name="old_code_remove",
    ),
    path("products/<int:pk>/packs/add/", views.pack_save, name="pack_add"),
    path("products/<int:pk>/packs/<int:pack_pk>/", views.pack_save, name="pack_edit"),
    path("products/<int:pk>/packs/<int:pack_pk>/remove/", views.pack_remove, name="pack_remove"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/quick-add/", views.category_quick_add, name="category_quick_add"),
    path("categories/<int:pk>/status/", views.category_status, name="category_status"),
    path("categories/<int:pk>/remove/", views.category_delete, name="category_delete"),
    path("movements/", views.movement_list, name="movement_list"),
]
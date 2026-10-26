from django.urls import path

from . import views

app_name = "barcodes"

urlpatterns = [
    path("photo/find/", views.photo_find, name="photo_find"),
    path("lookup/", views.lookup, name="lookup"),
    path("labels/", views.labels, name="labels"),
]

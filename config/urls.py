from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
    path("mobile/", core_views.mobile_access, name="mobile_access"),
    path("mobile/card/", core_views.mobile_card, name="mobile_card"),
    path("mobile/shop-certificate.crt", core_views.mobile_certificate, name="mobile_certificate"),
    path("manifest.webmanifest", core_views.web_manifest, name="web_manifest"),
    path("icons/<int:size>.png", core_views.app_icon, name="app_icon"),
    path("barcodes/", include("barcodes.urls")),
    path("", include("inventory.urls")),
    path("", include("sales.urls")),
]
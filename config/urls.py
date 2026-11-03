from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import backup_views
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
    path("backups/", backup_views.backups, name="backups"),
    path("backups/status.json", backup_views.backup_status, name="backup_status"),
    path("backups/now/", backup_views.backup_now, name="backup_now"),
    path("backups/browse.json", backup_views.browse, name="backup_browse"),
    path("backups/folders/add/", backup_views.folder_add, name="backup_folder_add"),
    path("backups/folders/remove/", backup_views.folder_remove, name="backup_folder_remove"),
    path("backups/folders/encrypt/", backup_views.folder_encrypt, name="backup_folder_encrypt"),
    path("backups/recovery-sheet/", backup_views.recovery_sheet, name="backup_recovery_sheet"),
    path("backups/restore/check/", backup_views.restore_check, name="backup_restore_check"),
    path("backups/restore/confirm/", backup_views.restore_confirm, name="backup_restore_confirm"),
    path("backups/restore/cancel/", backup_views.restore_discard, name="backup_restore_discard"),
    path("barcodes/", include("barcodes.urls")),
    path("", include("inventory.urls")),
    path("", include("sales.urls")),
]
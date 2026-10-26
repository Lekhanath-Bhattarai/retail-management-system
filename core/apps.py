from django.apps import AppConfig
from django.db.models.signals import post_migrate


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "Core (integrity, audit, fiscal years)"

    def ready(self):
        from .roles import sync_roles_after_migrate

        # "core" is listed last in INSTALLED_APPS, so by the time this sender
        # fires, Django has already created the permissions of every app.
        post_migrate.connect(sync_roles_after_migrate, sender=self)

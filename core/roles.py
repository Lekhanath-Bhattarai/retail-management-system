"""
Staff roles. The code is the source of truth: every `migrate` resets the
Cashier and Manager groups to exactly these permissions. The shop owner is a
Django superuser and has every permission.
"""

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme

CASHIER_PERMISSIONS = [
    "sales.add_sale",  # complete a POS checkout
    "sales.view_sale",
    "sales.add_payment",  # receive payment for a credit bill
    "sales.view_customer",
    "inventory.view_product",
    "inventory.view_category",
    "inventory.view_stockmovement",
]

MANAGER_PERMISSIONS = CASHIER_PERMISSIONS + [
    "sales.void_sale",
    "sales.add_salereturn",  # returns and warranty replacements on a bill (D31)
    "sales.view_reports",
    "sales.sell_below_cost",  # a cart price under the cost price (D23)
    "sales.add_customer",
    "sales.change_customer",
    "inventory.add_product",
    "inventory.change_product",
    "inventory.add_category",
    "inventory.change_category",
    "inventory.adjust_stock",
    "core.view_auditlog",
]

ROLES = {
    "Cashier": CASHIER_PERMISSIONS,
    "Manager": MANAGER_PERMISSIONS,
}


def sync_roles():
    from django.contrib.auth.models import Group, Permission

    for group_name, perm_names in ROLES.items():
        group, _ = Group.objects.get_or_create(name=group_name)
        perms = []
        for name in perm_names:
            app_label, codename = name.split(".")
            perms.append(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )
        group.permissions.set(perms)


def sync_roles_after_migrate(sender, using="default", **kwargs):
    from django.db import connections

    sync_roles()
    with connections[using].cursor() as cursor:
        cursor.execute("SELECT to_regprocedure('core_apply_app_privileges(text)') IS NOT NULL")
        if cursor.fetchone()[0]:
            cursor.execute("SELECT core_apply_app_privileges()")


def can_manage_barcodes(user) -> bool:
    """Fill the product form from a photo and print labels (BARCODES["CAN_MANAGE"])."""
    return user.is_active and user.has_perm("inventory.add_product")


def permission_required(perm: str):
    """
    Like Django's permission_required, but sends the user back with a clear
    message instead of a bare 403 page (the screens show every button to
    everyone, so a friendly refusal matters).
    """

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.user.has_perm(perm):
                return view(request, *args, **kwargs)
            messages.error(request, "You do not have permission to do that. Ask a manager.")
            referer = request.META.get("HTTP_REFERER", "")
            if referer and url_has_allowed_host_and_scheme(
                referer, allowed_hosts={request.get_host()}
            ) and referer != request.build_absolute_uri():
                return redirect(referer)
            return redirect("inventory:dashboard")

        return wrapper

    return decorator

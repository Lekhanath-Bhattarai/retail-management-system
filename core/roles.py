"""
Staff roles (D11, D36). The code is the source of truth: every `migrate` resets
the Cashier, Manager and Owner groups to exactly these permissions. Super Admin
is the developer: a Django superuser, so every permission, plus what only a
superuser may do (restore a backup, Maintenance, the admin panel, Super Admin
accounts). A person can also be given single extra permissions on the Users
page (GRANTABLE), on top of their role.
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
    "inventory.print_labels",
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

OWNER_PERMISSIONS = MANAGER_PERMISSIONS + [
    "inventory.delete_category",
    "inventory.delete_product",  # only products never used (D41)
    "core.manage_staff",  # the Users page
    "core.manage_backups",  # Back Up Now, backup folders, recovery sheet; not restore
]

ROLES = {
    "Cashier": CASHIER_PERMISSIONS,
    "Manager": MANAGER_PERMISSIONS,
    "Owner": OWNER_PERMISSIONS,
}
SUPER_ADMIN = "Super Admin"
ROLE_CHOICES = [*ROLES, SUPER_ADMIN]

# Single permissions the Users page can give a person on top of their role.
GRANTABLE = {
    "sales.void_sale": "Void a whole bill",
    "sales.add_salereturn": "Returns and warranty replacements",
    "sales.view_reports": "Reports and profit",
    "sales.sell_below_cost": "Sell below the cost price",
    "sales.add_customer": "Add customers",
    "sales.change_customer": "Edit customers",
    "inventory.add_product": "Add products",
    "inventory.change_product": "Edit products and prices",
    "inventory.delete_product": "Delete products never used",
    "inventory.adjust_stock": "Stock adjustments and purchases",
    "inventory.add_category": "Add categories",
    "inventory.change_category": "Edit categories",
    "core.view_auditlog": "Audit log",
    "core.manage_backups": "Back up now and backup folders",
}


def role_of(user) -> str:
    """The person's role: Super Admin, Owner, Manager, Cashier, or "" (none)."""
    if user.is_superuser:
        return SUPER_ADMIN
    names = {g.name for g in user.groups.all()}
    return next((role for role in ("Owner", "Manager", "Cashier") if role in names), "")


def set_role(user, role: str) -> None:
    """Put the person in exactly one role. The caller saves `user` and checks who may do this."""
    from django.contrib.auth.models import Group

    if role not in ROLE_CHOICES:
        raise ValueError(f"Unknown role {role!r}")
    user.is_superuser = user.is_staff = role == SUPER_ADMIN
    user.save()
    user.groups.remove(*Group.objects.filter(name__in=ROLES))
    if role != SUPER_ADMIN:
        user.groups.add(Group.objects.get(name=role))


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
    """Print labels (BARCODES["CAN_MANAGE"]): cashiers too (D37)."""
    return user.is_active and user.has_perm("inventory.print_labels")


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

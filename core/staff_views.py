"""The Users page (D36): staff accounts, roles and extra permissions."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import staff
from .accounts import FIRST_LOGIN
from .roles import GRANTABLE, ROLES, SUPER_ADMIN, permission_required, role_of

ROLE_HELP = {
    "Cashier": "POS and bills, receives udharo payments, sees stock, prints barcode labels.",
    "Manager": "Also voids, returns, reports and profit, products, prices, categories, stock adjustments, audit log.",
    "Owner": "Everything in the shop, plus this Users page and Back Up Now.",
    SUPER_ADMIN: "The developer: everything, plus restoring backups, Maintenance and the admin panel.",
}


def visible_people(actor):
    """Everyone the actor may know of: only a Super Admin sees that Super Admin accounts exist (D36)."""
    people = get_user_model().objects.all()
    return people if actor.is_superuser else people.filter(is_superuser=False)


def _people(actor):
    people = visible_people(actor).prefetch_related("groups").order_by("-is_active", "username")
    rows = []
    for person in people:
        rows.append({
            "person": person,
            "role": role_of(person) or "No role",
            "extra": [GRANTABLE[p] for p in sorted(staff.extra_permissions(person))],
            "waiting": person.password == FIRST_LOGIN,
            "can_manage": staff.may_manage(actor, person),
        })
    return rows


@login_required
@permission_required("core.manage_staff")
def staff_list(request):
    if request.method == "POST":
        try:
            person = staff.add_person(
                request.user, username=request.POST.get("username", ""), role=request.POST.get("role", ""),
                full_name=request.POST.get("full_name", ""),
            )
        except ValidationError as exc:
            for message in exc.messages:
                messages.error(request, message)
        else:
            messages.success(
                request,
                f"Added {person.username} ({role_of(person)}). On the shop computer they type {person.username}, "
                "leave the password empty and choose their own password.",
            )
            return redirect("staff_detail", pk=person.pk)
    return render(request, "core/staff_list.html", {
        "rows": _people(request.user),
        "roles": staff.roles_for(request.user),
        "role_help": ROLE_HELP,
        "typed": request.POST,
    })


@login_required
@permission_required("core.manage_staff")
def staff_detail(request, pk):
    person = get_object_or_404(visible_people(request.user), pk=pk)
    if request.method == "POST":
        try:
            staff.save_access(
                request.user, person, role=request.POST.get("role", ""),
                extra=request.POST.getlist("extra"), is_active=request.POST.get("is_active") == "on",
            )
        except ValidationError as exc:
            for message in exc.messages:
                messages.error(request, message)
        else:
            messages.success(request, f"Saved: {person.username} is now {role_of(person)}"
                                      f"{'' if person.is_active else ' (turned off)'}.")
        return redirect("staff_detail", pk=person.pk)
    role = role_of(person)
    from_role = set(ROLES.get(role, [])) if role != SUPER_ADMIN else set(GRANTABLE)
    extra = staff.extra_permissions(person)
    return render(request, "core/staff_detail.html", {
        "person": person,
        "role": role,
        "roles": staff.roles_for(request.user),
        "role_help": ROLE_HELP,
        "can_manage": staff.may_manage(request.user, person),
        "waiting": person.password == FIRST_LOGIN,
        "permissions": [
            {"name": name, "label": label, "from_role": name in from_role, "given": name in extra}
            for name, label in GRANTABLE.items()
        ],
    })


@login_required
@require_POST
@permission_required("core.manage_staff")
def staff_reset_password(request, pk):
    person = get_object_or_404(visible_people(request.user), pk=pk)
    try:
        staff.reset_password(request.user, person)
    except ValidationError as exc:
        for message in exc.messages:
            messages.error(request, message)
    else:
        messages.success(
            request,
            f"{person.username}'s password is cleared. On the shop computer they type {person.username}, "
            "leave the password empty and choose a new one.",
        )
    return redirect("staff_detail", pk=person.pk)

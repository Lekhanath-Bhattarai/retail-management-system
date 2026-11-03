"""
Staff accounts and their access (D36): the Users page.

Who may do what:
- The Owner (core.manage_staff) adds Cashiers, Managers and Owners, changes their
  role and extra permissions, turns them off, and makes them choose a new password.
- Super Admin (superuser, the developer) does the same for everyone, Super Admins too.
- Nobody changes their own account here, so nobody locks themselves out, and the
  last active Super Admin is never turned off or made something else.

Every change is written by the core_audit_row() trigger with who made it.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError

from .accounts import FIRST_LOGIN
from .db import ledger_transaction, set_audit_user
from .roles import GRANTABLE, ROLES, SUPER_ADMIN, set_role


def roles_for(actor) -> list[str]:
    """The roles `actor` may give."""
    return [*ROLES, SUPER_ADMIN] if actor.is_superuser else list(ROLES)


def may_manage(actor, person) -> bool:
    if actor.pk == person.pk:
        return False
    return actor.is_superuser or (actor.has_perm("core.manage_staff") and not person.is_superuser)


def _check(actor, person) -> None:
    if actor.pk == person.pk:
        raise ValidationError("You cannot change your own account here. Ask the owner or the Super Admin.")
    if not may_manage(actor, person):
        raise ValidationError("Only the Super Admin can change a Super Admin account.")


def _last_super_admin(person) -> bool:
    others = get_user_model().objects.filter(is_superuser=True, is_active=True).exclude(pk=person.pk)
    return person.is_superuser and person.is_active and not others.exists()


def extra_permissions(person) -> set[str]:
    """The GRANTABLE permissions given to this person on top of their role."""
    return {
        f"{app}.{code}"
        for app, code in person.user_permissions.values_list("content_type__app_label", "codename")
    } & set(GRANTABLE)


def _permission_rows(names):
    rows = []
    for name in names:
        app, code = name.split(".")
        rows.append(Permission.objects.get(content_type__app_label=app, codename=code))
    return rows


def add_person(actor, *, username: str, role: str, full_name: str = ""):
    """A new account; the person chooses the password at the first sign-in on the shop computer (D33)."""
    username = (username or "").strip()
    if not username:
        raise ValidationError("Type a username, e.g. ram or sita.cashier.")
    try:
        UnicodeUsernameValidator()(username)
    except ValidationError:
        raise ValidationError("A username may have letters, digits and . @ + - _ only (no spaces).") from None
    if len(username) > 150:
        raise ValidationError("That username is too long.")
    if role not in roles_for(actor):
        raise ValidationError("Choose a role from the list.")
    User = get_user_model()
    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError(f"There is already an account named {username}.")
    first, _, last = " ".join((full_name or "").split()).partition(" ")
    with ledger_transaction():
        set_audit_user(actor.pk)
        person = User(username=username, first_name=first[:150], last_name=last[:150], is_active=True, password=FIRST_LOGIN)
        set_role(person, role)
    return person


def save_access(actor, person, *, role: str, extra: list[str], is_active: bool) -> None:
    """Role, extra permissions and on/off, all at once."""
    _check(actor, person)
    if role not in roles_for(actor):
        raise ValidationError("Choose a role from the list.")
    unknown = set(extra) - set(GRANTABLE)
    if unknown:
        raise ValidationError("Choose permissions from the list.")
    if _last_super_admin(person) and (role != SUPER_ADMIN or not is_active):
        raise ValidationError(f"{person.username} is the only Super Admin. Make another Super Admin first.")
    with ledger_transaction():
        set_audit_user(actor.pk)
        person.is_active = is_active
        set_role(person, role)
        # Extra permissions only where the role does not already give them.
        extra = [] if role == SUPER_ADMIN else sorted(set(extra) - set(ROLES[role]))
        person.user_permissions.set(_permission_rows(extra))


def reset_password(actor, person) -> None:
    """Forget the password: the person chooses a new one at the next sign-in on the shop computer."""
    _check(actor, person)
    if not person.is_active:
        raise ValidationError(f"{person.username} is turned off. Turn the account on first.")
    with ledger_transaction():
        set_audit_user(actor.pk)
        person.password = FIRST_LOGIN
        person.save(update_fields=["password"])

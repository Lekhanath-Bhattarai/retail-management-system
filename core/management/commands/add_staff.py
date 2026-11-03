from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.accounts import FIRST_LOGIN
from core.roles import ROLE_CHOICES, SUPER_ADMIN, set_role


class Command(BaseCommand):
    help = (
        "Add a staff account whose person chooses the password at the first sign-in "
        "on the shop computer (D33). Nobody else ever knows it."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument(
            "--role", required=True, choices=ROLE_CHOICES,
            help=f"Cashier, Manager, Owner (all shop work and the Users page), or {SUPER_ADMIN!r} "
                 "(the developer: also restore, Maintenance and the admin panel).",
        )
        parser.add_argument(
            "--skip-existing", action="store_true",
            help="An existing account is left as it is (the installer, run again after stopping part-way).",
        )

    def handle(self, *args, username, role, skip_existing=False, **options):
        User = get_user_model()
        if User.objects.filter(username=username).exists():
            if skip_existing:
                self.stdout.write(f"{username} already exists; left as it is.")
                return
            raise CommandError(f"There is already an account named {username}.")
        user = User(username=username, is_active=True)
        user.password = FIRST_LOGIN
        set_role(user, role)
        self.stdout.write(f"Added {username} ({role}). They choose their password at the first sign-in on the shop computer.")

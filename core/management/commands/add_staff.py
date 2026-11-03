from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError

from core.accounts import FIRST_LOGIN
from core.roles import ROLES


class Command(BaseCommand):
    help = (
        "Add a staff account whose person chooses the password at the first sign-in "
        "on the shop computer (D33). Nobody else ever knows it."
    )

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--role", required=True, choices=[*ROLES, "Owner"], help="Owner = full access (superuser).")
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
        if role == "Owner":
            user.is_staff = user.is_superuser = True
        user.password = FIRST_LOGIN
        user.save()
        if role != "Owner":
            user.groups.add(Group.objects.get(name=role))
        self.stdout.write(f"Added {username} ({role}). They choose their password at the first sign-in on the shop computer.")

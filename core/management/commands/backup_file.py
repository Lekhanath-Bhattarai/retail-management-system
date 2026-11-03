import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.backup_crypto import (
    BackupFileError, BackupKeyError, decrypt_file, encrypt_file, parse_recovery_key, read_key_file,
)


class Command(BaseCommand):
    help = (
        "Encrypt a backup for a folder outside the shop, or decrypt one for a restore (D32). "
        "The key is the recovery key file (RMS_BACKUP_KEY_FILE), or RMS_RECOVERY_KEY when the "
        "owner typed it in (a backup from another computer). Never a command-line argument: "
        "those are written to the launcher's log."
    )

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["encrypt", "decrypt"])
        parser.add_argument("source")
        parser.add_argument("target")

    def handle(self, *args, action, source, target, **options):
        try:
            if os.environ.get("RMS_RECOVERY_KEY"):
                key = parse_recovery_key(os.environ["RMS_RECOVERY_KEY"])
            elif settings.BACKUP_KEY_FILE:
                key = read_key_file(Path(settings.BACKUP_KEY_FILE))
            else:
                raise BackupKeyError("No recovery key has been made on this computer yet.")
            # Written under another name first, so a half-written file never looks like a backup.
            target = Path(target)
            partial = target.with_name(target.name + ".partial")
            (encrypt_file if action == "encrypt" else decrypt_file)(Path(source), partial, key)
            partial.replace(target)
        except (BackupKeyError, BackupFileError) as exc:
            Path(target).with_name(Path(target).name + ".partial").unlink(missing_ok=True)
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{action}ed {Path(source).name}")

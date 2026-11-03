"""Backups page (D32): encrypted copies, folders, back up now, restore requests."""

import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from core import backup_crypto, backups
from core.backup_crypto import BackupFileError, BackupKeyError, decrypt_file, encrypt_file, new_recovery_key, parse_recovery_key
from core.testing import make_user


class EncryptionTests(SimpleTestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.key = parse_recovery_key(new_recovery_key())
        self.plain = self.folder / "rms_rms_2026-11-03_140000.dump"
        self.plain.write_bytes(os.urandom(10_000))

    def round_trip(self, key=None) -> bytes:
        encrypt_file(self.plain, self.folder / "x.enc", self.key)
        decrypt_file(self.folder / "x.enc", self.folder / "back.dump", key or self.key)
        return (self.folder / "back.dump").read_bytes()

    @mock.patch.object(backup_crypto, "CHUNK", 4096)
    def test_round_trip_over_several_chunks(self):
        self.assertEqual(self.round_trip(), self.plain.read_bytes())
        self.assertNotIn(self.plain.read_bytes()[:64], (self.folder / "x.enc").read_bytes())

    def test_empty_file(self):
        self.plain.write_bytes(b"")
        self.assertEqual(self.round_trip(), b"")

    def test_wrong_key_is_named_as_such(self):
        with self.assertRaisesRegex(BackupKeyError, "different recovery key"):
            self.round_trip(key=parse_recovery_key(new_recovery_key()))

    @mock.patch.object(backup_crypto, "CHUNK", 4096)
    def test_cut_off_or_changed_file_is_refused(self):
        encrypt_file(self.plain, self.folder / "x.enc", self.key)
        data = (self.folder / "x.enc").read_bytes()
        # Cut mid-chunk, cut exactly before the last chunk, one bit changed, bytes added.
        for broken in (data[:-5000], data[:-(10_000 % 4096 + 16 + 4)], data[:200] + bytes([data[200] ^ 1]) + data[201:], data + b"extra"):
            (self.folder / "bad.enc").write_bytes(broken)
            with self.assertRaises(BackupFileError):
                decrypt_file(self.folder / "bad.enc", self.folder / "out", self.key)

    def test_a_plain_backup_is_not_an_encrypted_one(self):
        with self.assertRaisesRegex(BackupFileError, "not an encrypted backup"):
            decrypt_file(self.plain, self.folder / "out", self.key)

    def test_key_is_read_the_way_people_type_it(self):
        key = new_recovery_key()
        self.assertRegex(key, r"^([A-Z2-7]{4}-){7}[A-Z2-7]{4}$")
        typed = key.lower().replace("-", " ").replace("o", "0").replace("i", "1")
        self.assertEqual(parse_recovery_key(typed), parse_recovery_key(key))
        with self.assertRaises(BackupKeyError):
            parse_recovery_key("ABCD-EFGH")


@override_settings()
class BackupFileCommandTests(SimpleTestCase):
    def test_encrypt_with_the_key_file_decrypt_with_a_typed_key(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        key = new_recovery_key()
        (folder / "key.txt").write_text(key + "\n", encoding="utf-8")
        (folder / "a.dump").write_bytes(b"PGDMP backup")
        with self.settings(BACKUP_KEY_FILE=str(folder / "key.txt")):
            call_command("backup_file", "encrypt", folder / "a.dump", folder / "a.dump.enc", stdout=open(os.devnull, "w"))
        with self.settings(BACKUP_KEY_FILE=""), mock.patch.dict(os.environ, {"RMS_RECOVERY_KEY": key.lower()}):
            call_command("backup_file", "decrypt", folder / "a.dump.enc", folder / "b.dump", stdout=open(os.devnull, "w"))
        self.assertEqual((folder / "b.dump").read_bytes(), b"PGDMP backup")
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a.dump", "a.dump.enc", "b.dump", "key.txt"])  # no .partial left

        with self.settings(BACKUP_KEY_FILE=""), mock.patch.dict(os.environ, {"RMS_RECOVERY_KEY": new_recovery_key()}):
            with self.assertRaisesRegex(CommandError, "different recovery key"):
                call_command("backup_file", "decrypt", folder / "a.dump.enc", folder / "c.dump")
        self.assertFalse((folder / "c.dump.partial").exists())


class BackupsPageTests(TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        (self.folder / "backups").mkdir()
        (self.folder / "usb").mkdir()
        settings = override_settings(
            BACKUP_DIR=str(self.folder / "backups"), BACKUP_CONTROL_DIR=str(self.folder / "run"),
            BACKUP_SETTINGS_FILE=str(self.folder / "backup_settings.json"),
            BACKUP_KEY_FILE=str(self.folder / "secrets" / "backup-recovery-key.txt"),
        )
        settings.enable()
        self.addCleanup(settings.disable)
        no_cloud = mock.patch("core.backups.cloud_folders", return_value=[])
        no_cloud.start()
        self.addCleanup(no_cloud.stop)
        self.owner = make_user(superuser=True)
        self.client.force_login(self.owner)

    def request_sent(self) -> dict:
        return json.loads((self.folder / "run" / "backup_request.json").read_text(encoding="utf-8"))

    def add_backup(self, name="rms_rms_2026-11-01_100000.dump", folder="backups") -> Path:
        path = self.folder / folder / name
        path.write_bytes(b"PGDMP")
        return path

    def test_owner_only_and_link_in_the_menu(self):
        self.assertContains(self.client.get(reverse("inventory:dashboard")), reverse("backups"))
        self.client.force_login(make_user("Manager"))
        self.assertNotContains(self.client.get(reverse("inventory:dashboard")), reverse("backups"))
        self.assertRedirects(self.client.get(reverse("backups")), reverse("inventory:dashboard"), fetch_redirect_response=False)
        self.client.post(reverse("backup_now"))
        self.assertFalse((self.folder / "run" / "backup_request.json").exists())

    def test_without_the_desktop_app_the_page_says_so(self):
        with self.settings(BACKUP_CONTROL_DIR=""):
            self.assertContains(self.client.get(reverse("backups")), "Backups are made by the desktop app")
            self.client.post(reverse("backup_now"))
        self.assertFalse((self.folder / "run").exists())

    def test_back_up_now_asks_the_launcher_once(self):
        self.client.post(reverse("backup_now"))
        self.assertEqual((self.request_sent()["action"], self.request_sent()["by"]), ("backup", self.owner.username))
        page = self.client.get(reverse("backups"))
        self.assertContains(page, "Waiting for the desktop app")
        response = self.client.post(reverse("backup_now"), follow=True)
        self.assertContains(response, "still running")

    def test_overdue_warning_until_a_recent_backup(self):
        self.assertContains(self.client.get(reverse("inventory:dashboard")), "No backup for over a day")
        from datetime import datetime
        self.add_backup(f"rms_rms_{datetime.now():%Y-%m-%d_%H%M%S}.dump")
        self.assertNotContains(self.client.get(reverse("inventory:dashboard")), "No backup for over a day")

    def test_add_encrypted_folder_makes_the_recovery_key_once(self):
        response = self.client.post(reverse("backup_folder_add"), {"path": str(self.folder / "usb"), "encrypt": "on"})
        self.assertRedirects(response, reverse("backup_recovery_sheet"), fetch_redirect_response=False)
        key = backups.recovery_key()
        self.assertContains(self.client.get(reverse("backup_recovery_sheet")), key)
        self.assertEqual(backups.load_settings()["folders"], [{"path": str(self.folder / "usb"), "encrypt": True}])
        self.client.post(reverse("backup_recovery_sheet"))
        self.assertEqual(backups.recovery_key(), key)  # never replaced: old copies need it

        self.client.post(reverse("backup_folder_encrypt"), {"path": str(self.folder / "usb")})
        self.assertFalse(backups.load_settings()["folders"][0]["encrypt"])
        self.client.post(reverse("backup_folder_remove"), {"path": str(self.folder / "usb")})
        self.assertEqual(backups.load_settings()["folders"], [])

    def test_folder_must_be_reachable_and_not_the_main_one(self):
        for path in ("", "relative", str(self.folder / "backups" / "copy"), str(self.folder / "missing" / "deeper")):
            self.client.post(reverse("backup_folder_add"), {"path": path})
        self.assertEqual(backups.load_settings()["folders"], [])

    def test_phone_cannot_pick_folders_see_the_key_or_restore(self):
        phone = {"REMOTE_ADDR": "192.168.1.23"}
        self.client.post(reverse("backup_folder_add"), {"path": str(self.folder / "usb")}, **phone)
        self.assertEqual(backups.load_settings()["folders"], [])
        backups.make_recovery_key()
        self.assertRedirects(self.client.get(reverse("backup_recovery_sheet"), **phone), reverse("backups"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("backup_browse"), **phone).status_code, 403)
        self.client.post(reverse("backup_restore_check"), {"file": str(self.add_backup())}, **phone)
        self.assertFalse((self.folder / "run" / "backup_request.json").exists())

    def test_folder_picker(self):
        roots = self.client.get(reverse("backup_browse")).json()
        self.assertEqual(roots["path"], "")
        inside = self.client.get(reverse("backup_browse"), {"path": str(self.folder)}).json()
        self.assertEqual([f["name"] for f in inside["folders"]], ["backups", "usb"])
        self.assertEqual(self.client.get(reverse("backup_browse"), {"path": "nope"}).status_code, 400)

    def test_restore_checks_a_listed_backup_first(self):
        listed = self.add_backup()
        self.add_backup("rms_rms_2026-10-01_100000.dump.enc", folder="usb")
        backups.save_settings({"folders": [{"path": str(self.folder / "usb"), "encrypt": True}]})
        page = self.client.get(reverse("backups"))
        self.assertContains(page, str(self.folder / "usb"))
        self.assertEqual(len(page.context["backups"]), 2)

        self.client.post(reverse("backup_restore_check"), {"file": "/etc/passwd"})
        self.assertFalse((self.folder / "run" / "backup_request.json").exists())
        self.client.post(reverse("backup_restore_check"), {"file": str(listed), "key": " abcd "})
        self.assertEqual(self.request_sent()["action"], "check")
        self.assertEqual((self.request_sent()["file"], self.request_sent()["key"]), (str(listed), "abcd"))

    def test_uploaded_backup_is_kept_with_a_backup_name(self):
        # The browser only sends the file when the form says so (the test client always does).
        self.assertContains(self.client.get(reverse("backups")), 'enctype="multipart/form-data"')
        self.client.post(reverse("backup_restore_check"), {"upload": SimpleUploadedFile("shop.dump.enc", b"RMS")})
        sent = Path(self.request_sent()["file"])
        self.assertEqual(sent.parent, self.folder / "backups" / "uploaded")
        self.assertRegex(sent.name, backups.BACKUP_NAME)
        self.assertTrue(sent.name.endswith(".dump.enc"))
        (self.folder / "run" / "backup_request.json").unlink()
        self.client.post(reverse("backup_restore_check"), {"upload": SimpleUploadedFile("notes.txt", b"hi")})
        self.assertFalse((self.folder / "run" / "backup_request.json").exists())

    def checked(self):
        backups.write_json(self.folder / "run" / "backup_status.json", {"job": {
            "id": "c1", "action": "check", "state": "done", "file_name": "rms_rms_2026-11-01_100000.dump",
            "summary": {"last_bill": "BILL-2083-84-000412", "bills": 412, "products": 1925, "customers": 37, "returns": 3},
        }})

    def test_restore_needs_the_check_password_and_restore_typed(self):
        self.checked()
        page = self.client.get(reverse("backups"))
        self.assertContains(page, "BILL-2083-84-000412")
        self.assertContains(page, "Restore This Backup")
        attempts = [
            {"check_id": "other", "password": "test-pass-123", "confirm": "RESTORE"},
            {"check_id": "c1", "password": "test-pass-123", "confirm": "restore"},
            {"check_id": "c1", "password": "wrong", "confirm": "RESTORE"},
        ]
        for data in attempts:
            self.client.post(reverse("backup_restore_confirm"), data)
            self.assertFalse((self.folder / "run" / "backup_request.json").exists(), data)
        self.client.post(reverse("backup_restore_confirm"), {"check_id": "c1", "password": "test-pass-123", "confirm": "RESTORE"})
        self.assertEqual((self.request_sent()["action"], self.request_sent()["check_id"]), ("restore", "c1"))

    def test_status_for_the_page_to_follow(self):
        self.assertEqual(self.client.get(reverse("backup_status")).json(), {"busy": False, "job": {}})
        self.client.post(reverse("backup_now"))
        self.assertTrue(self.client.get(reverse("backup_status")).json()["busy"])

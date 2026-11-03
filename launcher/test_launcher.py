"""Run with: .venv\\Scripts\\python.exe -m unittest launcher.test_launcher (Mac: .venv/bin/python)"""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from launcher.rms_launcher import (
    WINDOWS, Config, Launcher, LauncherError, _clip, app_privileges, apply_retention, backup_drive_present, backup_stamp, backups_to_keep,
    command_error, load_config, pick_port, rotate_log,
)

NOW = dt.datetime(2026, 10, 26, 18, 0)


def at(days_ago: float, hour: int = 12) -> dt.datetime:
    return (NOW - dt.timedelta(days=days_ago)).replace(hour=hour, minute=0)


class RetentionTests(unittest.TestCase):
    def keep(self, stamps):
        return backups_to_keep(stamps, NOW, keep_daily_days=30, keep_monthly_days=730)

    def test_everything_from_last_two_days_is_kept(self):
        stamps = [at(0, h) for h in (9, 11, 13, 15)] + [at(1, h) for h in (9, 17)]
        self.assertEqual(self.keep(stamps), set(stamps))

    def test_only_newest_per_day_within_30_days(self):
        first_of_october = at(25, 20)
        morning, evening = at(10, 9), at(10, 20)
        kept = self.keep([first_of_october, morning, evening])
        self.assertIn(evening, kept)
        self.assertNotIn(morning, kept)

    def test_first_of_month_kept_for_two_years_then_first_of_year_forever(self):
        stamps = [dt.datetime(2025, 3, d, 20) for d in (5, 6, 7)] + [dt.datetime(2020, 2, 10, 20), dt.datetime(2020, 6, 1, 20)]
        kept = self.keep(stamps)
        self.assertIn(dt.datetime(2025, 3, 5, 20), kept)  # first of that month
        self.assertNotIn(dt.datetime(2025, 3, 6, 20), kept)
        self.assertIn(dt.datetime(2020, 2, 10, 20), kept)  # first of 2020, kept forever
        self.assertNotIn(dt.datetime(2020, 6, 1, 20), kept)

    def test_newest_backup_is_never_deleted_even_after_a_long_gap(self):
        stamps = [dt.datetime(2019, 1, 1, 10), dt.datetime(2019, 5, 1, 10)]
        self.assertIn(dt.datetime(2019, 5, 1, 10), self.keep(stamps))

    def test_empty_folder(self):
        self.assertEqual(self.keep([]), set())


class MobileAccessTests(unittest.TestCase):
    def config(self, **kwargs):
        return Config(project_dir=Path("."), postgres_bin=Path("."), postgres_data=Path("."), **kwargs)

    def test_off_listens_on_this_pc_only(self):
        self.assertEqual(self.config().listen_host, "127.0.0.1")

    def test_on_listens_on_the_network_but_window_stays_local(self):
        cfg = self.config(mobile_access=True)
        self.assertEqual(cfg.listen_host, "0.0.0.0")
        self.assertEqual(cfg.url, "http://127.0.0.1/")  # port 80: no number
        self.assertEqual(self.config(port=8765).url, "http://127.0.0.1:8765/")


class ServerEnvironmentTests(unittest.TestCase):
    def test_phones_follow_the_settings_file_without_a_limited_db_role(self):
        cfg = Config(project_dir=Path("."), postgres_bin=Path("."), postgres_data=Path("."), mobile_access=True)
        with mock.patch("launcher.rms_launcher.read_dotenv", return_value={"DB_USER": "rms_user", "DB_PASSWORD": "x"}):
            env = Launcher(cfg).django_env(as_app=True)
        self.assertEqual((env["RMS_MOBILE_ACCESS"], env["DB_USER"]), ("1", "rms_user"))


class PortTests(unittest.TestCase):
    def test_port_80_when_free_else_fallback(self):
        with mock.patch("launcher.rms_launcher.port_in_use", return_value=False):
            self.assertEqual(pick_port("127.0.0.1", 80, 8765), 80)
        with mock.patch("launcher.rms_launcher.port_in_use", side_effect=lambda host, port: port == 80):
            self.assertEqual(pick_port("127.0.0.1", 80, 8765), 8765)

    def test_port_the_server_may_not_open_counts_as_taken(self):
        # macOS: a normal user may not listen on port 80 at 127.0.0.1 (phones off).
        with mock.patch("launcher.rms_launcher.port_in_use", return_value=False), \
                mock.patch("launcher.rms_launcher.can_listen", side_effect=lambda host, port: port != 80):
            self.assertEqual(pick_port("127.0.0.1", 80, 8765, listen_host="127.0.0.1"), 8765)

    def test_both_taken_is_a_clear_error(self):
        with mock.patch("launcher.rms_launcher.port_in_use", return_value=True):
            with self.assertRaisesRegex(LauncherError, "Port 80 is used by another program"):
                pick_port("127.0.0.1", 80, 8765)


class ConfigDefaultsTests(unittest.TestCase):
    def test_missing_settings_use_the_production_defaults(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "rms_launcher.json").write_text(
                json.dumps({"postgres_bin": "pgsql/bin", "postgres_data": "pgdata"}), encoding="utf-8"
            )
            with mock.patch("launcher.rms_launcher.exe_dir", return_value=Path(folder)):
                cfg = load_config()
        self.assertEqual((cfg.port, cfg.fallback_port, cfg.mobile_access), (80, 8765, False))
        self.assertEqual(cfg.backup_every_hours, 2.0)
        self.assertEqual(cfg.backup_dir, Path(r"C:\RMS\backups") if WINDOWS else Path.home() / "RMS" / "backups")
        self.assertEqual(cfg.postgres_bin, Path(folder, "pgsql", "bin").resolve())
        self.assertEqual((cfg.https_port, cfg.https_fallback_port), (443, 8443))
        self.assertEqual(cfg.tls_dir, Path(folder, "secrets", "tls").resolve())


class HttpsPortTests(unittest.TestCase):
    """https for phones is optional: a busy port never stops the shop system (D22)."""

    def launcher(self, **kwargs):
        cfg = Config(project_dir=Path("."), postgres_bin=Path("."), postgres_data=Path("."), **kwargs)
        with mock.patch("launcher.rms_launcher.read_dotenv", return_value={}):
            return Launcher(cfg)

    def test_only_with_phones_on(self):
        with mock.patch("launcher.rms_launcher.port_in_use", return_value=False):
            self.assertEqual(self.launcher().pick_https_port(), 0)
            self.assertEqual(self.launcher(mobile_access=True).pick_https_port(), 443)

    def test_busy_ports_mean_no_https_not_an_error(self):
        with mock.patch("launcher.rms_launcher.port_in_use", side_effect=lambda host, port: port == 443):
            self.assertEqual(self.launcher(mobile_access=True).pick_https_port(), 8443)
        with mock.patch("launcher.rms_launcher.port_in_use", return_value=True):
            self.assertEqual(self.launcher(mobile_access=True).pick_https_port(), 0)


class LogTrimTests(unittest.TestCase):
    """Logs never grow forever: past the limit a file starts fresh, 3 old ones are kept."""

    def test_rotates_and_keeps_three(self):
        with tempfile.TemporaryDirectory() as folder:
            log_file = Path(folder, "launcher.log")
            for n in range(5):
                log_file.write_text(f"run {n} " + "x" * 100, encoding="utf-8")
                rotate_log(log_file, max_bytes=50, keep=3)
            names = sorted(p.name for p in Path(folder).iterdir())
            self.assertEqual(names, ["launcher.log.1", "launcher.log.2", "launcher.log.3"])
            self.assertTrue(Path(folder, "launcher.log.1").read_text(encoding="utf-8").startswith("run 4"))
            self.assertTrue(Path(folder, "launcher.log.3").read_text(encoding="utf-8").startswith("run 2"))

    def test_small_or_missing_file_is_left_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            log_file = Path(folder, "server.log")
            rotate_log(log_file, max_bytes=50)
            log_file.write_text("short", encoding="utf-8")
            rotate_log(log_file, max_bytes=50)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["server.log"])

    def test_long_program_output_is_cut(self):
        self.assertEqual(_clip("  ok  "), "ok")
        clipped = _clip("y" * 10000)
        self.assertLess(len(clipped), 4100)
        self.assertTrue(clipped.endswith("(6000 more characters)"))


@unittest.skipIf(WINDOWS, "Mac drive paths")
class ExtraBackupDriveTests(unittest.TestCase):
    def test_unplugged_usb_drive_is_skipped(self):
        self.assertFalse(backup_drive_present(Path("/Volumes/NoSuchDrive-RMS/RMS-backups")))

    def test_plugged_in_drive_and_home_folder_are_used(self):
        with mock.patch("os.path.ismount", return_value=True):
            self.assertTrue(backup_drive_present(Path("/Volumes/RMS-USB/RMS-backups")))
        self.assertTrue(backup_drive_present(Path.home() / "RMS-backups"))


class BackupsPageRequestTests(unittest.TestCase):
    """The Backups page asks, the launcher does the job and answers in backup_status.json (D32)."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        cfg = Config(
            project_dir=self.folder, postgres_bin=self.folder, postgres_data=self.folder,
            backup_dir=self.folder / "backups", backup_settings=self.folder / "backup_settings.json",
            recovery_key_file=self.folder / "secrets" / "backup-recovery-key.txt",
        )
        with mock.patch("launcher.rms_launcher.read_dotenv", return_value={"DB_NAME": "rms", "DB_USER": "rms_owner", "DB_PASSWORD": "x"}):
            self.launcher = Launcher(cfg)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.folder, ignore_errors=True)

    def ask(self, action, **details):
        self.launcher.request_file.parent.mkdir(parents=True, exist_ok=True)
        self.launcher.request_file.write_text(json.dumps({"id": "r1", "action": action, "by": "owner", **details}), encoding="utf-8")
        self.launcher.handle_request()
        return self.launcher.read_status()["job"]

    def test_back_up_now(self):
        made = self.folder / "backups" / "rms_rms_2026-11-03_140000.dump"
        with mock.patch.object(Launcher, "backup", return_value=made) as backup:
            job = self.ask("backup")
        backup.assert_called_once()
        self.assertEqual((job["state"], job["by"]), ("done", "owner"))
        self.assertIn(made.name, job["message"])
        self.assertFalse(self.launcher.request_file.exists())

    def test_a_failure_is_shown_on_the_page_and_the_shop_keeps_running(self):
        with mock.patch.object(Launcher, "backup", side_effect=LauncherError("BACKUP FAILED: pg_dump did not finish.")):
            job = self.ask("backup")
        self.assertEqual((job["state"], job["message"]), ("failed", "BACKUP FAILED: pg_dump did not finish."))

    def test_restore_only_the_backup_that_was_checked(self):
        with mock.patch.object(Launcher, "backup") as backup, mock.patch.object(Launcher, "stop_server") as stop:
            job = self.ask("restore", check_id="r1")
            self.assertEqual((job["state"], job["message"]), ("failed", "Check the backup first, then restore it."))
            self.launcher.checked = {"id": "another", "scratch": "rms_restore_x", "file": "f.dump"}
            self.assertEqual(self.ask("restore", check_id="r1")["state"], "failed")
        backup.assert_not_called()
        stop.assert_not_called()

    def test_restore_swaps_databases_and_keeps_the_old_one(self):
        self.launcher.checked = {"id": "c1", "scratch": "rms_restore_1", "file": "/x/rms_rms_2026-11-01_100000.dump"}
        sql = []
        with mock.patch.object(Launcher, "backup"), mock.patch.object(Launcher, "stop_server"), \
                mock.patch.object(Launcher, "start_server") as start, mock.patch.object(Launcher, "prepare"), \
                mock.patch.object(Launcher, "psql", side_effect=lambda q, db="postgres": sql.append(q)):
            job = self.ask("restore", check_id="c1")
        self.assertEqual(job["state"], "done")
        self.assertRegex(sql[0], r'ALTER DATABASE "rms" RENAME TO "rms_before_restore_\d{8}_\d{6}"')
        self.assertEqual(sql[1], 'ALTER DATABASE "rms_restore_1" RENAME TO "rms"')
        start.assert_called_once()
        self.assertIsNone(self.launcher.checked)

    def test_failed_swap_puts_the_live_database_back_and_restarts(self):
        self.launcher.checked = {"id": "c1", "scratch": "rms_restore_1", "file": "f.dump"}
        sql = []

        def psql(q, db="postgres"):
            sql.append(q)
            if "rms_restore_1" in q:
                raise LauncherError("Database step failed: no such database")

        with mock.patch.object(Launcher, "backup"), mock.patch.object(Launcher, "stop_server"), \
                mock.patch.object(Launcher, "start_server") as start, mock.patch.object(Launcher, "psql", side_effect=psql):
            job = self.ask("restore", check_id="c1")
        self.assertEqual(job["state"], "failed")
        self.assertRegex(sql[-1], r'ALTER DATABASE "rms_before_restore_\d{8}_\d{6}" RENAME TO "rms"')
        start.assert_called_once()

    def test_unfinished_job_from_a_closed_session_is_marked_failed(self):
        self.launcher.write_status(job={"id": "r1", "action": "check", "state": "done", "scratch": "rms_restore_1"})
        with mock.patch.object(Launcher, "psql") as psql:
            self.launcher.clear_stale_requests()
        psql.assert_called_once_with('DROP DATABASE IF EXISTS "rms_restore_1"')
        self.assertEqual(self.launcher.read_status()["job"]["state"], "failed")

    def test_folders_from_the_page_join_the_settings_file_ones(self):
        self.launcher.cfg.extra_backup_dirs = [Path("/Volumes/USB/RMS-backups")]
        self.launcher.cfg.backup_settings.write_text(json.dumps({"folders": [
            {"path": "/Users/me/Library/CloudStorage/OneDrive/RMS-backups", "encrypt": True},
            {"path": "/Volumes/USB/RMS-backups", "encrypt": True},  # already listed: kept plain
            {"path": "relative/folder"},
        ]}), encoding="utf-8")
        self.assertEqual(self.launcher.backup_folders(), [
            (Path("/Volumes/USB/RMS-backups"), False),
            (Path("/Users/me/Library/CloudStorage/OneDrive/RMS-backups"), True),
        ])

    def test_encrypted_copy_needs_the_recovery_key(self):
        with self.assertRaisesRegex(LauncherError, "no recovery key"):
            self.launcher.encrypt_copy(Path("a.dump"), Path("a.dump.enc"))


class EncryptedBackupFileTests(unittest.TestCase):
    def test_encrypted_copies_are_dated_and_trimmed_like_plain_ones(self):
        self.assertEqual(backup_stamp(Path("rms_rms_2026-11-03_140000.dump.enc")), dt.datetime(2026, 11, 3, 14, 0))
        with tempfile.TemporaryDirectory() as folder:
            old = [Path(folder, f"rms_rms_2020-03-{d:02d}_120000.dump.enc") for d in (5, 6, 7)]
            for f in old:
                f.write_text("x")
            apply_retention(Path(folder), 30, 730)
            self.assertEqual([f.exists() for f in old], [True, False, True])  # first of the year, and the newest

    def test_backup_from_another_computer_gets_this_computers_roles(self):
        sql = app_privileges("rms_owner", "rms_app")
        self.assertIn('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "rms_app"', sql)
        self.assertIn('ALTER DEFAULT PRIVILEGES FOR ROLE "rms_owner"', sql)
        self.assertTrue(sql.endswith("SELECT core_apply_app_privileges('rms_app');"))  # then narrowed, as on a fresh install

    def test_error_line_of_a_failed_command(self):
        result = mock.Mock(stderr="Traceback...\nCommandError: This backup was encrypted with a different recovery key.\n")
        self.assertEqual(command_error(result), "This backup was encrypted with a different recovery key.")
        self.assertEqual(command_error(mock.Mock(stderr="")), "")


if __name__ == "__main__":
    unittest.main()

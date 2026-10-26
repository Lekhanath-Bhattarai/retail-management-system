"""Run with: .venv\\Scripts\\python.exe -m unittest launcher.test_launcher"""

import datetime as dt
import unittest

from launcher.rms_launcher import backups_to_keep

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


if __name__ == "__main__":
    unittest.main()

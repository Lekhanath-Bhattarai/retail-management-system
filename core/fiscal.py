"""
Nepal fiscal year helpers.

A fiscal year runs from 1 Shrawan (BS month 4) to the last day of Asar.
The BS calendar data in nepali_datetime covers BS 1975-2100 (about AD 2043).
Fiscal years are stored in the FiscalYear table once computed, so already
issued bills never depend on this library again.
"""

import datetime

import nepali_datetime

SHRAWAN = 4


def fiscal_year_for(day: datetime.date) -> tuple[str, datetime.date, datetime.date]:
    """Return (code, start_date, end_date) in AD for the fiscal year containing `day`."""
    bs = nepali_datetime.date.from_datetime_date(day)
    start_year = bs.year if bs.month >= SHRAWAN else bs.year - 1
    start = nepali_datetime.date(start_year, SHRAWAN, 1).to_datetime_date()
    next_start = nepali_datetime.date(start_year + 1, SHRAWAN, 1).to_datetime_date()
    code = f"{start_year}-{str(start_year + 1)[-2:]}"
    return code, start, next_start - datetime.timedelta(days=1)

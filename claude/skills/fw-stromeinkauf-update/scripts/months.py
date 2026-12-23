from calendar import monthrange
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


def month(value):
    return datetime.strptime(value, "%Y-%m")


def key(value):
    return value.strftime("%Y-%m")


def add_months(value, count):
    index = value.year * 12 + value.month - 1 + count
    return datetime(index // 12, index % 12 + 1, 1)


def month_range(first, last):
    while first <= last:
        yield first
        first = add_months(first, 1)


def base_hours(value):
    start = value.replace(tzinfo=BERLIN).timestamp()
    end = add_months(value, 1).replace(tzinfo=BERLIN).timestamp()
    return round((end - start) / 3600)


def peak_hours(value):
    days = monthrange(value.year, value.month)[1]
    return 12 * sum((value + timedelta(days=d)).weekday() < 5 for d in range(days))

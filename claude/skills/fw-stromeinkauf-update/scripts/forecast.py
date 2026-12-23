import csv
from calendar import monthrange
from collections import defaultdict
from datetime import datetime

import config
from months import add_months, month_range


def estimate_ct_kwh(month, base_eur_mwh):
    peak = base_eur_mwh * config.PEAK_BASE_RATIO[month.month]
    mix = (1 - config.PEAK_SHARE) * base_eur_mwh + config.PEAK_SHARE * peak
    return round((mix + config.FEE_EUR_MWH) / 10, 4)


def is_dynamic(row):
    return "dynamisch" in row["Tarif"].lower()


def monthly_shares(start, end):
    shares = {}
    for month in month_range(start.replace(day=1), end):
        days = monthrange(month.year, month.month)[1]
        last = min(end, month.replace(day=days))
        active = (last - max(start, month)).days + 1
        shares[month] = config.CONSUMPTION_PROFILE[month.month] * active / days
    total = sum(shares.values())
    return {month: share / total for month, share in shares.items()}


def newest_report(folder):
    reports = sorted(folder.glob(config.MARGIN_REPORT_GLOB), key=lambda path: path.stat().st_mtime)
    if not reports:
        raise SystemExit(f"Kein {config.MARGIN_REPORT_GLOB} in {folder}")
    return reports[-1]


def without_repeats(rows):
    return list({(r["MaLo"], r["Von"], r["Bis"], r["Verbrauch"]): r for r in rows}.values())


def fixed_price_rows(path):
    with open(path, encoding="utf-8-sig") as file:
        return [row for row in csv.DictReader(file, delimiter=";") if not is_dynamic(row)]


def repeated_rows(path):
    rows = fixed_price_rows(path)
    return len(rows) - len(without_repeats(rows))


def report_consumption(path):
    parse_date = lambda text: datetime.strptime(text, "%d.%m.%Y")
    result = defaultdict(float)
    for row in without_repeats(fixed_price_rows(path)):
        mwh = float(row["Verbrauch"].replace(".", "").replace(",", ".")) / 1000
        for month, share in monthly_shares(parse_date(row["Von"]), parse_date(row["Bis"])).items():
            result[month] += mwh * share
    if not result:
        raise SystemExit(f"{path.name} enthält keine nicht-dynamischen Kunden")
    return dict(result)


def consumption_for(window, path):
    report = report_consumption(path)
    result, reused = {}, []
    for month in window:
        source = month
        while source not in report and source > min(report):
            source = add_months(source, -12)
        if source not in report:
            raise SystemExit(f"{path.name} deckt {month:%m/%Y} nicht ab, bitte neu exportieren")
        if source != month:
            reused.append(month)
        result[month] = round(report[source], 3)
    return result, reused

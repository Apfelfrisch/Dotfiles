import csv
from calendar import monthrange
from collections import defaultdict
from datetime import datetime

import config
from months import month_range

REVENUE = ["Lief. Arbeitspreis", "Lief Grundpreis"]
GRID_AND_LEVIES = [
    "Netz Arbeitspreis", "Netz Grundpreis", "Abrechungpreis", "Messpreis", "Konzession", "Eeg", "Kwk",
    "Offshore", "Abschaltbare Lasten", "StromNEV", "Bilanzierungsumlage", "Sonstige",
]


def number(text):
    return float(text.replace(".", "").replace(",", ".")) if text else 0


def day(text):
    return datetime.strptime(text, "%d.%m.%Y")


def newest_report(folder):
    reports = sorted(folder.glob(config.MARGIN_REPORT_GLOB), key=lambda path: path.stat().st_mtime)
    if not reports:
        raise SystemExit(f"Kein {config.MARGIN_REPORT_GLOB} in {folder}")
    return reports[-1]


def is_dynamic(row):
    return "dynamisch" in row["Tarif"].lower()


def pays_grid_separately(row):
    return row["Tarif Typ"] == "flex"


def without_repeats(rows):
    unique = {}
    for row in sorted(rows, key=lambda r: number(r["Lief Grundpreis"])):
        unique[(row["MaLo"], row.get("Zählwerk"), row["Von"], row["Bis"], row["Verbrauch"])] = row
    return list(unique.values())


def monthly_shares(start, end):
    shares = {}
    for month in month_range(start.replace(day=1), end):
        days = monthrange(month.year, month.month)[1]
        last = min(end, month.replace(day=days))
        active = (last - max(start, month)).days + 1
        shares[month] = config.CONSUMPTION_PROFILE[month.month] * active / days
    total = sum(shares.values())
    return {month: share / total for month, share in shares.items()}


def active_customers(rows, month):
    middle = month.replace(day=15)
    return len({row["MaLo"] for row in rows if day(row["Von"]) <= middle <= day(row["Bis"])})


class MarginReport:
    def __init__(self, path):
        self.path = path
        with open(path, encoding="utf-8-sig") as file:
            everyone = list(csv.DictReader(file, delimiter=";"))
        rows = [row for row in everyone if not is_dynamic(row)]
        if not rows:
            raise SystemExit(f"{path.name} enthält keine nicht-dynamischen Kunden")
        self.rows = without_repeats(rows)
        self.repeated = len(rows) - len(self.rows)
        self.dynamic_rows = without_repeats([row for row in everyone if is_dynamic(row)])

    def total(self, *columns):
        return sum(number(row[column]) for row in self.rows for column in columns)

    def consumption(self):
        result = defaultdict(float)
        for row in self.rows:
            for month, share in monthly_shares(day(row["Von"]), day(row["Bis"])).items():
                result[month] += number(row["Verbrauch"]) / 1000 * share
        return dict(result)

    def revenue(self):
        return self.total(*REVENUE)

    def grid_costs(self):
        return sum(
            number(row[column]) for row in self.rows if not pays_grid_separately(row) for column in GRID_AND_LEVIES
        )

    def electricity_tax_rate(self):
        return self.total("Stromsteuer") / self.total("Verbrauch") * 100

    def purchase_price(self):
        return self.total("Beschaffungspreis") / self.total("Verbrauch") * 100

    def customers(self, month):
        return active_customers(self.rows, month)

    def dynamic_customers(self, months):
        return round(sum(active_customers(self.dynamic_rows, month) for month in months) / len(months))

    def dynamic_margin(self):
        return sum(number(row[column]) for row in self.dynamic_rows for column in REVENUE)

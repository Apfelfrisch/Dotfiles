import re
from copy import copy

from openpyxl import load_workbook

from months import add_months

FIRST_PURCHASE, LAST_PURCHASE = 5, 500
FIRST_YEAR, FIRST_MONTH, LAST_MONTH = 5, 9, 60


def amount(value):
    formula = re.fullmatch(r"=ROUND\(([\d.]+)\*\(([\d.]+)\+([\d.]+)\),2\)", str(value))
    if formula:
        mwh, price, fee = map(float, formula.groups())
        return round(mwh * (price + fee), 2)
    return float(value)


class Stromeinkauf:
    def __init__(self, path):
        self.book = load_workbook(path)
        self.overview = self.book["Übersicht"]
        self.purchases = self.book["Einkäufe"]

    def save(self, path):
        self.book.save(path)

    def purchase_rows(self):
        for row in range(FIRST_PURCHASE, LAST_PURCHASE + 1):
            values = [self.purchases.cell(row, column).value for column in range(1, 5)]
            if values[0]:
                yield (*values[:3], amount(values[3]))

    def add_purchases(self, rows, allow_duplicates=False):
        existing = list(self.purchase_rows())
        added = []
        for month, supplier, mwh, eur in rows:
            same_month = [r for r in existing if r[:2] == (month, supplier)]
            identical = any(abs(r[2] - mwh) < 0.001 and abs(r[3] - amount(eur)) < 0.01 for r in same_month)
            if supplier == "ESFORIN" and same_month:
                if not identical:
                    raise SystemExit(f"ESFORIN {month:%m/%Y}: Beleg {mwh} MWh / {eur} € weicht vom Eintrag {same_month} ab")
                continue
            if identical and not allow_duplicates:
                raise SystemExit(f"VERBUND {month:%m/%Y} {mwh} MWh / {amount(eur)} € ist schon eingetragen")
            added.append((month, supplier, mwh, eur))
        used = [r for r in range(FIRST_PURCHASE, LAST_PURCHASE + 1) if self.purchases.cell(r, 1).value]
        target = max(used, default=FIRST_PURCHASE - 1) + 1
        if target + len(added) - 1 > LAST_PURCHASE:
            raise SystemExit("Einkäufe: Zeile 500 erreicht, Bereich in den Formeln erweitern")
        for offset, values in enumerate(added):
            for column, value in enumerate(values, 1):
                self.purchases.cell(target + offset, column).value = value
            for column in range(1, 6):
                self.purchases.cell(target + offset, column).border = copy(self.purchases.cell(FIRST_PURCHASE, column).border)
        return added

    def month_rows(self):
        return {
            self.overview.cell(row, 1).value: row
            for row in range(FIRST_MONTH, LAST_MONTH + 1)
            if self.overview.cell(row, 1).value
        }

    def ensure_months(self, last):
        rows = self.month_rows()
        month = max(rows)
        while month < last:
            source, target, month = rows[month], rows[month] + 1, add_months(month, 1)
            if target > LAST_MONTH:
                raise SystemExit("Übersicht: Zeile 60 erreicht, alte Monate archivieren")
            for column in range(1, 9):
                old, new = self.overview.cell(source, column), self.overview.cell(target, column)
                new._style = copy(old._style)
                if isinstance(old.value, str) and old.value.startswith("="):
                    new.value = re.sub(rf"(?<![\d$])(\$?[A-H]){source}(?!\d)", rf"\g<1>{target}", old.value)
            self.overview.cell(target, 1).value = month
            rows[month] = target
        self._write_years(rows)

    def _write_years(self, rows):
        years = sorted({m.year for m in rows})
        if FIRST_YEAR + len(years) >= FIRST_MONTH:
            raise SystemExit("Übersicht: kein Platz für weitere Jahre, alte Monate archivieren")
        for q, year in enumerate(years, FIRST_YEAR):
            own = [row for month, row in rows.items() if month.year == year]
            r = lambda column: f"{column}{min(own)}:{column}{max(own)}"
            first = min(m for m in rows if m.year == year)
            label = str(year) if first.month == 1 else self.overview.cell(q, 1).value
            formulas = [
                label, f"=SUM({r('B')})", f"=SUM({r('C')})",
                f"=IF(B{q}+C{q}=0,0,SUMPRODUCT({r('D')},{r('B')}+{r('C')})/(B{q}+C{q}))",
                f"=B{q}+C{q}+F{q}", f"=SUM({r('F')})",
                f"=IF(F{q}=0,0,SUMPRODUCT({r('F')},{r('G')})/F{q})",
                f"=IF(E{q}=0,0,(D{q}*(B{q}+C{q})+G{q}*F{q})/E{q})",
            ]
            for column, value in enumerate(formulas, 1):
                cell = self.overview.cell(q, column)
                cell.value = value
                cell._style = copy(self.overview.cell(FIRST_YEAR, column)._style)

    def set_forecast(self, consumption, estimates):
        rows, changes = self.month_rows(), []
        for month in estimates:
            row = rows[month]
            old = (self.overview.cell(row, 5).value, self.overview.cell(row, 7).value)
            new = (consumption[month], estimates[month])
            self.overview.cell(row, 5).value, self.overview.cell(row, 7).value = new
            changes.append((month, old, new))
        return changes

    def set_sources(self, price_source, consumption_source):
        self.overview["A2"].value = price_source
        self.overview["A3"].value = consumption_source

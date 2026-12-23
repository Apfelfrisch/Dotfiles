import argparse
import tempfile
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

import budgets
import config
from files import recalculate, save_all
from margin_report import MarginReport, newest_report


def year_average(stromeinkauf_path, year):
    sheet = load_workbook(stromeinkauf_path, data_only=True)["Übersicht"]
    return next(sheet.cell(row, 8).value for row in range(5, 9) if str(sheet.cell(row, 1).value).startswith(str(year)))


def check(report, price, consumption):
    if abs(report.purchase_price() - price) > 0.01:
        raise SystemExit(
            f"{report.path.name} rechnet mit {report.purchase_price():.2f} ct/kWh, Stromeinkauf mit {price:.2f}. "
            "Preis im Margin-Report anpassen und neu exportieren"
        )
    if abs(report.total("Verbrauch") / 1000 - consumption) > 0.005 * consumption:
        raise SystemExit("Verbrauch im neuen Export weicht ab, zuerst update.py ausführen")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("year", type=int)
    parser.add_argument("--folder", type=Path, default=config.BUDGET_DIR)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    source = args.folder / config.WORKBOOK
    path = args.folder / f"Budget {args.year}.xlsx"
    original = path.read_bytes()
    months = [datetime(args.year, m, 1) for m in range(1, 13)]
    expected = budgets.expected_consumption(source)
    report = MarginReport(newest_report(args.folder))
    check(report, year_average(source, args.year), sum(expected[m] for m in months))

    customers = {m: report.customers(m) for m in months}
    customer_months = sum(customers.values())
    values = {
        "customers": customers,
        "revenue": report.revenue() / customer_months,
        "grid": report.grid_costs() / customer_months,
        "dynamic_customers": report.dynamic_customers(months),
        "dynamic_margin": report.dynamic_margin(),
    }
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / path.name
        budgets.copy_customer_values(path, target, values)
        recalculate(target)
        old, new = budgets.totals(path), budgets.totals(target)
        print(f"{report.path.name}: {report.repeated} doppelte Zeilen nur einmal gezählt")
        print(f"Kunden {customers[months[0]]} -> {customers[months[-1]]}, je Kunde/Monat: Erlös {values['revenue']:.2f} €, Netz {values['grid']:.2f} €")
        print(f"Dynamisch: Ø {values['dynamic_customers']} Kunden, Marge {values['dynamic_margin']:.0f} €")
        for label in ("Erlöse Strom", "Einkauf Strom", "NN Strom", "Stromsteuer", budgets.DYNAMIC_AND_NEW, "ESFORIN", "Betriebsergebnis"):
            print(f"  {label}: {old.get(label, old.get("Deckungsbeitrag Neukunden", 0)):.0f} -> {new[label]:.0f} €")
        budget_tax = -new["Stromsteuer"] / new["Stromabsatz kWh"] * 100
        if abs(budget_tax - report.electricity_tax_rate()) > 0.02:
            print(f"ACHTUNG Stromsteuer: Budget {budget_tax:.2f} ct/kWh, Margin-Report {report.electricity_tax_rate():.2f} ct/kWh")
        if args.write:
            save_all([(path, target)], {path: original})
        else:
            print("Probelauf, nichts gespeichert")


if __name__ == "__main__":
    main()

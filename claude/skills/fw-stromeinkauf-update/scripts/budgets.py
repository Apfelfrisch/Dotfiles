import re
from datetime import datetime

from openpyxl import load_workbook

FIRST_PRICE_ROW = 2


def average_prices(stromeinkauf_path):
    sheet = load_workbook(stromeinkauf_path, data_only=True)["Übersicht"]
    return {
        row[0].value: row[7].value
        for row in sheet.iter_rows(min_row=9, max_row=60)
        if isinstance(row[0].value, datetime) and row[7].value
    }


def related_budgets(folder, prices):
    years = {month.year for month in prices}
    for path in sorted(folder.glob("Budget *.xlsx")):
        year = re.fullmatch(r"Budget (\d{4})", path.stem)
        if year and int(year[1]) in years:
            yield path, int(year[1])


def copy_prices(source, target, year, prices, as_of):
    book = load_workbook(source)
    sheet, calculation = book["Beschaffung"], book["Kalkulation"]
    months = [calculation.cell(2, column).value for column in range(2, 14)]
    if months != [datetime(year, m, 1) for m in range(1, 13)]:
        raise SystemExit(f"{source.name}: Monate in Kalkulation Zeile 2 passen nicht zu {year}")
    covered = [m for m in months if m in prices]
    for month in covered:
        sheet.cell(FIRST_PRICE_ROW + month.month - 1, 4).value = round(prices[month] / 100, 6)
    sheet["D1"].value = "Einkaufspreis"
    sheet["F1"].value = (
        f"Einkaufspreis {covered[0]:%m/%Y}–{covered[-1]:%m/%Y}: Stand {as_of}; übrige Monate und Base/Peak: älterer Stand"
    )
    book.save(target)
    return covered


def result(path):
    sheet = load_workbook(path, data_only=True)["Kalkulation"]
    totals = {row[0].value: row[13].value for row in sheet.iter_rows(min_row=3, max_row=40)}
    return totals["Einkauf Strom"], totals["Betriebsergebnis"]

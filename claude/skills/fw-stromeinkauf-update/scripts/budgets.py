import re
from copy import copy
from datetime import datetime

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

FIRST_PRICE_ROW = 2
EXISTING_CUSTOMERS = "Stromkunden Bestand"
DYNAMIC_AND_NEW = "Deckungsbeitrag Dynamisch + Neukunden"
MIN_WIDTHS = {"A": 38, "N": 16, "Q": 30}


def average_prices(stromeinkauf_path):
    sheet = load_workbook(stromeinkauf_path, data_only=True)["Übersicht"]
    return {
        row[0].value: row[7].value
        for row in sheet.iter_rows(min_row=9, max_row=60)
        if isinstance(row[0].value, datetime) and row[7].value
    }


def expected_consumption(stromeinkauf_path):
    sheet = load_workbook(stromeinkauf_path, data_only=True)["Übersicht"]
    return {
        row[0].value: row[4].value
        for row in sheet.iter_rows(min_row=9, max_row=60)
        if isinstance(row[0].value, datetime) and row[4].value
    }


def related_budgets(folder, prices):
    years = {month.year for month in prices}
    for path in sorted(folder.glob("Budget *.xlsx")):
        year = re.fullmatch(r"Budget (\d{4})", path.stem)
        if year and int(year[1]) in years:
            yield path, int(year[1])


def copy_consumption(calculation, months, consumption):
    labels = {calculation.cell(row, 1).value: row for row in range(3, 41)}
    if EXISTING_CUSTOMERS not in labels:
        return
    for column, month in enumerate(months, 2):
        if month in consumption:
            calculation.cell(labels["Stromabsatz kWh"], column).value = round(consumption[month] * 1000)


def copy_values(source, target, year, prices, consumption, as_of):
    book = load_workbook(source)
    sheet, calculation = book["Beschaffung"], book["Kalkulation"]
    months = [calculation.cell(2, column).value for column in range(2, 14)]
    if months != [datetime(year, m, 1) for m in range(1, 13)]:
        raise SystemExit(f"{source.name}: Monate in Kalkulation Zeile 2 passen nicht zu {year}")
    covered = [m for m in months if m in prices]
    for month in covered:
        sheet.cell(FIRST_PRICE_ROW + month.month - 1, 4).value = round(prices[month] / 100, 6)
    copy_consumption(calculation, months, consumption)
    sheet["D1"].value = "Einkaufspreis"
    sheet["F1"].value = (
        f"Einkaufspreis {covered[0]:%m/%Y}–{covered[-1]:%m/%Y}: Stand {as_of}; übrige Monate und Base/Peak: älterer Stand"
    )
    book.save(target)
    return covered


def add_parameter(sheet, row, label, value):
    if sheet.cell(row, 17).value not in (None, label):
        raise SystemExit(f"Kalkulation Q{row} ist schon belegt: {sheet.cell(row, 17).value}")
    for column, content in ((17, label), (18, value)):
        cell = sheet.cell(row, column)
        cell.value = content
        cell._style = copy(sheet.cell(row - 1, column)._style)


def copy_customer_values(source, target, values):
    book = load_workbook(source)
    sheet = book["Kalkulation"]
    labels = {sheet.cell(row, 1).value: row for row in range(3, 41)}
    parameters = {sheet.cell(row, 17).value: row for row in range(1, 21)}
    if EXISTING_CUSTOMERS not in labels:
        raise SystemExit(f"{source.name} hat keine Zeile '{EXISTING_CUSTOMERS}'")
    for month, count in values["customers"].items():
        sheet.cell(labels[EXISTING_CUSTOMERS], month.month + 1).value = count
    sheet.cell(parameters["Kuendigungen"], 18).value = 0
    sheet.cell(parameters["Einnahmen / Kunde"], 18).value = round(values["revenue"], 4)
    sheet.cell(parameters["Netzkosten / Kunde"], 18).value = round(values["grid"], 4)

    new_margin = parameters["Marge Neukunde / Jahr"]
    count_row, margin_row = new_margin + 1, new_margin + 2
    add_parameter(sheet, count_row, "Kunden Dynamisch (Ø)", values["dynamic_customers"])
    add_parameter(sheet, margin_row, "Marge Dynamisch / Jahr", round(values["dynamic_margin"] / values["dynamic_customers"], 4))
    sheet.cell(count_row, 18).number_format = "0"
    for column, width in MIN_WIDTHS.items():
        dimension = sheet.column_dimensions[column]
        dimension.width = max(dimension.width or 0, width)
    margin = labels.get("Deckungsbeitrag Neukunden") or labels[DYNAMIC_AND_NEW]
    sheet.cell(margin, 1).value = DYNAMIC_AND_NEW
    existing, new = labels[EXISTING_CUSTOMERS], labels["Neukunden kumuliert"]
    for column in range(2, 14):
        c = get_column_letter(column)
        sheet[f"{c}{margin}"].value = f"={c}{new}*$R${new_margin}/12+$R${count_row}*$R${margin_row}/12"
        sheet[f"{c}{labels['ESFORIN']}"].value = (
            f"=-(VLOOKUP({c}{existing}+{c}{new}+$R${count_row},ESFORIN!$A$2:$C$11,3,TRUE)+ESFORIN!$C$13)"
        )
    book.save(target)


def totals(path):
    sheet = load_workbook(path, data_only=True)["Kalkulation"]
    return {row[0].value: row[13].value for row in sheet.iter_rows(min_row=3, max_row=40)}


def result(path):
    values = totals(path)
    return values["Einkauf Strom"], values["Betriebsergebnis"]

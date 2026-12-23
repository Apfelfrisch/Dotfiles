import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import budgets
import config
import forecast
from months import add_months, key, month
from purchases import esforin_rows, verbund_rows
from stromeinkauf import Stromeinkauf


def recalculate(path):
    scripts = sorted(Path.home().glob(config.RECALC_GLOB))
    if not scripts:
        raise SystemExit("recalc.py des xlsx-Skills nicht gefunden")
    run = subprocess.run([sys.executable, scripts[-1], path, "90"], capture_output=True, text=True)
    report = json.loads(run.stdout)
    if report.get("status") != "success":
        raise SystemExit(f"{path.name}: Neuberechnung fehlgeschlagen: {report}")


def is_open(path):
    return (path.parent / f".~lock.{path.name}#").exists()


def forecast_window(today):
    first = add_months(today.replace(day=1, hour=0, minute=0, second=0, microsecond=0), 1)
    return [add_months(first, i) for i in range(config.FORECAST_MONTHS)]


def update_workbook(folder, work, data, today, allow_duplicates):
    window = forecast_window(today)
    prices = {month(k): v for k, v in data["base_prices"].items()}
    missing = [key(m) for m in window if m not in prices]
    if missing:
        raise SystemExit(f"Base-Preise fehlen: {', '.join(missing)}")
    book = Stromeinkauf(folder / config.WORKBOOK)
    new_rows = esforin_rows(data.get("esforin", {})) + verbund_rows(data.get("verbund", []))
    added = book.add_purchases(new_rows, allow_duplicates)
    earlier = sorted({key(row[0]) for row in added if row[0] < min(book.month_rows())})
    if earlier:
        raise SystemExit(f"Übersicht beginnt später als diese Käufe: {', '.join(earlier)}")
    last = max([window[-1]] + [row[0] for row in added])
    book.ensure_months(last)
    report = forecast.newest_report(folder)
    consumption, reused = forecast.consumption_for(window, report)
    print(f"{report.name}: {forecast.repeated_rows(report)} doppelte Zeilen nur einmal gezählt")
    changes = book.set_forecast(consumption, {m: forecast.estimate_ct_kwh(m, prices[m]) for m in window})
    report_date = datetime.fromtimestamp(report.stat().st_mtime)
    book.set_sources(
        f"Quelle Schätzung: {data['price_source']} (abgerufen {data['price_date']}); "
        f"Peak-Verhältnis: {config.PEAK_BASE_RATIO_SOURCE}",
        f"Quelle Verbrauch: {report.name} ({report_date:%d.%m.%Y}), ohne dynamische Tarife",
    )
    target = work / config.WORKBOOK
    book.save(target)
    recalculate(target)
    return target, added, changes, reused


def update_budgets(folder, work, prices, as_of):
    for path, year in budgets.related_budgets(folder, prices):
        target = work / path.name
        covered = budgets.copy_prices(path, target, year, prices, as_of)
        recalculate(target)
        yield path, target, covered


def print_report(added, changes, reused, before, after):
    print(f"Neue Käufe: {len(added)}")
    for m, supplier, mwh, eur in added:
        print(f"  {m:%m/%Y} {supplier} {mwh} MWh {eur}")
    print("Monat    Verbrauch MWh          Schätzung ct/kWh     Ø ct/kWh")
    for m, old, new in changes:
        jump = " <- Sprung > 25 %" if old[1] and abs(new[1] / old[1] - 1) > 0.25 else ""
        mark = " (Verbrauch aus Vorjahresmonat)" if m in reused else ""
        print(f"{m:%m/%Y}  {old[0]} -> {new[0]}   {old[1]} -> {new[1]}   {before.get(m, 0):.2f} -> {after[m]:.2f}{jump}{mark}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--folder", type=Path, default=config.BUDGET_DIR)
    parser.add_argument("--today", type=lambda t: datetime.strptime(t, "%Y-%m-%d"), default=datetime.now())
    parser.add_argument("--allow-duplicates", action="store_true")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.input.read_text())

    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        source = args.folder / config.WORKBOOK
        before = budgets.average_prices(source)
        originals = {source: source.read_bytes()}
        target, added, changes, reused = update_workbook(args.folder, work, data, args.today, args.allow_duplicates)
        after = budgets.average_prices(target)
        print_report(added, changes, reused, before, after)
        files = [(source, target)]
        for path, new, covered in update_budgets(args.folder, work, after, f"{args.today:%d.%m.%Y}"):
            originals[path] = path.read_bytes()
            old_cost, old_result = budgets.result(path)
            new_cost, new_result = budgets.result(new)
            print(f"{path.name} ({covered[0]:%m}–{covered[-1]:%m}): Einkauf {old_cost:.0f} -> {new_cost:.0f} €, Ergebnis {old_result:.0f} -> {new_result:.0f} €")
            files.append((path, new))
        if not args.write:
            print("Probelauf, nichts gespeichert")
            return
        blocked = [path.name for path, _ in files if is_open(path)]
        if blocked:
            raise SystemExit(f"Nichts gespeichert, noch geöffnet: {', '.join(blocked)}")
        changed = [path.name for path, content in originals.items() if path.read_bytes() != content]
        if changed:
            raise SystemExit(f"Nichts gespeichert, währenddessen geändert: {', '.join(changed)}")
        backup = config.BACKUP_DIR / f"{datetime.now():%Y%m%d-%H%M%S}"
        backup.mkdir(parents=True)
        for path, new in files:
            shutil.copy2(path, backup / path.name)
        for path, new in files:
            shutil.copyfile(new, path)
        print(f"Gespeichert: {', '.join(path.name for path, _ in files)}\nSicherung: {backup}")


if __name__ == "__main__":
    main()

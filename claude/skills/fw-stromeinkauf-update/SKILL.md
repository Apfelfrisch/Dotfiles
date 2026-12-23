---
name: fw-stromeinkauf-update
description: Update ~/Desktop/budget/Stromeinkauf.xlsx with the latest electricity purchases (ESFORIN invoices from Thunderbird, executed VERBUND orders from the user) and the price forecast for the next 12 months, then copy the monthly purchase prices into the related Budget <year>.xlsx files. Use when asked to update the Stromeinkauf, the purchase prices or the price forecast, or invokes /fw-stromeinkauf-update.
disable-model-invocation: true
---

# Stromeinkauf and budget update

`Stromeinkauf.xlsx` is the source. The budgets receive plain values from it, never links, and nothing flows back from a budget.

**Never open VERBUND VISION**, not even to read. It has live BUY/SELL buttons. Order details come from the user.

## 1. Collect

Run these together:

1. **Mailbox**: `python3 scripts/mailbox_scan.py --since <date>`, with the date from `Übersicht!A2` ("abgerufen …"). It reads the local Thunderbird files only and returns
   - `esforin`: MWh and € per invoiced month, without Grundpreis and REMIT (those are Dienstleistungen, not purchase cost). Copy it into the input unchanged.
   - `verbund_orders_moved`: orders that were placed, changed or cancelled since then. The mails never say that an order was executed.
2. **Prices**: with the `web-fetch` agent, read https://www.tradingview.com/symbols/NYMEX-DEB1!/contracts/ and take the Price of every month in the next 12 months (starting next month). The page shows no quote date. If a month is missing, stop and tell the user; don't fill gaps.
3. **Consumption**: the newest `margin-report*.csv` in the budget folder is used. Tell the user its name and file date and ask for a new export if it is older than about a month.

## 2. Ask for VERBUND orders

Name the order IDs from the scan that aren't cancelled or expired and ask which were executed. For each one the user needs to give: Base or Peak, delivery period, MW, price in €/MWh and, as a check, MWh. Orders that are still open are not purchases. Skip the question if the user already gave the data or nothing moved.

## 3. Dry run

Write the input to the scratchpad:

```json
{
  "price_source": "TradingView, German Power Baseload Month Futures",
  "price_date": "23.12.2026",
  "base_prices": {"2027-01": 186.09},
  "esforin": {},
  "verbund": [{"id": "293917", "product": "Base", "from": "2027-10", "to": "2027-12", "mw": 0.3, "price": 125.4, "mwh": 662.7}]
}
```

`python3 scripts/update.py input.json` works on temporary copies and prints new purchases, old → new values per month and the effect on each budget. Check:

- the new purchases are exactly the ones expected,
- months marked `Sprung > 25 %`: re-read the price before going on,
- months marked `Verbrauch aus Vorjahresmonat`: the margin report doesn't cover them yet, so the same month of the previous year is used. Mention it.

## 4. Write

`python3 scripts/update.py input.json --write` saves everything or nothing. It refuses while a file is open in LibreOffice: ask the user to close it, don't work around it. Backups go to `~/.local/state/fw-stromeinkauf-update/<timestamp>/`.

## 5. Report

In plain words: what was bought since last time, the average price per year before and after, the months with too much or too little bought, and the new result of each changed budget. Link the TradingView page.

## Rules built into the scripts

- Estimate = 70 % Base + 30 % Peak + fee. Peak = Base × ratio per calendar month (`PEAK_BASE_RATIO` in `scripts/config.py`; update it together with its source text when newer Peak prices are available).
- Only non-dynamic customers count (no "Dynamisch" in the tariff name). The export lists "Wärme" customers twice (same metering point, period and consumption); only one row counts. The dry run prints how many rows were skipped. Once the export is fixed this should be 0; if a fixed export has real day/night rows with equal halves, remove `without_repeats` from `scripts/forecast.py`.
- Once a month has an ESFORIN invoice it is final and its estimate is ignored. The running month keeps its last estimate.
- The same VERBUND purchase twice is refused. If the user confirms it is a second, identical order, use `--allow-duplicates`.
- A budget is related when its year has months in `Übersicht`. Only `Beschaffung` column D of those months (and the D1/F1 labels) changes; customers, revenue and grid costs stay untouched.

After changing a script, run `python3 -m unittest discover -s tests`.

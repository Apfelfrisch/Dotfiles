---
name: fw-stromeinkauf-update
description: Update ~/Desktop/budget/Stromeinkauf.xlsx with the latest electricity purchases (ESFORIN invoices from Thunderbird, executed VERBUND orders from the user) and the price forecast for the next 12 months, then copy the monthly purchase prices and expected consumption into the related Budget <year>.xlsx files. Use when asked to update the Stromeinkauf, the purchase prices or the price forecast, or invokes /fw-stromeinkauf-update.
disable-model-invocation: true
---

# Stromeinkauf and budget update

`Stromeinkauf.xlsx` is the source. The budgets receive plain values from it, never links, and nothing flows back from a budget.

**Never open VERBUND VISION**, not even to read. It has live BUY/SELL buttons. Order details come from the user.

## Order

The purchase price needs the consumption, and the revenue in the margin report needs the purchase price, so the order is fixed:

1. The user exports the margin report.
2. `update.py` takes over the consumption, updates `Stromeinkauf.xlsx` and copies consumption and prices into the budgets (sections 1–5).
3. The user enters the new average ct/kWh in the margin report and exports it again.
4. `takeover.py` takes over customers, revenue, grid costs and the margin of the dynamic customers (section 6).

Never take revenue, customers or grid costs from the export of step 1. Its purchase price is outdated.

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

End with the average ct/kWh of the budget year (`Übersicht`, year row, column H), and ask the user to enter it in the margin report and export it again. Say that the budget result is provisional until then.

## 6. After the second export

`python3 scripts/takeover.py <year>` is a dry run, `--write` saves. It stops when the export's purchase price differs from `Stromeinkauf.xlsx` by more than 0.01 ct/kWh or its consumption by more than 0.5 %. It writes the active customers per month, and revenue and grid costs (including levies) per customer and month, so that the yearly totals equal the export. Electricity tax stays with the budget's own rate. If the script warns that it differs from the export, look up the legal rate for that year before calling either one wrong (2027: 0.1 ct/kWh for all consumers, limited to that year; 2026: 2.05).

Customers with a normal tariff but `Tarif Typ` "flex" pay grid costs and levies separately. The report leaves them out of their revenue, so they are left out of the costs too.

Dynamic customers pay the market price themselves, so their consumption and purchases stay out of the budget and out of the purchase price. Their margin (supplier working price + base price) goes into the row "Deckungsbeitrag Dynamisch + Neukunden", and they count towards the ESFORIN fee tier. Their number and margin are in the parameters `Kunden Dynamisch (Ø)` and `Marge Dynamisch / Jahr`.

The monthly customer numbers replace the budget's cancellation formula (`Kuendigungen` becomes 0). Tell the user the first time this happens for a budget.

## Rules built into the scripts

- Estimate = 70 % Base + 30 % Peak + fee. Peak = Base × ratio per calendar month (`PEAK_BASE_RATIO` in `scripts/config.py`; update it together with its source text when newer Peak prices are available).
- Only non-dynamic customers count (no "Dynamisch" in the tariff name). "Wärme" customers have an HT and an NT row (`Zählwerk`); both count. Exports without that column listed the full consumption twice, so identical rows count only once. The dry run prints how many were skipped; it should be 0.
- Once a month has an ESFORIN invoice it is final and its estimate is ignored. The running month keeps its last estimate.
- The same VERBUND purchase twice is refused. If the user confirms it is a second, identical order, use `--allow-duplicates`.
- A budget is related when its year has months in `Übersicht`. `Beschaffung` column D of those months (and the D1/F1 labels) receives the prices. Budgets with a separate row "Stromkunden Bestand" also receive the expected consumption in "Stromabsatz kWh", because both cover existing fixed-price customers only. Customers, revenue and grid costs change only in step 4.

After changing a script, run `python3 -m unittest discover -s tests`.

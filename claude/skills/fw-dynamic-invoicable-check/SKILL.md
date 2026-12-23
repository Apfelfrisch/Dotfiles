---
name: fw-dynamic-invoicable-check
description: Check which monthly due invoices on production KVS (kvs.friesen-maschine.de) that are a contract's first billing period (period start = Lieferbeginn) are invoicable — smart meter, start reading (SMV) and load profile coverage — claim overdue missing start readings / load profiles via ORDERS 17113, and keep the Google Sheet "dynamisch-invoicable" as the list of contracts that are not invoicable yet (one row per contract; invoicable ones are removed). Use when asked to check new dynamic/monthly customers for invoicability or to fill the dynamisch-invoicable sheet.
disable-model-invocation: true
---

# Dynamic invoicability check

Runs against production. The only writes are the ORDERS 17113 claims in step 3, sent through the same endpoints as the "Lastgang reklamieren" / "Zählerstand reklamieren" buttons on `/ediitems/orders/value-complaints`. Never click action buttons on the due-invoice page (estimate, generate tariff, promote, shift, store from grid invoice).

## 1. Open KVS in Chrome

Follow the `anthropic-skills:chrome-browser` skill (load the Chrome tools in one ToolSearch call, including `javascript_tool`; call `tabs_context_mcp`; work in a new tab).

Navigate to `https://kvs.friesen-maschine.de/contract/due-invoice?due-invoice-filter%5Binterval%5D=monthly`. If a login page appears, stop and ask the user to log in.

## 2. Collect and check rows

First hand over the contracts already in the sheet, so that ones whose first period is no longer due are rechecked too instead of keeping an old status: load the Google Sheets connector and look up the tab (see step 4, including what to do if it isn't available), `get_values` on `'<tab>'!A:Q`, save it to `<scratchpad>/sheet-contracts.json`, run `node <skill dir>/sheet-sync.mjs contracts <scratchpad>/sheet-contracts.json` and set its output on the KVS tab with `javascript_tool`: `window.__sheetContracts = <output>`. If the command reports a missing column or invalid rows, show them to the user and ask. `collect.js` refuses to run without this list.

Then read `collect.js` next to this file and run its full contents with `javascript_tool` on the KVS tab, prefixed with `await `. It:

- loads every page of the monthly due-invoice list as Inertia JSON,
- keeps rows where `period_from` is before today and equals the delivery point's Lieferbeginn (`delivery_point.delivery_start` on `/delivery-point/{id}`), i.e. the contract's first billing period, whatever month or day it starts on (rows whose delivery-point page fails to load are kept with an error),
- adds the sheet's contracts that aren't among those rows (`due: false`), with the period and customer from the sheet,
- per row sets the check window `period_from` – `check_until`, where `check_until` is the day after `period_until` or today, whichever is earlier,
- per row checks via the KVS APIs:
  - **smart meter**: a `LAZ` meter is attached, or an `MME`/`EHZ` meter with an SMGW number (`gateway_no` on the meter or `gateway_device_no` on one of its devices) (`/api/delivery-point/{id}/meter`),
  - **start reading**: an `SMV` reading dated `period_from` (`/api/delivery-point/{id}/meter-reading`),
  - **load profile**: quarter-hour positions in the check window, fetched for every month it touches (`/api/ediitems/mscons/load-profile/malo/{malo}/{year}/{month}`, same data as `/ediitems/mscons/load-profile/malo`), compared to the expected count,
- **email**: the contract's current `contract.email` from the contract page (`/contract/{contract_no}`) (informational; empty if the page fails to load),
- **Messstellenbetreiber**: `malo.assigned_mpo` from the delivery-point page (`/delivery-point/{id}`), named via `/market-partner/{code}`, written as `<name> (<BDEW code>)` (informational, not part of the invoicability check),
- sets `invoicable = ja` only if smart meter, start reading and load profile pass,
- stores the rows in `window.__dynamicInvoicable.rows`.

If `matchedRows` is 0, report that and stop. Stay on the KVS tab — step 3 needs `window.__dynamicInvoicable`.

## 3. Claim missing values

Read `claim.js` and run it the same way on the same KVS tab (no navigation in between). Claims wait 5 days: only rows whose `period_from` is more than 5 days before today are claimed. Rows without a smart meter (`smart_meter = nein`) are never claimed. Rows that are only in the sheet (`due: false`) get no new claims; existing ones are still shown.

- **start reading missing** (`start_reading = fehlt`) → Z12 missing-reading complaint for all registers valid on `period_from` (`POST /ediitems/orders/missing-reading/{deliveryPointId}`).
- **load profile completely missing** (`load_profile = fehlt (0 von …)`; partial coverage is not claimed) → Z06 load-profile complaint, OBIS `1-1:1.29.0`, `period_from 00:00` until `check_until 00:00` (`POST /ediitems/orders/value-complaints`).

Before placing, it checks the list on `/ediitems/orders/value-complaints`: any complaint for the same MaLo/delivery point covering the date counts as already claimed, and its creation date is used instead. Rejected ones (APERAK `failed` or ORDRSP `rejected`) are never resent; they are written as `<date> abgelehnt (APERAK <code>)` so a human can fix the cause.

It fills `start_reading_claimed_at` / `load_profile_claimed_at` with the claim date (today for new claims, the original date for existing ones) or `Fehler: …`. A second claim for the same MaLo in one run can fail with "Offene Reklamation in Bearbeitung" because the first is still pending; the next run after the EDIFACT run retries it.

It returns `header` and `body` (tab-separated, columns A–Q) and a `claimed` list for the report.

## 4. Update the Google Sheet

The sheet itself is the table of record, read and written through the Google Sheets connector (load its tools with ToolSearch `google sheets`). If the connector isn't available, stop and ask the user to enable it; there is no browser fallback. Spreadsheet: `dynamisch-invoicable`, ID `1mJJ1goROghe1XbcgXZuGew4wdwatQaf9A2E9okpmDY4`.

The sheet lists the contracts that are not invoicable yet, one row per contract. A contract in this run is written to the row where it already sits, so the order people sort, row colours and notes from column R on stay with it. New non-invoicable contracts go below the last filled row; new invoicable ones are never added. Afterwards every row whose `invoicable` is `ja` is deleted as a whole row (columns R on included), whether it was marked in this run or is left over from an older one. Columns A–Q of rows in this run are owned by this skill (manual edits there are overwritten). Every contract in the sheet is part of the run, so `plan` should report `untouched: 0`; anything else means a row was added since step 2. Other rows and columns from R on are never touched, except that deleted rows take theirs with them.

1. **Tab:** `get_spreadsheet` with `fields: ["sheets.properties"]`; use the `title` of the tab with `sheetId` 0 (currently `Tabellenblatt1`), and that `sheetId` for step 6.
2. **Run file:** write `header + "\n" + body` from step 3 to `<scratchpad>/run.tsv` (Write tool). The JavaScript tool cuts long strings, so fetch the body as an array of lines (`window.__dynamicInvoicable.body.split("\n")`, about 30 lines per call) and check the copy: compare a SHA-256 of the body computed in the page (`crypto.subtle.digest`) with one computed locally.
3. **Read the sheet:** `get_values` on `'<tab>'!A:Q` (hidden and filtered rows are included). Save the result as JSON to `<scratchpad>/sheet-before.json`.
4. **Check the structure and plan the write:** `node <skill dir>/sheet-sync.mjs plan <scratchpad>/run.tsv <scratchpad>/sheet-before.json <tab> > <scratchpad>/payload.json`.
   It prints `{updated, appended, skippedInvoicable, untouched, lastRow}` to stderr and writes `{range, values}`: one block from `A1`, with the header in row 1, a full row (A–Q) for every contract in this run that is already in the sheet or not invoicable, and `null` (leave the cell as it is) in every other row. Contracts already in the sheet are written even when they are now invoicable, so their `invoicable` cell says `ja` for step 6. Before planning anything it checks the structure: the header in A1:Q1 must match this run's columns name for name and in order (an empty sheet gets the header written). If a column was inserted, moved, renamed or deleted in A–Q, or a contract appears twice, it prints the mismatches, writes no payload and exits with 1. Then show the user the mismatches and ask how to fix the sheet; never write until `plan` passes. New contracts go below the last row that has anything in A–Q.
5. **Write** right after the plan, so nobody re-sorts in between: one `update_values` call with that `range` and `values`. It parses input like typing in the UI, which is what the values are made for (dates and numbers become dates and numbers; `claim.js` already puts `'` in front of text starting with `=`, `+`, `-` or `@`).
6. **Remove invoicable rows:** right after the write, `get_values` on `'<tab>'!A:Q` again, save it to `<scratchpad>/sheet-written.json`, then `node <skill dir>/sheet-sync.mjs prune <scratchpad>/sheet-written.json <sheetId> > <scratchpad>/prune.json`. It finds the `invoicable` column by its header, prints `{removed}` (row and contract of every row with `ja`) to stderr and writes `{requests}`: `deleteDimension` requests, bottom row first so earlier deletes don't shift later ones. If `requests` isn't empty, send it straight away with one `update_spreadsheet` call. Always plan the delete from this fresh read, never from row numbers of an earlier one.
7. **Verify:** `get_values` on `'<tab>'!A:Q`, save it to `<scratchpad>/sheet.json`, then `node <skill dir>/sheet-sync.mjs verify <scratchpad>/run.tsv <scratchpad>/sheet.json`. It checks that no row with `invoicable = ja` is left, compares each non-invoicable contract of this run with what the sheet displays and prints `{checked, problems}`. Look into every problem before reporting: a contract that isn't exactly once in the sheet means someone sorted or deleted rows between read and write (run 3–7 again); an invoicable row still there means step 6 was skipped or failed (run 6 again); a value that only differs in how it is displayed (number or date format) is a formatting issue, not wrong data. Never write or delete a second time without reading `A:Q` again.

## 5. Report

Reply with: rows checked, how many are invoicable, a short list of the non-invoicable ones with the failing check (contract no, customer, reason), the claims placed (new vs. already existing, plus any `Fehler`), the contracts removed from the sheet as invoicable, the ones rechecked only because they are in the sheet (`sheetOnly`), and the sheet link.

---
name: fw-tariff-component-check
description: Check on production KVS (kvs.friesen-maschine.de) that the tariffs behind this month's monthly due invoices carry every tariff component that is invoiced almost always (Arbeitspreis/Grundpreis Versorger, Stromsteuer, Wirkarbeit, Netz-Grundpreis, Konzessionsabgabe, KWKG, Offshore, §19 StromNEV), and report the contracts whose tariff is implausible. Read-only. Use when asked to check the tariff components or tariff plausibility of the monthly invoices, or invokes /fw-tariff-component-check.
disable-model-invocation: true
---

# Tariff component check (monthly invoices)

Runs against production and only reads. Never click anything on the due-invoice or tariff pages ("Tarif berechnen", estimate, promote, shift, component edits).

## 1. Open KVS in Chrome

Follow the `anthropic-skills:chrome-browser` skill (load the Chrome tools in one ToolSearch call, including `javascript_tool`; call `tabs_context_mcp`; work in a new tab).

Navigate to `https://kvs.friesen-maschine.de/contract/due-invoice?due-invoice-filter%5Binterval%5D=monthly`. If a login page appears, stop and ask the user to log in.

## 2. Check the tariffs

Read `check.js` next to this file and run its full contents with `javascript_tool` on the KVS tab, prefixed with `await `. It:

- loads every page of this month's monthly due-invoice list (all rows, one per contract: the most overdue period),
- per row decides the billing type: **RLM** when the meter active on `period_until` (latest `valid_from` on or before it, `/api/delivery-point/{id}/meter`) is a `LAZ`, otherwise **SLP**, the same rule the due-invoice list uses,
- loads the delivery point's tariff versions (deferred Inertia prop `tariffs` on `/delivery-point/{id}/tariffs`, 5 per page, newest first, paged with `customer-tariff-page`) back to the one in force on `period_from`, ignoring versions that start after `period_until`,
- checks that the versions overlapping `period_from` – `period_until` cover the whole period:
  - **covered**: those versions are checked,
  - **waiting for "Tarif berechnen"**: the period is still running (`period_until` ≥ today), the newest version is dynamic, and every uncovered day lies after it. Dynamic tariffs are only extended once the month has ended, so this is expected: the overlapping versions are checked, or the newest version when none overlaps (the next slice is built from it), and the row gets `awaits_extension` instead of failing,
  - **gap**: anything else (the period has ended, the tariff isn't dynamic, a hole in the middle, or no version at all). The row fails with `kein Tarif <von> – <bis>`, plus `(Tarif berechnen)` when the tariff is dynamic,
- per version collects the component keys of all its prices (`/api/contract/tariff/{priceId}/component`; the id is a **price** id) — the union, so HT/NT tariffs whose NT price has no base fees pass,
- checks each version against the rules below and stores the rows in `window.__tariffComponentCheck.rows` (implausible ones in `.implausible`).

It returns only the counts. Read the implausible rows from `window.__tariffComponentCheck.implausible` in slices of about 20 (the JavaScript tool cuts long results), and also the rows with `hints`.

### Rules

A requirement is met when any of its keys is present. The rules live in `REQUIRED` and `HINTS` at the top of `check.js`; change them there.

| Requirement | Keys | SLP | RLM |
|---|---|---|---|
| Arbeitspreis Versorger | `supplierWorkingPrice`, `supplierPurchasePrice` | required | required |
| Grundpreis Versorger | `supplierBasePrice` | required | required |
| Stromsteuer | `energyFee` | required | required |
| Wirkarbeit | `workingPrice`, `workingPriceHighLoad`, `workingPriceLowLoad` | required | — |
| Netz-Grundpreis | `baseFee` | required; hint only on Wärme + / Mobil + tariffs; not checked for §14a Modul 2 | — |
| Konzessionsabgabe | `concessionFee` | required | — |
| KWKG | `kwkFee` | required | — |
| Offshore | `offshoreFee` | required | — |
| §19 StromNEV | `sku` | required | — |
| Messstellenbetrieb | `measuringFee`, `measuringPointFee` | hint only | — |

Why:

- RLM invoices read only the supplier components and Stromsteuer from the tariff; grid fees, KA, levies and Messstellenbetrieb come from the grid operator's INVOIC.
- `eegFee` and `ablav` are zero and get dropped when grid fees are resolved, so they are never required.
- Messstellenbetrieb is legitimately absent when the MSB bills the customer directly, so a missing one is only a hint.
- Wärme + / Mobil + tariffs (controllable devices, matched by tariff name in `CONTROLLABLE_DEVICE_TARIFF`) often have no grid base fee: the grid operator charges none and the zero value is dropped, so a missing one is only a hint.
- Tariffs with the `fix` filter still store grid and levy components (as information), so the same rules apply.

A row is plausible when its period is covered (or waiting for "Tarif berechnen") and every checked tariff version meets all requirements. A row whose data failed to load has `error` set and counts as not plausible.

## 3. Report

Reply with:

- the month, rows checked, plausible / implausible / errors,
- a table of the implausible rows: contract no, customer, billing type, period, tariff(s), missing components (or the error),
- how many rows are waiting for "Tarif berechnen" (count only; list them only if their components fail),
- separately, the rows with only hints (contract no, customer, hint), kept short,
- if one component is missing on many rows, say so up front: that points to a resolution problem (e.g. a missing price sheet or a levy price) rather than to single tariffs.

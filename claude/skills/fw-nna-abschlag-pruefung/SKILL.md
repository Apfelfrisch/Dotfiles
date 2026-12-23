---
name: fw-nna-abschlag-pruefung
description: Work through NNA Abschlagsrechnungen in "Manuelle Prüfung" on the SCHARR powercloud production system (scharr.gates-prod.powercloud.de) — skip the A26 deposit check and start the NNA process when the deposit deviation is small, ignore the rest. Use when the user asks to process/abarbeiten NNA Abschläge, Manuelle Prüfung, "Abschlag ist größer als errechneter Maximalwert", or invokes /fw-nna-abschlag-pruefung, usually with a due date ("Fällig am bis …").
disable-model-invocation: true
---

# NNA Abschlagsrechnungen abarbeiten (powercloud, PRODUKTIV)

Production system. Never click "Beleg beenden". Only act on the rules below.

## Inputs

- **Fällig am ≤ DATUM** — ask if the user didn't give one.
- Thresholds (defaults, user may override): ignore when deviation **> 30 % AND > 5 €** (deviation % is relative to the Maximalwert).

## Decision rules (per invoice)

1. Rejection table must have **exactly one row, code A26** ("Abschlag von X ist größer als errechneter Maximalwert von Y"). Any other/extra reason (A27 "bereits abgerechnet", Zahlungsziel, …) → **Ignorieren**, list the reasons.
2. Maximalwert 0 → **Ignorieren**.
3. `diff = X − Y`, `pct = diff / Y`. If `pct > 30 % && diff > 5 €` → **Ignorieren**.
4. Otherwise → **Prüfungsschritt überspringen**, then **NNA Prozess Starten**. If the start link never appears and the skip link is gone, the invoice went straight to Freigegeben — that's fine.

## Setup

1. Load the chrome-browser skill / tools (`tabs_context_mcp`, `navigate`, `computer`, `find`, `form_input`, `get_page_text`, `javascript_tool`) in one ToolSearch.
2. Open `https://scharr.gates-prod.powercloud.de/net:invoices?filter=inUserInteraction` (tab "Manuelle Prüfung").
3. Set filters in the grid header: **Art = Abschlagsrechnung** (`form_input` on the Art combobox), **Fällig am**: operator `<=`, value `DATUM`, Enter. Confirm via screenshot that both filters are active and note the record count.
4. Inject the script: read `scripts/nna.js` (next to this file) and pass its full contents to `javascript_tool`. Optionally set `window.__nnaMaxPct` / `window.__nnaMaxEur` first if the user changed thresholds.
5. `await window.__nnaLoadIds()` → loads all IDs of the filtered list (sets jqGrid rowNum to 1000).

Before the first live action, do a short dry check: show the user the decisions for the first few invoices and get a go. The user may also ask to start with single invoices.

## Run loop

Process **2 invoices per call** (user preference; adjust if asked):

```js
const out = []; for (let i = 0; i < 2 && window.__nnaIdx < window.__nnaIds.length; i++) out.push(await window.__nnaFmt(window.__nnaIds[window.__nnaIdx++])); out.push(`(${window.__nnaIds.length - window.__nnaIdx} übrig)`); out.join('\n')
```

After **every** call, print the lines as plain text, one per line, exactly in this format (user wants it this way — no markdown table, no code block):

```
1289151 | PRN006492161388 | 20.17 vs 19.72 | 0.45 € | 2.3 % → Überspringen + NNA gestartet
1288926 | PRN006492161596 | 92.44 vs 64.59 | 27.85 € | 43.1 % → Ignorieren
```

Don't ask for confirmation between batches once the user said go. Answer "wie viele übrig?" from the `(N übrig)` line.

## Recovery

- **`window.__nnaIds` undefined / filters reset** (page reloaded): re-apply filters (Art often resets to "Alle"), re-inject `scripts/nna.js`, then `await window.__nnaLoadIds(LAST_ID)` where `LAST_ID` is the last processed ID — the list is sorted descending, so this resumes below it.
- **`FEHLER: Start-Link fehlt`**: re-check that invoice once after a few seconds; report if still stuck.
- **Auto-mode classifier denies a call**: stop, report the last processed ID and remaining count, and ask the user to approve / switch permission mode. Do not work around it.
- **Tab frozen after a click** (native confirm dialog): ask the user to dismiss it in Chrome.

## Finish

Summarise: total reviewed, list of **ignored** invoices grouped by reason (over limit / Maximalwert 0 / extra reasons like A27 with the referenced invoice), any errors. Mention that processed invoices may still show for a few minutes while the system queue runs.

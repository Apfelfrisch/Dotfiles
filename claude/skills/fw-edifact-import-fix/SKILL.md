---
name: fw-edifact-import-fix
description: Triage failed EDIFACT imports on production KVS (kvs.friesen-maschine.de) — read "Edifact-File not parse to Database" errors from the edifact log channel, look up each file's envelope by UNB reference, check the message against the BDEW AHB, and when the file is wrong but the fix is easy, correct the message content and mark it for reimport. Use when asked to check/fix failed edifact imports, the edifact log, or invokes /fw-edifact-import-fix.
disable-model-invocation: true
---

# Fix failed EDIFACT imports

Runs against production. The only writes are, per fixed envelope, saving corrected message content, "Erneut importieren" and deleting that file's log entries (step 5). Never use "Alle löschen", never delete log entries of files you didn't fix, never "Als erledigt markieren", never touch REMADV regenerate buttons.

## 1. Open KVS in Chrome

Follow the `anthropic-skills:chrome-browser` skill (load the Chrome tools in one ToolSearch call, including `javascript_tool`; call `tabs_context_mcp`; work in a new tab).

Navigate to `https://kvs.friesen-maschine.de/site/log?log-filter%5Bchannel%5D=edifact`. If a login page appears, stop and ask the user to log in.

## 2. Collect failures

Read `collect.js` next to this file and run its full contents with `javascript_tool` on the KVS tab, prefixed with `await `. It loads every log entry of channel `edifact` matching `Edifact-File not parse to Database` (written by `app/Jobs/EdiMessage/ImportToItems.php`), takes the UNB reference from the filename (last `_` part before the extension, e.g. `UTILMD__9904792000008_9985670000005_20261203_010406048755.txt` → `010406048755`), and resolves the envelope through the inbox list (`/ediitems/envelope/inbox?edifact-filter[state]=all&edifact-filter[unb_ref]=…`). Each failure carries `error`, `exception_file` (e.g. `vendor/kvsystem/edienergy/src/Messages/Utilmd/U55649/Mapping.php:22`) and `envelopes` (`id`, `content_type`, `sub_type`, `processed`, …).

- No failures → report that and stop.
- A failure with no envelope, or with several → report it, don't guess.
- Several failures with the same `error` and `exception_file` usually share one cause: analyse one first, then check the others against that finding.
- An envelope with `processed: false` is already queued for reimport (someone fixed it, or a reimport is pending): skip it and say so.

## 3. Read the message

Per envelope (envelope page: `https://kvs.friesen-maschine.de/ediitems/envelope/<id>`):

- **Content:** `GET /api/ediitems/envelope/<id>/message-content` → `{content}`, one segment per line, escaped `?'` shown as `'`. Write it to `<scratchpad>/<id>.orig.edi` (kept for rollback).
- **Raw:** `GET /ediitems/envelope/<id>/download` — check whether it contains `?'` (an escaped apostrophe inside a value). The save endpoint strips every `'` (see step 5), so such a message loses that apostrophe when saved; mention it in the report if you fix the file anyway.
- **Why it failed:** read `exception_file` in the local checkout (`/home/nils/Code/Pebs/vendor/...` or `app/...`) and follow the mapping back to the segment/DE it expected. `Undefined array key "x"` in a `Mapping.php` means a segment or qualifier the mapper relies on is missing or has an unexpected value.

## 4. Check against the AHB

Identify from the message: message type and version (`UNH`, e.g. `UTILMD:D:11A:UN:S2.1`), Prüfidentifikator (`BGM`/`RFF+Z13`), message date (`DTM+137`).

Get the AHB valid on the message date via the BDEW MaKo document API — titles alone mislead (drafts and future releases are published years ahead):

- `GET https://www.bdew-mako.de/api/documents` → `{data: [{id, fileId, title, validFrom, validTo}]}`; pick the AHB for the message type whose `validFrom <= message date <= validTo` (`validTo` null = open-ended), preferring the "konsolidierte Lesefassung mit Fehlerkorrekturen".
- `GET https://www.bdew-mako.de/api/downloadFile/<fileId>` → PDF. Cache PDF and text in `~/.cache/bdew-ahb/` and reuse them on later runs.
- `pdftotext -layout ahb.pdf ahb.txt` (layout mode is required, otherwise the PID columns collapse), then `grep -n "<PID>" ahb.txt`: the PID's table starts where a `Prüfidentifikator  55xxx  55yyy …` header repeats on every page. Segment rows (`SG8 RFF 00077`) give Muss/Soll/Kann per PID column, DE rows (`SG8 RFF 1153`) the allowed values, the rightmost column the `[nnn]` conditions. The AHB's worked examples (grep for segment literals like `RFF+Z`) show real layouts.

Decide which of these it is:

- **File wrong, fix easy** — one or a few defects whose correct form follows unambiguously from the AHB and the rest of the message: wrong/missing qualifier, wrong code-list value that is an obvious typo, a mandatory segment whose content is fully derivable from the message itself, segment in the wrong position, wrong UNT segment count. → step 5.
- **File wrong, fix not easy** — the fix would need data that isn't in the message (we would invent business data), the PID/process itself is wrong, or the defects are many. → don't change it; report what is wrong per AHB (segment, DE, AHB rule/condition) and suggest the action (clarify with sender / APERAK).
- **File conformant, our mapper is wrong** — the AHB allows what the sender sent and `exception_file` can't handle it. → don't change the file; report the mapper bug with `file:line`, the segment that triggers it, and a proposed fix. `kvsystem/edienergy` fixes go into the upstream checkout `~/Code/php/edi-energy`, not into `vendor/` — propose, don't patch during this run.

## 5. Fix and reimport

Only for "file wrong, fix easy". Send both requests with `fetch` from the KVS tab (requires an admin user; the save endpoint returns 403 otherwise → stop and report):

```js
const xsrf = decodeURIComponent(document.cookie.match(/XSRF-TOKEN=([^;]+)/)[1]);
const headers = { "Content-Type": "application/json", Accept: "application/json", "X-Requested-With": "XMLHttpRequest", "X-XSRF-TOKEN": xsrf };
```

1. **Edit** the content from step 3 (one segment per line, no trailing `'`). If segments were added or removed, update the count in `UNT` (segments from `UNH` to `UNT` inclusive). Write it to `<scratchpad>/<id>.fixed.edi` and show the user a diff against `<id>.orig.edi`.
2. **Save:** `POST /api/ediitems/envelope/<id>/message-content` with body `{content}` → `{success: true}`. The server strips every `'`, turns each newline into `'`, and parses the result (`SaveMessageContentController`); a parse error means the edit broke the syntax — restore from `.orig.edi` if anything was saved.
3. **Verify:** `GET` the content again and compare it line by line with `.fixed.edi`.
4. **Reimport:** `POST /ediitems/envelope/<id>/reprocess` (the "Erneut importieren" button; sets `processed = 0`). Check via the inbox lookup from step 2 that the envelope now shows `processed: false`.

`edifact:import-to-items` picks it up within 5 minutes. It only takes envelopes with `control = 7` (CONTRL accepted) and an empty `aperak_code`; if the envelope doesn't match that, the reprocess flag does nothing — report it and keep its log entry.

5. **Remove the log entries** of each reimported file right after its reimport is queued — don't wait for the next import run. The log is the to-do list: a file that fails again gets a new entry from the import run. `DELETE /site/log/<channel>` removes one line, addressed by its line number (`row`), and every later line moves up by one — and **without `row` it empties the whole log file**. So:
   - Re-read the log (all pages of `/site/log?log-filter[channel]=edifact`) and take the rows fresh; never reuse row numbers from step 2. Delete every entry whose `filename` matches the reimported file and whose `datetime` is before the fix.
   - Delete in descending `row` order, one request per row, each with a JSON body `{row}` where `row` is checked to be a positive integer before sending: `fetch("/site/log/edifact", { method: "DELETE", headers, body: JSON.stringify({ row }) })`. A `405` is expected: the controller redirects back and `fetch` repeats the DELETE on the referring page — the delete itself has happened.
   - Re-read the log afterwards: the deleted entries must be gone and every other entry still there. If an unrelated entry vanished, report it with its filename and error.

## 6. Report

One block per failed file: filename, envelope link, error with `file:line`, verdict (fixed + reimport queued + log entry removed / sender error, not easily fixable / mapper bug), and for each the AHB evidence (PID, segment, DE, rule) and the change made or proposed. If files were fixed, suggest re-running this skill after the next import run: a fix that still fails shows up as a new log entry.

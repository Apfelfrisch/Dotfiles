import argparse
import email
import json
import mailbox
import re
import subprocess
from datetime import datetime, timezone
from email import policy
from email.utils import parsedate_to_datetime
from pathlib import Path

import config
from months import key

INVOICE_FILE = re.compile(r"^\d+_Friesenwerk_\d{4}-\d{2}_\d+_[MX]\.pdf$", re.I)
INVOICE_LINE = re.compile(
    r"(?m)^\s+\d\s+([\d.]+,\d{3}) (MWh|Stück)\s+(.+?)\s{2,}[\d.]+,\d{4}\s+\d+,\d\d %\s+([\d.]+,\d\d)$"
)
SERVICE_FEES = ("Grundpreis", "REMIT")
ORDER_STATUS = re.compile(r"Order (\d+) wurde (?:auf )?(.+?) (?:gesetzt|geändert)")


def number(text):
    return float(text.replace(".", "").replace(",", "."))


def mail_root():
    roots = [r for g in config.MAIL_GLOBS for r in Path.home().glob(g) if (r / "INBOX").exists()]
    if not roots:
        raise SystemExit("Thunderbird-Postfach nicht gefunden")
    return roots[0]


def messages(root):
    parse = lambda fp: email.message_from_binary_file(fp, policy=policy.default)
    seen = set()
    for pattern in config.MAIL_FOLDERS:
        for path in sorted(root.glob(pattern)):
            if path.suffix or not path.is_file():
                continue
            for message in mailbox.mbox(path, factory=parse, create=False):
                if message["message-id"] not in seen:
                    seen.add(message["message-id"])
                    yield message


def pdf_text(content):
    run = subprocess.run(["pdftotext", "-layout", "-", "-"], input=content, capture_output=True, check=True)
    return run.stdout.decode()


def parse_invoice(text, name):
    period = re.search(r"Leistungszeitraum\s+(\S+)", text)
    total = re.search(r"Gesamt Netto\s+([\d.,]+)", text)
    if not period or not total:
        raise SystemExit(f"{name}: Leistungszeitraum oder Nettosumme nicht lesbar")
    sign = -1 if name.upper().endswith("_X.PDF") else 1
    invoice = {"month": key(datetime.strptime(period[1], "%d.%m.%Y")), "energy_mwh": 0, "fee_mwh": 0, "eur": 0}
    line_sum = 0
    for quantity, unit, text_, amount in INVOICE_LINE.findall(text):
        line_sum += number(amount)
        if text_.startswith("Stromlieferung"):
            invoice["energy_mwh"] += number(quantity)
        elif text_.startswith("Transaktionsentgelt"):
            invoice["fee_mwh"] += number(quantity)
        elif any(fee in text_ for fee in SERVICE_FEES):
            continue
        elif "Drittmengen" not in text_:
            raise SystemExit(f"{name}: unbekannte Position '{text_}'")
        invoice["eur"] += sign * number(amount)
    if abs(line_sum - number(total[1])) > 0.005:
        raise SystemExit(f"{name}: Positionen {line_sum:.2f} ≠ Gesamt Netto {total[1]}")
    return invoice


def esforin_purchases(invoices):
    result = {}
    for name, invoice in sorted(invoices.items()):
        entry = result.setdefault(invoice["month"], {"mwh": 0, "fee_mwh": 0, "eur": 0, "files": []})
        entry["mwh"] += invoice["energy_mwh"]
        entry["fee_mwh"] += invoice["fee_mwh"]
        entry["eur"] += invoice["eur"]
        entry["files"].append(name)
    for month, entry in result.items():
        entry["complete"] = abs(entry["mwh"] - entry.pop("fee_mwh")) < 0.001 and any(
            f.upper().endswith("_M.PDF") for f in entry["files"]
        )
        entry["mwh"], entry["eur"] = round(entry["mwh"], 3), round(entry["eur"], 2)
    return dict(sorted(result.items()))


def scan(since):
    invoices, orders = {}, {}
    for message in messages(mail_root()):
        for part in message.walk():
            name = part.get_filename() or ""
            if INVOICE_FILE.search(name) and name not in invoices:
                invoices[name] = parse_invoice(pdf_text(part.get_payload(decode=True)), name)
        if config.VERBUND_SENDER in str(message["from"]):
            body = message.get_body(("plain", "html"))
            found = ORDER_STATUS.search(re.sub(r"<[^>]+>", " ", body.get_content())) if body else None
            if found:
                orders.setdefault(found[1], []).append((parsedate_to_datetime(str(message["date"])), found[2]))
    moved = {}
    for order, events in sorted(orders.items()):
        events.sort()
        if events[-1][0] >= since:
            moved[order] = [f"{date:%Y-%m-%d %H:%M} {status}" for date, status in events]
    return {"esforin": esforin_purchases(invoices), "verbund_orders_moved": moved}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", required=True, help="YYYY-MM-DD")
    since = datetime.strptime(parser.parse_args().since, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    print(json.dumps(scan(since), ensure_ascii=False, indent=1))

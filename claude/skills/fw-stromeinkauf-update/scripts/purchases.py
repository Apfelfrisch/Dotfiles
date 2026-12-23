from datetime import datetime

import config
from months import base_hours, month, month_range, peak_hours

HOURS = {"base": base_hours, "peak": peak_hours}


def verbund_rows(orders):
    rows = []
    for order in orders:
        hours = HOURS[order["product"].lower()]
        parts = [(m, round(order["mw"] * hours(m), 3)) for m in month_range(month(order["from"]), month(order["to"]))]
        total = sum(mwh for _, mwh in parts)
        if "mwh" in order and abs(total - order["mwh"]) > 0.05:
            raise SystemExit(f"Order {order.get('id', '?')}: {total:.1f} MWh berechnet, {order['mwh']} MWh angegeben")
        rows += [
            (m, "VERBUND", mwh, f"=ROUND({mwh:g}*({order['price']:g}+{config.FEE_EUR_MWH:g}),2)")
            for m, mwh in parts
        ]
    return rows


def esforin_rows(purchases):
    incomplete = [m for m, p in purchases.items() if not p["complete"]]
    if incomplete:
        raise SystemExit(f"ESFORIN-Belege unvollständig (Menge ≠ Transaktionsentgelt): {', '.join(incomplete)}")
    return [(datetime.strptime(m, "%Y-%m"), "ESFORIN", p["mwh"], p["eur"]) for m, p in purchases.items()]

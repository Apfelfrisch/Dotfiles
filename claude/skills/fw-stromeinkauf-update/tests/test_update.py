import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

import forecast
import margin_report
from mailbox_scan import esforin_purchases, parse_invoice
from months import add_months, base_hours, peak_hours
from purchases import esforin_rows, verbund_rows
from stromeinkauf import amount

INVOICE = """
Leistungszeitraum 01.08.2026 - 31.08.2026
  1    10,000 MWh          Stromlieferung Tennet            100,0000        0,00 %     1.000,00
  2    10,000 MWh          Transaktionsentgelt Stromlieferung   0,1500       0,00 %        1,50
  3     2,000 MWh          Transaktionsentgelt Stromlieferung   0,1500      19,00 %        0,30
  4     1,000 Stück        Grundpreis 24/7             1.900,0000        0,00 %     1.900,00
 Gesamt Netto   2.901,80
"""
CREDIT = """
Leistungszeitraum 01.08.2026 - 31.08.2026
  1     2,000 MWh          Stromlieferung Tennet            1,5000        19,00 %        3,00
 Gesamt Netto   3,00
"""


class HoursTest(unittest.TestCase):
    def test_daylight_saving(self):
        self.assertEqual([base_hours(datetime(2027, m, 1)) for m in (1, 3, 10)], [744, 743, 745])

    def test_peak(self):
        self.assertEqual(peak_hours(datetime(2027, 1, 1)), 252)

    def test_year_change(self):
        self.assertEqual(add_months(datetime(2026, 12, 1), 13), datetime(2028, 1, 1))


class PurchaseTest(unittest.TestCase):
    def test_quarter_is_split_by_month(self):
        rows = verbund_rows([{"product": "Base", "from": "2027-10", "to": "2027-12", "mw": 0.3, "price": 125.4, "mwh": 662.7}])
        self.assertEqual([r[2] for r in rows], [223.5, 216, 223.2])
        self.assertAlmostEqual(amount(rows[1][3]), 216 * 125.55, places=2)

    def test_wrong_volume_is_rejected(self):
        with self.assertRaises(SystemExit):
            verbund_rows([{"product": "Peak", "from": "2027-01", "to": "2027-01", "mw": 0.1, "price": 250, "mwh": 74.4}])

    def test_esforin_excludes_service_fees_and_nets_credit(self):
        files = {"a_2026-08_1_M.pdf": INVOICE, "a_2026-08_2_X.pdf": CREDIT}
        result = esforin_purchases({name: parse_invoice(text, name) for name, text in files.items()})
        self.assertEqual((result["2026-08"]["mwh"], result["2026-08"]["eur"]), (12, 998.8))
        self.assertTrue(result["2026-08"]["complete"])

    def test_missing_credit_note_is_rejected(self):
        result = esforin_purchases({"a_2026-08_1_M.pdf": parse_invoice(INVOICE, "a_2026-08_1_M.pdf")})
        with self.assertRaises(SystemExit):
            esforin_rows(result)


class ForecastTest(unittest.TestCase):
    def test_shares_sum_to_one_for_partial_year(self):
        shares = margin_report.monthly_shares(datetime(2027, 8, 12), datetime(2027, 12, 31))
        self.assertAlmostEqual(sum(shares.values()), 1)
        self.assertEqual(min(shares), datetime(2027, 8, 1))

    def test_repeated_rows_count_once(self):
        row = {"MaLo": "1", "Von": "01.01.2027", "Bis": "31.12.2027", "Verbrauch": "1867,000", "Lief Grundpreis": "67,020"}
        repeat, other_period = dict(row, **{"Lief Grundpreis": "0,000"}), dict(row, Von="01.10.2027")
        kept = margin_report.without_repeats([row, repeat, other_period])
        self.assertEqual([r["Lief Grundpreis"] for r in kept], ["67,020", "67,020"])

    def test_equal_day_and_night_rows_both_count(self):
        row = {"MaLo": "1", "Von": "a", "Bis": "b", "Verbrauch": "50,000", "Lief Grundpreis": "0,000"}
        rows = [dict(row, **{"Zählwerk": meter}) for meter in ("HT", "NT")]
        self.assertEqual(len(margin_report.without_repeats(rows)), 2)

    def test_active_customers_in_month(self):
        row = {"MaLo": "1", "Von": "01.03.2027", "Bis": "31.12.2027"}
        active = [margin_report.active_customers([row, dict(row)], datetime(2027, m, 1)) for m in (2, 3)]
        self.assertEqual(active, [0, 1])

    def test_estimate(self):
        self.assertAlmostEqual(forecast.estimate_ct_kwh(datetime(2027, 1, 1), 186.09), 20.1302)


if __name__ == "__main__":
    unittest.main()

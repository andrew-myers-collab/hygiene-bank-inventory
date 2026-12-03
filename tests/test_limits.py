import os
import tempfile
import unittest
from datetime import date

from hygiene import cli, core
from helpers import Base, CATALOG, LIMITS


class LimitTests(Base):
    def test_allowed_quantity(self):
        self.receive("diapers", "3", 20)
        res = self.give("H-0001", "diapers", "3", 2)
        self.assertEqual((res.allowed, res.code), (2, ""))

    def test_window_edge_day_14_allowed_day_13_refused(self):
        self.receive("diapers", "3", 20, date(2026, 5, 1))
        self.give("H-0001", "diapers", "3", 2, date(2026, 5, 18))
        ok = self.give("H-0001", "diapers", "3", 2, date(2026, 6, 1))  # 14 days later
        self.assertEqual(ok.allowed, 2)
        self.give("H-0002", "diapers", "3", 2, date(2026, 5, 19))
        no = self.give("H-0002", "diapers", "3", 2, date(2026, 6, 1))  # 13 days later
        self.assertEqual((no.allowed, no.code), (0, "HYG002"))
        self.assertEqual(no.next_date, date(2026, 6, 2))
        self.assertIn("received this item on May 19", no.message)
        self.assertIn("next date is Jun 02", no.message)

    def test_other_size_not_blocked(self):
        self.receive("diapers", "3", 20)
        self.receive("diapers", "4", 20)
        self.give("H-0001", "diapers", "3", 2)
        self.assertEqual(self.give("H-0001", "diapers", "4", 2).allowed, 2)

    def test_no_size_items(self):
        self.receive("wipes", "", 20)
        self.give("H-0001", "wipes", "", 1)
        res = self.give("H-0001", "wipes", "", 1)
        self.assertEqual(res.code, "HYG002")

    def test_override_stored_and_listed(self):
        self.receive("toothpaste", "", 20)
        res = self.give("H-0001", "toothpaste", "", 5, note="coordinator approved")
        self.assertEqual((res.allowed, res.override), (5, True))
        row = self.conn.execute("SELECT override, note FROM visits").fetchone()
        self.assertEqual(row, (1, "coordinator approved"))
        text = "\n".join(cli.visits_report(self.conn, CATALOG))
        self.assertIn("OVERRIDE: coordinator approved", text)
        self.assertIn("Overrides: 1", text)

    def test_override_never_exceeds_stock(self):
        self.receive("toothpaste", "", 2)
        res = self.give("H-0001", "toothpaste", "", 5, note="extra")
        self.assertEqual((res.allowed, res.code), (2, "HYG001"))

    def test_household_pattern(self):
        for bad in ["H-12", "h-0001", "0001", "H-1234567", "H-00A1", ""]:
            with self.assertRaises(core.HygieneError) as cm:
                self.give(bad, "soap", "", 1)
            self.assertEqual(cm.exception.code, "HYG004")
        self.receive("soap", "", 5)
        self.assertEqual(self.give("H-123", "soap", "", 1).allowed, 1)
        self.assertEqual(self.give("H-123456", "soap", "", 1).allowed, 1)

    def test_quantity_check(self):
        for bad in ["0", "-1", "1.5", "two", "", "2 3"]:
            with self.assertRaises(core.HygieneError) as cm:
                self.give("H-0001", "soap", "", bad)
            self.assertEqual(cm.exception.code, "HYG005")

    def test_limits_file_errors(self):
        header = "item,size,max_per_visit,min_days_between,min_stock_packs\n"
        cases = {
            "bad header": "item,size\nsoap,,1\n",
            "unknown item": header + "gum,,1,7,1\n",
            "unknown size": header + "diapers,9,1,7,1\n",
            "not a number": header + "soap,,two,7,1\n",
            "zero max": header + "soap,,0,7,1\n",
            "duplicate": header + "soap,,1,7,1\nsoap,,2,7,1\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                fd, path = tempfile.mkstemp(suffix=".csv")
                os.close(fd)
                self.addCleanup(os.remove, path)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                with self.assertRaises(core.HygieneError) as cm:
                    core.load_limits(path, CATALOG)
                self.assertEqual(cm.exception.code, "HYG006")

    def test_max_per_visit_and_stock_both_limit(self):
        self.receive("diapers", "3", 1)
        res = self.give("H-0001", "diapers", "3", 5)  # max 2, stock 1
        self.assertEqual((res.allowed, res.code), (1, "HYG001"))
        self.receive("diapers", "3", 10)
        res = self.give("H-0002", "diapers", "3", 5)  # max 2, stock 10
        self.assertEqual((res.allowed, res.code), (2, "HYG007"))

    def test_limits_come_from_file(self):
        self.assertEqual(LIMITS[("diapers", "3")].max_per_visit, 2)
        self.assertEqual(LIMITS[("diapers", "3")].min_days_between, 14)


if __name__ == "__main__":
    unittest.main()

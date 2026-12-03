import math
import unittest
from datetime import date, timedelta

from hygiene import core
from helpers import Base, TODAY


class LowStockTests(Base):
    def test_weekly_use_window_edges(self):
        self.receive("soap", "", 100, date(2026, 1, 1))
        self.give("H-0001", "soap", "", 2, TODAY - timedelta(days=28))  # outside
        self.give("H-0002", "soap", "", 2, TODAY - timedelta(days=27))  # first day inside
        self.give("H-0003", "soap", "", 2, TODAY)  # today counts
        self.assertEqual(core.weekly_use(self.conn, "soap", "", TODAY), 1.0)

    def test_cover_math(self):
        self.receive("diapers", "3", 20, date(2026, 1, 1))
        for n, hh in enumerate(["H-0001", "H-0002", "H-0003", "H-0004"]):
            self.give(hh, "diapers", "3", 2, TODAY - timedelta(days=n))  # 8 packs in 28 days
        weekly = core.weekly_use(self.conn, "diapers", "3", TODAY)
        self.assertEqual(weekly, 2.0)
        self.assertEqual(core.cover_weeks(self.stock("diapers", "3"), weekly), 6.0)

    def test_zero_use_is_infinite_cover(self):
        self.assertTrue(math.isinf(core.cover_weeks(5, 0)))
        self.receive("wipes", "", 50)
        self.assertEqual([r for r in self.low() if r["item"] == "wipes"], [])

    def test_min_stock_rule(self):
        self.receive("wipes", "", 9)  # min is 10, no use
        row = [r for r in self.low() if r["item"] == "wipes"][0]
        self.assertEqual(row["status"], "LOW")
        self.assertIn("no recent use", row["sentence"])
        self.assertIn("Ask donors for wipes.", row["sentence"])

    def test_out_first(self):
        self.stock_all()
        self.give("H-0001", "diapers", "3", 2, TODAY - timedelta(days=1))
        self.adjust("diapers", "3", 1)  # LOW, cover 1 week
        self.adjust("diapers", "6", 0)  # OUT
        rows = self.low()
        self.assertEqual([(r["status"], r["item"], r["size"]) for r in rows],
                         [("OUT", "diapers", "6"), ("LOW", "diapers", "3")])
        self.assertTrue(rows[0]["sentence"].startswith("Diapers size 6."))

    def test_sort_order_cover_ascending_no_use_last(self):
        self.stock_all()
        self.give("H-0001", "diapers", "3", 2, TODAY - timedelta(days=2))
        self.give("H-0002", "diapers", "3", 2, TODAY - timedelta(days=1))  # use 1 per week
        self.give("H-0003", "diapers", "4", 2, TODAY - timedelta(days=1))  # use 0.5 per week
        self.adjust("diapers", "3", 5)  # cover 5.0
        self.adjust("diapers", "4", 1)  # cover 2.0
        self.adjust("wipes", "", 5)  # no use, below minimum
        rows = self.low(weeks=3)
        self.assertEqual([(r["item"], r["size"]) for r in rows],
                         [("diapers", "4"), ("diapers", "3"), ("wipes", "")])
        self.assertTrue(math.isinf(rows[-1]["cover"]))

    def test_mismatch_hint(self):
        self.receive("diapers", "2", 40, date(2026, 1, 1))
        self.give("H-0001", "diapers", "2", 2, date(2026, 5, 30))
        self.give("H-0002", "diapers", "2", 2, date(2026, 5, 31))  # use 1 per week, 36 left
        rows = {(r["item"], r["size"]): r for r in self.low()}
        self.assertEqual(rows[("diapers", "1")]["sentence"],
                         "Diapers size 1. Size 2 has plenty (36 weeks).")

    def test_hint_needs_more_than_8_weeks(self):
        self.receive("diapers", "2", 9, date(2026, 1, 1))
        self.give("H-0001", "diapers", "2", 1, date(2026, 5, 30))
        self.give("H-0002", "diapers", "2", 2, date(2026, 5, 31))  # use 0.75, stock 6, cover 8.0
        rows = {(r["item"], r["size"]): r for r in self.low()}
        self.assertEqual(rows[("diapers", "1")]["sentence"], "Diapers size 1.")

    def test_custom_weeks(self):
        self.receive("diapers", "3", 14, date(2026, 1, 1))
        self.give("H-0001", "diapers", "3", 2, date(2026, 5, 29))
        self.give("H-0002", "diapers", "3", 2, date(2026, 5, 30))  # use 1, stock 10, cover 10
        pick = lambda rows: [r for r in rows if (r["item"], r["size"]) == ("diapers", "3")]
        self.assertEqual(pick(self.low(weeks=2)), [])
        low = pick(self.low(weeks=12))
        self.assertEqual(len(low), 1)
        self.assertEqual(low[0]["sentence"],
                         "Diapers size 3: 10 packs left, about 10.0 weeks. Ask donors for size 3.")


if __name__ == "__main__":
    unittest.main()

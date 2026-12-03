import unittest

from hygiene import core
from helpers import Base, CATALOG, TODAY


class StockTests(Base):
    def test_stock_is_sum_of_moves(self):
        self.receive("diapers", "3", 10)
        self.receive("diapers", "3", 5)
        self.give("H-0001", "diapers", "3", 2)
        self.assertEqual(self.stock("diapers", "3"), 13)

    def test_gift_cut_by_stock(self):
        self.receive("diapers", "3", 1)
        res = self.give("H-0001", "diapers", "3", 2)
        self.assertEqual((res.allowed, res.code), (1, "HYG001"))
        self.assertEqual(self.stock("diapers", "3"), 0)

    def test_zero_stock_refused(self):
        res = self.give("H-0001", "diapers", "3", 1)
        self.assertEqual((res.allowed, res.code), (0, "HYG001"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0], 0)

    def test_adjust_writes_difference(self):
        self.receive("soap", "", 10)
        diff = core.adjust(self.conn, CATALOG, TODAY, "soap", "", 7, "recount")
        self.assertEqual(diff, -3)
        self.assertEqual(self.stock("soap"), 7)
        kinds = [r[0] for r in self.conn.execute("SELECT kind FROM stock_moves ORDER BY move_id")]
        self.assertEqual(kinds, ["receive", "adjust"])
        with self.assertRaises(core.HygieneError):
            core.adjust(self.conn, CATALOG, TODAY, "soap", "", 5, "  ")

    def test_size_isolation(self):
        self.receive("diapers", "3", 10)
        self.assertEqual(self.stock("diapers", "4"), 0)
        self.assertEqual(self.give("H-0001", "diapers", "4", 1).allowed, 0)

    def test_unknown_size_lists_valid_sizes(self):
        with self.assertRaises(core.HygieneError) as cm:
            core.receive(self.conn, CATALOG, TODAY, "diapers", "9", 1)
        self.assertEqual(cm.exception.code, "HYG003")
        self.assertIn("N, 1, 2, 3, 4, 5, 6", cm.exception.message)


if __name__ == "__main__":
    unittest.main()

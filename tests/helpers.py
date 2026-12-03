"""Shared test setup."""
import unittest
from datetime import date

from hygiene import core

CATALOG = core.Catalog.load()
LIMITS = core.load_limits(core.DATA_DIR / "limits.csv", CATALOG)
TODAY = date(2026, 6, 1)


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = core.connect(":memory:")
        self.addCleanup(self.conn.close)

    def receive(self, item, size, qty, day=TODAY):
        core.receive(self.conn, CATALOG, day, item, size, qty)

    def give(self, hh, item, size, qty, day=TODAY, note=None):
        return core.give(self.conn, CATALOG, LIMITS, day, hh, item, size, qty, note)

    def adjust(self, item, size, count):
        core.adjust(self.conn, CATALOG, TODAY, item, size, count, "test recount")

    def stock_all(self, qty=30):
        for item, size in CATALOG.keys():
            self.receive(item, size, qty, date(2026, 1, 1))

    def low(self, weeks=2.0, today=TODAY):
        return core.low_stock(self.conn, CATALOG, LIMITS, today, weeks)

    def stock(self, item, size=""):
        return core.stock(self.conn, item, size)

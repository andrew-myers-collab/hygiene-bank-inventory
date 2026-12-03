import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path

from hygiene import cli, core
from helpers import Base, CATALOG, LIMITS, TODAY


class ReportTests(Base):
    def test_stock_table_order(self):
        self.receive("soap", "", 3)
        self.receive("diapers", "6", 1)
        self.receive("diapers", "N", 2)
        lines = cli.stock_table(self.conn, CATALOG)
        names = [(ln[:14].strip(), ln[14:24].strip()) for ln in lines[1:]]
        self.assertEqual(names, [(i, s or "-") for i, s in CATALOG.keys()])
        self.assertTrue(lines[1].startswith("diapers") and lines[1].endswith("2"))

    def test_visits_list(self):
        self.receive("soap", "", 10)
        self.give("H-0001", "soap", "", 1, date(2026, 5, 1))
        self.give("H-0002", "soap", "", 2, date(2026, 5, 20))
        text = "\n".join(cli.visits_report(self.conn, CATALOG))
        self.assertIn("H-0001", text)
        self.assertIn("Visits: 2. Overrides: 0.", text)
        since = "\n".join(cli.visits_report(self.conn, CATALOG, date(2026, 5, 10)))
        self.assertNotIn("H-0001", since)
        self.assertIn("Visits: 1.", since)

    def test_export(self):
        self.receive("soap", "", 10)
        self.give("H-0001", "soap", "", 1)
        with tempfile.TemporaryDirectory() as tmp:
            names = cli.export(self.conn, CATALOG, LIMITS, TODAY, Path(tmp) / "out")
            self.assertEqual(names, ["low_stock.csv", "stock.csv", "stock_moves.csv", "visits.csv"])
            with open(Path(tmp) / "out" / "visits.csv", newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(rows[0]["household"], "H-0001")
            with open(Path(tmp) / "out" / "stock.csv", newline="", encoding="utf-8") as f:
                stock = {(r["item"], r["size"]): r["packs"] for r in csv.DictReader(f)}
            self.assertEqual(stock[("soap", "")], "9")

    def test_sentences(self):
        self.receive("shampoo", "", 1)
        row = [r for r in self.low() if r["item"] == "shampoo"][0]
        self.assertEqual(row["sentence"], "Shampoo: 1 pack left, no recent use. Ask donors for shampoo.")
        lines = cli.render_low([row])
        self.assertEqual(lines[0], "LOW       " + row["sentence"])
        self.assertEqual(cli.render_low([]), ["Nothing is low."])


if __name__ == "__main__":
    unittest.main()

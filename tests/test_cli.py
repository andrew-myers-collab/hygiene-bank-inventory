import contextlib
import io
import os
import tempfile
import unittest

from hygiene import cli, core, demo
from helpers import CATALOG, LIMITS


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:  # argparse exits on a usage error
            code = e.code
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = ["--db", os.path.join(tmp, "t.db"), "--today", "2026-06-01"]
            self.assertEqual(run(*base, "init")[0], 0)
            self.assertEqual(run(*base, "receive", "diapers", "--size", "3", "--qty", "3")[0], 0)
            self.assertEqual(run(*base, "give", "H-0001", "diapers", "--size", "3", "--qty", "2")[0], 0)
            code, out, _ = run(*base, "give", "H-0001", "diapers", "--size", "3", "--qty", "1")
            self.assertEqual(code, 1)
            self.assertIn("HYG002", out)
            self.assertIn("Allowed: 0", out)
            code, out, _ = run(*base, "give", "H-0002", "diapers", "--size", "3", "--qty", "5")
            self.assertEqual(code, 1)  # only 1 in stock
            self.assertIn("Allowed: 1", out)
            self.assertEqual(run(*base, "receive", "gum", "--qty", "1")[0], 2)
            self.assertEqual(run(*base, "receive", "diapers", "--size", "9", "--qty", "1")[0], 2)
            self.assertEqual(run(*base, "give", "bad", "soap", "--qty", "1")[0], 2)
            self.assertEqual(run(*base, "receive", "soap", "--qty", "0")[0], 2)
            self.assertEqual(run(*base, "--today", "June", "stock")[0], 2)
            self.assertEqual(run(*base, "adjust", "soap", "--count", "4", "--reason", "recount")[0], 0)
            self.assertEqual(run(*base, "low-stock", "--weeks", "3")[0], 0)

    def test_demo(self):
        code, out, _ = run("demo")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "Hygiene bank, today Jun 01, 2026")
        self.assertEqual(lines[1], "OUT       Diapers size 1. Size 2 has plenty (12 weeks).")
        self.assertEqual(lines[2], "LOW       Diapers size 3: 6 packs left, about 1.4 weeks. Ask donors for size 3.")
        self.assertEqual(lines[3], "H-0007 cannot take wipes today: last visit May 25, next date Jun 08.")
        self.assertEqual(len(lines), 4)

    def test_demo_data_shape_and_stock_equals_moves(self):
        conn = core.connect(":memory:")
        results = demo.build(conn, CATALOG, LIMITS)
        count = lambda sql: conn.execute(sql).fetchone()[0]
        self.assertEqual(count("SELECT COUNT(*) FROM stock_moves WHERE kind!='give'"), 30)
        self.assertEqual(count("SELECT COUNT(*) FROM visits"), 25)
        self.assertEqual(count("SELECT COUNT(DISTINCT household) FROM visits"), 12)
        self.assertEqual(count("SELECT COUNT(*) FROM visits WHERE override=1"), 1)
        self.assertEqual([r.code for r in results if r.code], ["HYG001"])
        for item, size in CATALOG.keys():
            ins = count(f"SELECT COALESCE(SUM(delta),0) FROM stock_moves WHERE item='{item}' "
                        f"AND size='{size}' AND kind IN ('receive','adjust')")
            given = count(f"SELECT COALESCE(SUM(qty),0) FROM visits WHERE item='{item}' AND size='{size}'")
            self.assertEqual(core.stock(conn, item, size), ins - given, (item, size))

    def test_no_personal_fields_in_schema(self):
        conn = core.connect(":memory:")
        columns = set()
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            columns |= {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        banned = {"name", "first_name", "last_name", "age", "dob", "birthdate", "address",
                  "street", "city", "zip", "phone", "email", "children", "child_count"}
        self.assertEqual(columns & banned, set())
        self.assertEqual(columns, {"move_id", "ts", "item", "size", "delta", "kind", "ref",
                                   "visit_id", "household", "qty", "override", "note"})


if __name__ == "__main__":
    unittest.main()

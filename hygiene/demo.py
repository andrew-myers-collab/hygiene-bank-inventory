"""Demo: build a synthetic database and print the key lines."""
import tempfile
from datetime import date
from pathlib import Path

from . import core
from .cli import render_low

TODAY = date(2026, 6, 1)

# (date, item, size, qty): 29 receives. One adjust follows below, 30 moves in all.
RECEIVES = [
    ("2026-04-20", "diapers", "N", 6), ("2026-05-03", "diapers", "N", 4),
    ("2026-04-22", "diapers", "1", 3),
    ("2026-04-20", "diapers", "2", 10), ("2026-05-06", "diapers", "2", 6),
    ("2026-04-20", "diapers", "3", 12), ("2026-05-10", "diapers", "3", 6),
    ("2026-05-24", "diapers", "3", 5),
    ("2026-04-20", "diapers", "4", 12), ("2026-04-20", "diapers", "5", 20),
    ("2026-04-20", "diapers", "6", 15),
    ("2026-04-21", "pull-ups", "3T-4T", 10), ("2026-05-08", "pull-ups", "3T-4T", 10),
    ("2026-04-21", "pull-ups", "4T-5T", 15),
    ("2026-04-21", "pads", "regular", 15), ("2026-05-05", "pads", "regular", 10),
    ("2026-04-21", "pads", "overnight", 20),
    ("2026-04-22", "adult briefs", "S", 12), ("2026-04-22", "adult briefs", "M", 12),
    ("2026-04-22", "adult briefs", "L", 12), ("2026-04-22", "adult briefs", "XL", 12),
    ("2026-04-22", "wipes", "", 20), ("2026-05-12", "wipes", "", 20),
    ("2026-04-22", "soap", "", 20), ("2026-05-03", "soap", "", 10), ("2026-05-20", "soap", "", 10),
    ("2026-04-22", "toothpaste", "", 20), ("2026-05-14", "toothpaste", "", 10),
    ("2026-04-22", "shampoo", "", 30),
]
ADJUSTS = [("2026-05-25", "shampoo", "", 28, "shelf recount")]

# (date, household, item, size, qty, force note)
VISITS = [
    ("2026-04-22", "H-0012", "shampoo", "", 1, None),
    ("2026-04-28", "H-0008", "pads", "overnight", 1, None),
    ("2026-05-03", "H-0001", "pull-ups", "4T-5T", 1, None),
    ("2026-05-05", "H-0001", "diapers", "3", 2, None),
    ("2026-05-06", "H-0003", "soap", "", 2, None),
    ("2026-05-08", "H-0002", "diapers", "3", 2, None),
    ("2026-05-09", "H-0006", "pads", "regular", 2, None),
    ("2026-05-10", "H-0009", "diapers", "N", 2, None),
    ("2026-05-12", "H-0003", "diapers", "3", 2, None),
    ("2026-05-12", "H-0009", "diapers", "1", 2, None),
    ("2026-05-14", "H-0011", "diapers", "2", 2, None),
    ("2026-05-15", "H-0004", "diapers", "3", 2, None),
    ("2026-05-18", "H-0005", "pull-ups", "3T-4T", 2, None),
    ("2026-05-19", "H-0001", "diapers", "3", 2, None),
    ("2026-05-20", "H-0010", "diapers", "1", 2, None),  # cut by stock
    ("2026-05-20", "H-0011", "adult briefs", "M", 1, None),
    ("2026-05-22", "H-0005", "diapers", "3", 2, None),
    ("2026-05-24", "H-0010", "diapers", "N", 2, None),
    ("2026-05-25", "H-0007", "wipes", "", 2, None),
    ("2026-05-26", "H-0006", "diapers", "3", 2, None),
    ("2026-05-27", "H-0004", "soap", "", 2, None),
    ("2026-05-28", "H-0012", "diapers", "2", 2, None),
    ("2026-05-29", "H-0002", "diapers", "3", 2, None),
    ("2026-05-30", "H-0002", "toothpaste", "", 3, "coordinator approved extra"),
    ("2026-06-01", "H-0008", "diapers", "3", 1, None),
]


def build(conn, catalog, limits):
    """Load the synthetic history in date order. Return the give results."""
    events = [(d, 0, ("r", i, s, q)) for d, i, s, q in RECEIVES]
    events += [(d, 1, ("a", i, s, c, why)) for d, i, s, c, why in ADJUSTS]
    events += [(d, 2, ("g", h, i, s, q, n)) for d, h, i, s, q, n in VISITS]
    results = []
    for d, _, ev in sorted(events, key=lambda e: (e[0], e[1])):
        day = date.fromisoformat(d)
        if ev[0] == "r":
            core.receive(conn, catalog, day, ev[1], ev[2], ev[3], "donation drive")
        elif ev[0] == "a":
            core.adjust(conn, catalog, day, ev[1], ev[2], ev[3], ev[4])
        else:
            results.append(core.give(conn, catalog, limits, day, *ev[1:]))
    return results


def run_demo():
    catalog = core.Catalog.load()
    limits = core.load_limits(core.DATA_DIR / "limits.csv", catalog)
    with tempfile.TemporaryDirectory() as tmp:
        conn = core.connect(str(Path(tmp) / "demo.db"))
        build(conn, catalog, limits)
        print(f"Hygiene bank, today {core.fmt_date_year(TODAY)}")
        print("\n".join(render_low(core.low_stock(conn, catalog, limits, TODAY))))
        res = core.give(conn, catalog, limits, TODAY, "H-0007", "wipes", "", 1)
        if res.code == "HYG002":
            print(f"H-0007 cannot take wipes today: last visit {core.fmt_date(res.last_visit)}, "
                  f"next date {core.fmt_date(res.next_date)}.")
        conn.close()
    return 0

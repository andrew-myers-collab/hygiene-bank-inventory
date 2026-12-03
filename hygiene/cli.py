"""Command line for the hygiene bank tool."""
import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from . import core
from .core import HygieneError


def _date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a date; use YYYY-MM-DD")


def build_parser():
    p = argparse.ArgumentParser(prog="hygiene", description="Hygiene bank inventory.")
    p.add_argument("--db", default="hygiene.db", help="database file (default hygiene.db)")
    p.add_argument("--today", type=_date, default=None, help="date to use as today, YYYY-MM-DD")
    p.add_argument("--data", default=None, help="folder with catalog.json and limits.csv")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="create the database")
    sub.add_parser("catalog", help="print item types and sizes")
    sub.add_parser("demo", help="run the synthetic demo")
    r = sub.add_parser("receive", help="record a donation (qty in packs)")
    r.add_argument("item")
    r.add_argument("--size", default="")
    r.add_argument("--qty", required=True)
    r.add_argument("--source", default="")
    g = sub.add_parser("give", help="give items at a visit",
                       description="Give items at a visit. The tool applies the visit limits.\n"
                                   "A coordinator can use --force-note TEXT to go over a limit.",
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    g.add_argument("household")
    g.add_argument("item")
    g.add_argument("--size", default="")
    g.add_argument("--qty", required=True)
    g.add_argument("--force-note", default=None, help=argparse.SUPPRESS)
    a = sub.add_parser("adjust", help="set counted stock")
    a.add_argument("item")
    a.add_argument("--size", default="")
    a.add_argument("--count", required=True)
    a.add_argument("--reason", required=True)
    sub.add_parser("stock", help="print stock by item and size")
    lo = sub.add_parser("low-stock", help="print the low-stock report")
    lo.add_argument("--weeks", type=float, default=2.0)
    v = sub.add_parser("visits", help="list visits and overrides")
    v.add_argument("--since", type=_date, default=None)
    e = sub.add_parser("export", help="write CSV files")
    e.add_argument("--out", required=True)
    return p


def render_low(rows, detail=False):
    lines = []
    for r in rows:
        lines.append(f"{r['status']:<10}{r['sentence']}")
        if detail:
            cover = "no recent use" if r["cover"] == float("inf") else f"{r['cover']:.1f} weeks"
            lines.append(f"{'':<10}stock {r['stock']}, weekly use {r['weekly_use']:.2f}, cover {cover}")
    return lines or ["Nothing is low."]


def stock_table(conn, catalog):
    lines = [f"{'Item':<14}{'Size':<10}{'Packs':>6}"]
    lines += [f"{i:<14}{s or '-':<10}{n:>6}" for i, s, n in core.stock_rows(conn, catalog)]
    return lines


def visit_rows(conn, since=None):
    q = "SELECT visit_id,ts,household,item,size,qty,override,note FROM visits"
    args = ()
    if since:
        q += " WHERE ts>=?"
        args = (since.isoformat(),)
    return conn.execute(q + " ORDER BY ts, visit_id", args).fetchall()


def visits_report(conn, catalog, since=None):
    rows = visit_rows(conn, since)
    lines = [f"{'Date':<8}{'Household':<11}{'Item':<26}{'Packs':>5}"]
    for _, ts, hh, item, size, qty, ov, note in rows:
        d = core.fmt_date(date.fromisoformat(ts))
        lines.append(f"{d:<8}{hh:<11}{catalog.label(item, size):<26}{qty:>5}")
        if ov:
            lines.append(f"        OVERRIDE: {note}")
    lines.append(f"Visits: {len(rows)}. Overrides: {sum(1 for r in rows if r[6])}.")
    return lines


def export(conn, catalog, limits, today, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    low = core.low_stock(conn, catalog, limits, today)
    tables = {
        "stock.csv": (["item", "size", "packs"], core.stock_rows(conn, catalog)),
        "stock_moves.csv": (["move_id", "ts", "item", "size", "delta", "kind", "ref"],
                            conn.execute("SELECT * FROM stock_moves ORDER BY move_id").fetchall()),
        "visits.csv": (["visit_id", "ts", "household", "item", "size", "qty", "override", "note"],
                       visit_rows(conn)),
        "low_stock.csv": (["status", "item", "size", "stock", "weekly_use", "cover_weeks", "sentence"],
                          [(r["status"], r["item"], r["size"], r["stock"], r["weekly_use"],
                            "" if r["cover"] == float("inf") else round(r["cover"], 2), r["sentence"])
                           for r in low]),
    }
    for name, (head, rows) in tables.items():
        with open(out / name, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)
    return sorted(tables)


def run(args):
    if args.command == "demo":
        from .demo import run_demo
        return run_demo()
    data = Path(args.data) if args.data else core.DATA_DIR
    catalog = core.Catalog.load(data / "catalog.json")
    today = args.today or date.today()
    if args.command == "catalog":
        for item, sizes in catalog.items.items():
            print(f"{item}: {', '.join(sizes) if sizes else 'no sizes'}")
        return 0
    limits = core.load_limits(data / "limits.csv", catalog)
    conn = core.connect(args.db)
    try:
        return _dispatch(args, conn, catalog, limits, today)
    finally:
        conn.close()


def _dispatch(args, conn, catalog, limits, today):
    c = args.command
    if c == "init":
        print(f"Database ready: {args.db}")
    elif c == "receive":
        qty = core.receive(conn, catalog, today, args.item, args.size, args.qty, args.source)
        item, size = catalog.resolve(args.item, args.size)
        print(f"Received {qty} packs of {catalog.label(item, size).lower()}. "
              f"Stock is now {core.stock(conn, item, size)}.")
    elif c == "give":
        res = core.give(conn, catalog, limits, today, args.household, args.item, args.size,
                        args.qty, args.force_note)
        item, size = catalog.resolve(args.item, args.size)
        label = catalog.label(item, size).lower()
        if res.allowed:
            print(f"Gave {res.allowed} of {res.requested} packs of {label} to {args.household}."
                  + (" Override recorded." if res.override else ""))
        if res.code:
            print(f"{res.code} {res.message[0].upper()}{res.message[1:]}. Allowed: {res.allowed}.")
            return 1
    elif c == "adjust":
        diff = core.adjust(conn, catalog, today, args.item, args.size, args.count, args.reason)
        print(f"Stock set to {args.count} (change {diff:+d}).")
    elif c == "stock":
        print("\n".join(stock_table(conn, catalog)))
    elif c == "low-stock":
        print("\n".join(render_low(core.low_stock(conn, catalog, limits, today, args.weeks), True)))
    elif c == "visits":
        print("\n".join(visits_report(conn, catalog, args.since)))
    elif c == "export":
        names = export(conn, catalog, limits, today, args.out)
        print(f"Wrote {', '.join(names)} to {args.out}")
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except HygieneError as e:
        print(f"{e.code} {e.message[0].upper()}{e.message[1:]}", file=sys.stderr)
        return 2

"""Stock, visit limits, and low-stock math for a hygiene bank."""
import csv
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
HOUSEHOLD = re.compile(r"^H-\d{3,6}$")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WINDOW_DAYS = 28
PLENTY_WEEKS = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_moves(
  move_id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL, item TEXT NOT NULL, size TEXT NOT NULL,
  delta INTEGER NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS visits(
  visit_id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL, household TEXT NOT NULL, item TEXT NOT NULL,
  size TEXT NOT NULL, qty INTEGER NOT NULL,
  override INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
"""


class HygieneError(Exception):
    """An error with a stable code and a plain message."""

    def __init__(self, code, message):
        super().__init__(f"{code} {message}")
        self.code = code
        self.message = message


def fmt_date(d):
    return f"{MONTHS[d.month - 1]} {d.day:02d}"


def fmt_date_year(d):
    return f"{fmt_date(d)}, {d.year}"


class Catalog:
    """Item types and sizes, in catalog order."""

    def __init__(self, items):
        self.items = {i["name"]: list(i.get("sizes", [])) for i in items}

    @classmethod
    def load(cls, path=None):
        path = Path(path) if path else DATA_DIR / "catalog.json"
        return cls(json.loads(path.read_text(encoding="utf-8"))["items"])

    def keys(self):
        """All (item, size) pairs in catalog order. No-size items use size ''."""
        out = []
        for item, sizes in self.items.items():
            out += [(item, s) for s in sizes] if sizes else [(item, "")]
        return out

    def resolve(self, item, size=""):
        name = (item or "").strip().lower()
        if name not in self.items:
            raise HygieneError("HYG003", f"unknown item '{item}'. Valid items: "
                               + ", ".join(self.items))
        sizes = self.items[name]
        size = (size or "").strip()
        if not sizes:
            if size:
                raise HygieneError("HYG003", f"{name} has no sizes; leave out --size")
            return name, ""
        for s in sizes:
            if s.lower() == size.lower() and size:
                return name, s
        raise HygieneError("HYG003", f"unknown size '{size}' for {name}. Valid sizes: "
                           + ", ".join(sizes))

    def label(self, item, size):
        return f"{item.capitalize()} size {size}" if size else item.capitalize()


@dataclass(frozen=True)
class Limit:
    max_per_visit: int
    min_days_between: int
    min_stock_packs: int


LIMIT_COLUMNS = ["item", "size", "max_per_visit", "min_days_between", "min_stock_packs"]


def load_limits(path, catalog):
    """Read limits.csv. A bad file raises HYG006 with the line number."""
    limits = {}
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != LIMIT_COLUMNS:
            raise HygieneError("HYG006", "limits file header must be: " + ",".join(LIMIT_COLUMNS))
        for row in reader:
            line = reader.line_num
            try:
                key = catalog.resolve(row["item"], row["size"])
            except HygieneError as e:
                raise HygieneError("HYG006", f"limits file line {line}: {e.message}")
            nums = []
            for col in LIMIT_COLUMNS[2:]:
                v = (row[col] or "").strip()
                if not v.isdigit():
                    raise HygieneError("HYG006", f"limits file line {line}: {col} must be a whole number")
                nums.append(int(v))
            if nums[0] < 1:
                raise HygieneError("HYG006", f"limits file line {line}: max_per_visit must be 1 or more")
            if key in limits:
                raise HygieneError("HYG006", f"limits file line {line}: duplicate row for {key[0]} {key[1]}".strip())
            limits[key] = Limit(*nums)
    return limits


def connect(path):
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def parse_qty(value):
    text = str(value).strip()
    if not text.isdigit() or int(text) < 1:
        raise HygieneError("HYG005", "quantity must be a whole number greater than 0")
    return int(text)


def stock(conn, item, size):
    row = conn.execute("SELECT COALESCE(SUM(delta), 0) FROM stock_moves WHERE item=? AND size=?",
                       (item, size)).fetchone()
    return row[0]


def _move(conn, today, item, size, delta, kind, ref=""):
    conn.execute("INSERT INTO stock_moves(ts,item,size,delta,kind,ref) VALUES(?,?,?,?,?,?)",
                 (today.isoformat(), item, size, delta, kind, ref))


def receive(conn, catalog, today, item, size, qty, source=""):
    item, size = catalog.resolve(item, size)
    qty = parse_qty(qty)
    _move(conn, today, item, size, qty, "receive", source or "")
    conn.commit()
    return qty


def adjust(conn, catalog, today, item, size, count, reason):
    """Set counted stock. Write the difference as an adjust move."""
    item, size = catalog.resolve(item, size)
    if not str(count).strip().isdigit():
        raise HygieneError("HYG005", "count must be a whole number, 0 or more")
    if not (reason or "").strip():
        raise HygieneError("HYG008", "a reason is required for an adjustment")
    diff = int(count) - stock(conn, item, size)
    if diff:
        _move(conn, today, item, size, diff, "adjust", reason.strip())
        conn.commit()
    return diff


@dataclass
class GiveResult:
    requested: int
    allowed: int
    code: str = ""
    message: str = ""
    last_visit: date = None
    next_date: date = None
    override: bool = False


def give(conn, catalog, limits, today, household, item, size, qty, force_note=None):
    """Apply the visit limits and record the gift. Return a GiveResult."""
    if not HOUSEHOLD.match(household or ""):
        raise HygieneError("HYG004", "household code must look like H-0042 (H- and 3 to 6 digits)")
    item, size = catalog.resolve(item, size)
    qty = parse_qty(qty)
    have = stock(conn, item, size)
    lim = limits.get((item, size))
    res = GiveResult(requested=qty, allowed=0)
    if force_note is not None and not force_note.strip():
        raise HygieneError("HYG005", "the override note cannot be empty")
    if force_note:
        res.allowed, res.override = min(qty, have), True
    else:
        last = conn.execute("SELECT MAX(ts) FROM visits WHERE household=? AND item=? AND size=? AND ts<=?",
                            (household, item, size, today.isoformat())).fetchone()[0]
        if lim and last:
            last_d = date.fromisoformat(last)
            if (today - last_d).days < lim.min_days_between:
                res.last_visit = last_d
                res.next_date = last_d + timedelta(days=lim.min_days_between)
                res.code = "HYG002"
                res.message = (f"this household received this item on {fmt_date(last_d)}; "
                               f"the next date is {fmt_date(res.next_date)}")
                return res
        cap = min(qty, lim.max_per_visit) if lim else qty
        res.allowed = min(cap, have)
        if res.allowed < qty:
            if have < cap:
                res.code = "HYG001"
                res.message = (f"only {have} in stock" if have else "none in stock")
            else:
                res.code = "HYG007"
                res.message = f"the limit is {lim.max_per_visit} per visit"
    if res.override and res.allowed < qty:
        res.code, res.message = "HYG001", (f"only {have} in stock" if have else "none in stock")
    if res.allowed > 0:
        cur = conn.execute("INSERT INTO visits(ts,household,item,size,qty,override,note) VALUES(?,?,?,?,?,?,?)",
                           (today.isoformat(), household, item, size, res.allowed,
                            int(res.override), (force_note or "").strip()))
        _move(conn, today, item, size, -res.allowed, "give", f"visit {cur.lastrowid}")
        conn.commit()
    return res


def weekly_use(conn, item, size, today):
    """Packs given in the last 28 days up to and including today, divided by 4."""
    start = (today - timedelta(days=WINDOW_DAYS - 1)).isoformat()
    row = conn.execute("SELECT COALESCE(SUM(-delta), 0) FROM stock_moves WHERE kind='give' "
                       "AND item=? AND size=? AND ts>=? AND ts<=?",
                       (item, size, start, today.isoformat())).fetchone()
    return row[0] / 4


def cover_weeks(have, weekly):
    return have / weekly if weekly > 0 else math.inf


def stock_rows(conn, catalog):
    return [(i, s, stock(conn, i, s)) for i, s in catalog.keys()]


def low_stock(conn, catalog, limits, today, weeks=2.0):
    """Return low items: OUT first, then cover ascending (no recent use last)."""
    info = {}
    for key in catalog.keys():
        have = stock(conn, *key)
        use = weekly_use(conn, *key, today)
        info[key] = (have, use, cover_weeks(have, use))
    order = {k: n for n, k in enumerate(catalog.keys())}
    rows = []
    for key, (have, use, cover) in info.items():
        lim = limits.get(key)
        if not (have < (lim.min_stock_packs if lim else 0) or cover < weeks):
            continue
        item, size = key
        status = "OUT" if have == 0 else "LOW"
        rows.append({"item": item, "size": size, "stock": have, "weekly_use": use,
                     "cover": cover, "status": status,
                     "sentence": _sentence(catalog, key, status, info, weeks)})
    rows.sort(key=lambda r: (r["status"] != "OUT", r["cover"], order[(r["item"], r["size"])]))
    return rows


def _sentence(catalog, key, status, info, weeks):
    item, size = key
    label = catalog.label(item, size)
    if status == "OUT":
        text = f"{label}."
        sizes = catalog.items[item]
        if size:
            n = sizes.index(size)
            hints = []
            for m in (n - 1, n + 1):
                if 0 <= m < len(sizes):
                    cov = info[(item, sizes[m])][2]
                    if info[(item, sizes[m])][0] > 0 and cov > PLENTY_WEEKS:
                        shown = "no recent use" if math.isinf(cov) else f"{cov:.0f} weeks"
                        hints.append(f"Size {sizes[m]} has plenty ({shown}).")
            text = " ".join([text] + hints)
        return text
    have, _, cover = info[key]
    unit = "pack" if have == 1 else "packs"
    when = "no recent use" if math.isinf(cover) else f"about {cover:.1f} weeks"
    ask = f"size {size}" if size else item
    return f"{label}: {have} {unit} left, {when}. Ask donors for {ask}."

# hygiene-bank-inventory

[![ci](https://github.com/andrew-myers-collab/hygiene-bank-inventory/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/hygiene-bank-inventory/actions/workflows/ci.yml)

A hygiene bank gives out diapers and personal care items. It often runs out of one size while another size sits on the shelf. This tool keeps stock by item and size, applies the visit limits, and prints a low-stock report that says what to ask donors for. Volunteers at the distribution table can use it without technical help. It uses only the Python standard library (`sqlite3`).

## Quick start

Needs Python 3.12 or newer. No install step.

```
python -m hygiene demo                       # build synthetic data and print the key lines
python -m hygiene receive diapers --size 3 --qty 4
python -m hygiene give H-0042 diapers --size 3 --qty 2
python -m hygiene low-stock
python -m unittest discover -s tests -v      # run the tests
```

Global options go before the command: `--db FILE` (default `hygiene.db`), `--today YYYY-MM-DD`, `--data DIR` (folder with `catalog.json` and `limits.csv`).
Other commands: `init`, `catalog`, `adjust ITEM [--size S] --count N --reason TEXT`, `stock`, `visits [--since DATE]`, `export --out DIR`.

Exit codes: 0 ok; 1 a limit blocked or reduced the gift (the output says the allowed quantity); 2 usage error or unknown item.

## Sample output

Output of `python -m hygiene demo`:

```
Hygiene bank, today Jun 01, 2026
OUT       Diapers size 1. Size 2 has plenty (12 weeks).
LOW       Diapers size 3: 6 packs left, about 1.4 weeks. Ask donors for size 3.
H-0007 cannot take wipes today: last visit May 25, next date Jun 08.
```

Output of `give` inside the window (`--today 2026-06-08`, household visited on Jun 01):

```
HYG002 This household received this item on Jun 01; the next date is Jun 15. Allowed: 0.
```

## Visit limits

Each row of `limits.csv` sets, for one item and size: the most packs per visit, the days a household must wait, and the stock level below which the item counts as low.

- `allowed = min(requested, max_per_visit, stock)`.
- `days_between = today - last_visit_date` for the same household, item, and size. Exactly `min_days_between` days is allowed.
- Example with 14 days: a household that took diapers size 3 on May 19 is refused on Jun 01 (13 days, `HYG002`, next date Jun 02) and allowed on Jun 02 (14 days).
- The limit is per item and size. Diapers size 4 is a separate limit from size 3. Items with no size use an empty size.
- A coordinator can use `--force-note TEXT` to go over a limit. The note is stored with `override=1`, and the `visits` report lists every override. The tool never gives more than the stock.

The limits are local policy. Each hygiene bank sets them in `limits.csv`; no standard defines them. The code has no limit values in it. An item and size with no row in `limits.csv` has no limit.

## Low-stock math

- `weekly_use` = packs given in the last 28 days (today and the 27 days before it) divided by 4.
- `cover` = `stock / weekly_use`, in weeks. With no use, cover is infinite and the report says "no recent use".
- An item is low when `stock < min_stock_packs` or `cover < W` (default 2; change with `--weeks W`).
- Stock 0 on a low item prints as `OUT` and goes first. The rest go by cover, smallest first, with "no recent use" last.
- When a size is OUT and the next size up or down has stock and more than 8 weeks of cover, the line adds `Size 2 has plenty (12 weeks).`

## Files

- `hygiene/data/catalog.json`: item types, sizes, unit. Edit it to add items.
- `hygiene/data/limits.csv`: `item,size,max_per_visit,min_days_between,min_stock_packs`. A bad file stops the tool with code `HYG006` and the line number.
- Database tables: `stock_moves(move_id, ts, item, size, delta, kind, ref)` with kind `receive`, `give`, or `adjust`; `visits(visit_id, ts, household, item, size, qty, override, note)`. Stock is the sum of `delta`.

Message codes: `HYG001` gift cut by stock or none in stock; `HYG002` household inside the wait window; `HYG003` unknown item or size; `HYG004` bad household code (`H-` and 3 to 6 digits); `HYG005` bad quantity; `HYG006` bad limits file; `HYG007` gift cut by the per-visit limit; `HYG008` adjust without a reason.

## Privacy

The tool stores no name, age, address, or number of children. A household code such as `H-0042` is the only link. The tool does not decide who is eligible. A test checks that the schema has no personal columns.

## Design notes

- One SQLite file, no server, no network, no library.
- Stock is never stored; it is always the sum of moves, so it cannot drift from the history.
- Core logic (`hygiene/core.py`) is separate from the command line, so tests call it directly.
- Dates are stored as `YYYY-MM-DD`. `--today` makes every report repeatable.

## Limits

- Expiry tracking, purchasing, eligibility checks, and any web page are out of scope.
- A day is the smallest time unit; there is no time of day.
- The wait window looks at the household's last visit for the same item and size only.
- One unit per item (pack). The demo has 30 receive and adjust moves; the 25 visits add 25 give moves.

All data is synthetic. Household codes, counts, and dates in the demo are made up.

## License

MIT, see `LICENSE`.

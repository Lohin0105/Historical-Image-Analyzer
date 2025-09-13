import os
import sqlite3
import argparse
from textwrap import shorten


def detect_default_order_column(columns):
    """Pick a sensible default order column."""
    names = [c["name"].lower() for c in columns]
    # Prefer timestamp-like columns
    for cand in ("created_at", "updated_at", "timestamp", "created", "date", "datetime"):
        if cand in names:
            return names.index(cand), "DESC"
    # Prefer id
    for cand in ("id", "message_id", "upload_id", "session_id"):
        if cand in names:
            return names.index(cand), "DESC"
    # Fallback to ROWID
    return None, "DESC"


def render_table(rows, headers, max_width=42):
    """Render rows as a neat ASCII table without external deps."""
    # Prepare string rows with truncation
    str_rows = []
    for r in rows:
        str_rows.append([
            shorten("" if v is None else str(v), width=max_width, placeholder="…")
            for v in r
        ])

    # Compute column widths
    widths = [len(h) for h in headers]
    for row in str_rows:
        for i, cell in enumerate(row):
            widths[i] = min(max(widths[i], len(cell)), max_width)

    def fmt_row(parts):
        return "| " + " | ".join(part.ljust(widths[i]) for i, part in enumerate(parts)) + " |"

    sep = "+-" + "+-".join("-" * w for w in widths) + "-+"

    lines = [sep, fmt_row(headers), sep]
    for row in str_rows:
        lines.append(fmt_row(row))
    lines.append(sep)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Neat SQLite inspector for app.db")
    default_db = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app.db')
    parser.add_argument('--db', default=default_db, help='Path to SQLite database (default: %(default)s)')
    parser.add_argument('--table', '-t', help='Only inspect this table (exact name)')
    parser.add_argument('--limit', '-n', type=int, default=10, help='Row sample limit per table (default: %(default)s)')
    parser.add_argument('--order', '-o', help='ORDER BY clause, e.g. "created_at DESC"; overrides defaults')
    args = parser.parse_args()

    db_path = args.db
    if not os.path.exists(db_path):
        print(f"Database not found at: {db_path}")
        raise SystemExit(1)

    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    print(f"Inspecting DB: {db_path}\n")

    # List tables (exclude sqlite internals)
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    tables = [r[0] for r in cur.fetchall()]
    if not tables:
        print("No user tables found.")
        return

    print("Tables (user-defined):")
    for t in tables:
        print(f"- {t}")
    print()

    # Optionally filter to one table
    if args.table:
        if args.table not in tables:
            print(f"Table '{args.table}' not found. Available: {', '.join(tables)}")
            return
        tables = [args.table]

    # Show schema and counts with neat samples
    for t in tables:
        print(f"=== Table: {t} ===")
        cur.execute(f"PRAGMA table_info({t})")
        cols = cur.fetchall()
        if not cols:
            print("(No columns)\n")
            continue

        col_defs = [f"{c['name']} ({c['type']}){' PK' if c['pk'] else ''}" for c in cols]
        print("Columns:")
        for d in col_defs:
            print(f"  - {d}")

        cur.execute(f"SELECT COUNT(*) AS c FROM {t}")
        total = cur.fetchone()[0]
        print(f"Row count: {total}")

        # Determine ORDER BY
        order_clause = None
        if args.order:
            order_clause = args.order
        else:
            idx, direction = detect_default_order_column(cols)
            if idx is not None:
                order_clause = f"{cols[idx]['name']} {direction}"
            else:
                order_clause = "ROWID DESC"

        # Fetch sample
        try:
            cur.execute(f"SELECT * FROM {t} ORDER BY {order_clause} LIMIT ?", (args.limit,))
        except sqlite3.OperationalError:
            # Fallback if the chosen column does not exist
            cur.execute(f"SELECT * FROM {t} ORDER BY ROWID DESC LIMIT ?", (args.limit,))
        rows = cur.fetchall()

        if rows:
            headers = list(rows[0].keys())
            values = [[r[h] for h in headers] for r in rows]
            print("Recent rows (ordered by", order_clause + "):")
            print(render_table(values, headers))
        else:
            print("No rows.")
        print()

    con.close()
    print("Done.")


if __name__ == '__main__':
    main()

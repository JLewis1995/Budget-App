"""SQLite storage for the budget app. Uses Python's built-in sqlite3, so no database server is needed."""
import colorsys
import contextlib
import hashlib
import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.environ.get("BUDGET_DB", Path(__file__).resolve().parent / "budget.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS line (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section TEXT NOT NULL,            -- income | deduction | employer_contrib | bill | card | mandatory | discretionary
    name TEXT NOT NULL,
    amount REAL NOT NULL DEFAULT 0,   -- amount per occurrence (for % of gross lines: the percent)
    per_year REAL NOT NULL DEFAULT 12,-- occurrences per year (24 paycheck, 12 monthly, 1 yearly, -1 = % of gross)
    category TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    summary_key TEXT NOT NULL DEFAULT '',  -- which Snapshot row a bill feeds
    account TEXT NOT NULL DEFAULT '',
    gross REAL,                       -- info only, income lines
    tax_type TEXT NOT NULL DEFAULT '', -- deductions: pre_tax | post_tax | tax. Blank counts as post_tax.
    parent_id INTEGER                 -- bills: the parent line this is a sub-line of. NULL = top-level.
);
CREATE TABLE IF NOT EXISTS want (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    price REAL,                       -- NULL = not priced yet
    link TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS want_table (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,        -- matches want.category
    sort INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS debt (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- loan | asset
    name TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    rate TEXT NOT NULL DEFAULT '',
    balance REAL NOT NULL DEFAULT 0,
    min_payment REAL,
    sort INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS setting (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL               -- e.g. password_hash, set from the Settings page
);
CREATE TABLE IF NOT EXISTS category (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL               -- hex, e.g. #d97706
);
"""


@contextlib.contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def default_color(name):
    """A stable starting color for a category, derived from its name."""
    hue = (int(hashlib.md5(name.encode("utf-8")).hexdigest()[:6], 16) % 360) / 360
    r, g, b = colorsys.hls_to_rgb(hue, 0.5, 0.6)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def sync_categories(c):
    """Make sure every category used by an item exists in the category table."""
    for row in c.execute("SELECT DISTINCT category FROM line WHERE category <> ''").fetchall():
        c.execute(
            "INSERT OR IGNORE INTO category (name, color) VALUES (?, ?)",
            (row["category"], default_color(row["category"])),
        )


def init_db():
    """Create tables if they are missing. Only creates; it never rewrites existing data."""
    with db() as c:
        c.executescript(SCHEMA)
        # Databases made before sub-lines existed get the column added. Existing rows are not changed.
        cols = {row[1] for row in c.execute("PRAGMA table_info(line)")}
        if "parent_id" not in cols:
            c.execute("ALTER TABLE line ADD COLUMN parent_id INTEGER")
        # Wants used to have a status column. Its text moves into the note, then the column is dropped.
        want_cols = {row[1] for row in c.execute("PRAGMA table_info(want)")}
        if "status" in want_cols:
            for r in c.execute("SELECT id, status, note FROM want WHERE TRIM(status) <> ''").fetchall():
                text = f"Status: {r['status'].strip()}"
                if r["note"].strip():
                    text += f". {r['note'].strip()}"
                c.execute("UPDATE want SET note=? WHERE id=?", (text, r["id"]))
            c.execute("ALTER TABLE want DROP COLUMN status")
        sync_categories(c)

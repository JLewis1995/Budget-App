"""Fills a new budget database with made-up sample data, for screenshots and demos.

Usage, from the project folder:
  macOS / Linux:   BUDGET_DB=demo.db python3 demo/seed_demo.py
  Windows:         $env:BUDGET_DB="demo.db"; python demo\\seed_demo.py

Then start the app with the same BUDGET_DB. The script refuses to add to a database
that already has items, so sample data can never mix into real data. Every name and
amount here is invented.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if not os.environ.get("BUDGET_DB"):
    sys.exit("Set BUDGET_DB to the file to create, for example demo.db")

import db as store  # noqa: E402  (db.py reads BUDGET_DB when it is imported)


def line(c, section, name, amount, per_year=12, category="", note="", summary_key="",
         tax_type="", gross=None, parent_id=None):
    sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM line").fetchone()[0]
    cur = c.execute(
        "INSERT INTO line (section, name, amount, per_year, category, note, sort, summary_key, tax_type, gross, parent_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (section, name, amount, per_year, category, note, sort, summary_key, tax_type, gross, parent_id),
    )
    return cur.lastrowid


def main():
    store.init_db()
    with store.db() as c:
        if c.execute("SELECT COUNT(*) FROM line").fetchone()[0]:
            sys.exit(f"{os.environ['BUDGET_DB']} already has items. Choose a new file name.")

        # Income and paycheck deductions (amounts per paycheck, 24 a year)
        line(c, "income", "Paycheck", 2400, 24, gross=96000)
        line(c, "deduction", "Federal tax", 350, 24, tax_type="tax")
        line(c, "deduction", "State tax", 120, 24, tax_type="tax")
        line(c, "deduction", "Health insurance", 180, 24, tax_type="pre_tax")
        line(c, "deduction", "401k deposit", 6, -1, tax_type="pre_tax")  # 6 percent of gross
        line(c, "employer_contrib", "Employer match", 2000, 1)

        # Monthly bills, with a Mortgage group that has sub-lines
        mortgage = line(c, "bill", "Mortgage", 0, 12, category="Home")
        line(c, "bill", "Principal and interest", 1450, 12, category="Home", parent_id=mortgage)
        line(c, "bill", "Home insurance", 1200, 1, category="Home", note="Yearly, Jan", parent_id=mortgage)
        line(c, "bill", "Property taxes", 1800, 2, category="Home", note="Semi-yearly, Jan & Jul", parent_id=mortgage)
        line(c, "bill", "Repairs buffer", 100, 12, category="Home", parent_id=mortgage)
        line(c, "bill", "Car loan", 480, 12, category="Transport", summary_key="car")
        line(c, "bill", "Student loan", 220, 12, category="Other", summary_key="student")
        line(c, "bill", "Electricity", 120, 12, category="Utilities")
        line(c, "bill", "Internet", 75, 12, category="Utilities")
        line(c, "bill", "Phone", 60, 12, category="Utilities")
        line(c, "bill", "Streaming", 25, 12, category="Entertainment")
        line(c, "bill", "Gym", 40, 12, category="Health")
        line(c, "bill", "Holiday gifts", 600, 1, category="Gifts", note="Yearly, Dec")
        line(c, "bill", "Car insurance", 900, 2, category="Transport", note="Semi-yearly, Mar & Sep")
        line(c, "bill", "Other savings", 300, 12, category="Savings", summary_key="other_savings")

        # Credit card charges
        line(c, "card", "Groceries", 420, 12, category="Food", note="Sample card")
        line(c, "card", "Dining out", 180, 12, category="Food", note="Sample card")
        line(c, "card", "Fuel", 150, 12, category="Transport", note="Sample card")

        # Mandatory and discretionary savings (yearly amounts or per month, as set)
        line(c, "mandatory", "Emergency fund", 200, 12, category="Savings")
        line(c, "discretionary", "Vacation fund", 150, 12, category="Savings")
        line(c, "discretionary", "Gadgets", 40, 12, category="Shopping")

        # Wish lists
        for table in ["Home", "Travel"]:
            c.execute("INSERT OR IGNORE INTO want_table (name, sort) VALUES (?, (SELECT COALESCE(MAX(sort),0)+1 FROM want_table))", (table,))
        wants = [
            ("Home", "New couch", 900, "", "Shortlist", "Grey, three seats"),
            ("Home", "Garden shed", 1500, "", "Later", ""),
            ("Travel", "Coastal weekend", 650, "", "Planning", "Off season"),
            ("Travel", "Mountain cabin", None, "", "Idea", "Not priced yet"),
        ]
        for i, (cat, name, price, link, status, note) in enumerate(wants, start=1):
            # Status is kept in the note, as the app does now that the status column is gone.
            text = f"Status: {status}" + (f". {note}" if note else "")
            c.execute(
                "INSERT INTO want (category, name, price, link, note, sort) VALUES (?,?,?,?,?,?)",
                (cat, name, price, link, text, i),
            )

        # Debts and assets
        debts = [
            ("loan", "Mortgage", "Sample bank", "6.1%", 320000, 1450, 1),
            ("asset", "Savings account", "Sample bank", "", 15000, None, 2),
            ("asset", "Car", "", "", 18000, None, 3),
        ]
        for kind, name, location, rate, balance, min_payment, sort in debts:
            c.execute(
                "INSERT INTO debt (kind, name, location, rate, balance, min_payment, sort) VALUES (?,?,?,?,?,?,?)",
                (kind, name, location, rate, balance, min_payment, sort),
            )

        store.sync_categories(c)

    print(f"Sample data written to {os.environ['BUDGET_DB']}.")
    print("Start the app with the same BUDGET_DB and your own BUDGET_PASSWORD and BUDGET_SECRET.")


if __name__ == "__main__":
    main()

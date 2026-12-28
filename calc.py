"""Budget math. Every total is derived from line items; nothing is copied from the sheet's formulas."""
import re
from collections import OrderedDict

PERIODS_PER_YEAR = 24  # semi-monthly paychecks, as the sheet uses
SECTION_ORDER = ["income", "deduction", "employer_contrib", "bill", "card", "mandatory", "discretionary"]
SECTION_LABELS = {
    "income": "Income",
    "deduction": "Paycheck deductions and taxes (pre-tax, tax, or post-tax)",
    "employer_contrib": "Employer contributions (non-cash: not spendable, counts toward savings)",
    "bill": "Monthly bills",
    "card": "Credit card charges (feeds the card line in bills)",
    "mandatory": "Mandatory savings (yearly amounts)",
    "discretionary": "Discretionary Savings (total of these items)",
}
EXPENSE_SECTIONS = ("bill", "card", "mandatory", "discretionary")
MORTGAGE_NAME = "Mortgage"  # a bill with this name, once it has sub-lines, feeds the Mortgage row
# Category names whose items are shown on the Items page but left out of every total
# (for example, planned expenses you have not paid yet). Empty by default.
NOT_COUNTED = set()
TAX_TYPES = ("pre_tax", "post_tax", "tax")
TAX_TYPE_LABELS = [("", "Post-tax (default)"), ("pre_tax", "Pre-tax"), ("tax", "Tax"), ("post_tax", "Post-tax")]
PCT = -1  # frequency marker: the amount is a percent of yearly gross, applied each paycheck
FREQUENCIES = [(24, "Semi-monthly (x24)"), (12, "Monthly"), (4, "Quarterly"), (2, "Semi-yearly"), (1, "Yearly"),
               (PCT, "% of gross (per paycheck)")]


def triple(yearly):
    """Return the same amount expressed per pay period, per month and per year."""
    return {"yearly": yearly, "monthly": yearly / 12, "pay": yearly / PERIODS_PER_YEAR}


def _enriched_lines(c):
    gross_y = sum((r["gross"] or 0) for r in c.execute("SELECT gross FROM line WHERE section='income'"))
    rows = [dict(r) for r in c.execute("SELECT * FROM line ORDER BY sort, id")]
    parent_ids = {d["parent_id"] for d in rows if d["parent_id"]}
    for d in rows:
        if d["per_year"] == PCT:
            d["yearly"] = gross_y * d["amount"] / 100  # percent of yearly gross
        else:
            d["yearly"] = d["amount"] * d["per_year"]
        d["is_parent"] = d["id"] in parent_ids
    # A parent's amount is the sum of its sub-lines. It is shown, but never counted on its own.
    for d in rows:
        if d["is_parent"]:
            d["yearly"] = sum(k["yearly"] for k in rows if k["parent_id"] == d["id"])
    for d in rows:
        d["monthly"] = d["yearly"] / 12
        d["pay"] = d["yearly"] / PERIODS_PER_YEAR
        # Items in a NOT_COUNTED category are shown on the Items page but never added to any total.
        d["counted"] = d["category"] not in NOT_COUNTED and not d["is_parent"]
    return rows


def snapshot(c):
    lines = _enriched_lines(c)
    sections = OrderedDict((k, [r for r in lines if r["section"] == k]) for k in SECTION_ORDER)
    tot = {k: sum(r["yearly"] for r in v if r["counted"]) for k, v in sections.items()}
    # Discretionary Savings is always the total of its items.
    target = tot["discretionary"]

    bills = tot["bill"] + tot["card"]
    remaining = tot["income"] - bills - tot["mandatory"] - target

    # Top table: same rows and order as the sheet's Cash Bills table.
    # Sub-lines of the Mortgage parent feed the Mortgage row.
    mortgage_parents = {r["id"] for r in lines if r["is_parent"] and r["name"] == MORTGAGE_NAME}
    mortgage_kids = {r["id"] for r in sections["bill"] if r["parent_id"] in mortgage_parents}

    def keyed(key):
        if key == "mortgage":
            return [r for r in sections["bill"] if r["id"] in mortgage_kids]
        return [r for r in sections["bill"] if r["summary_key"] == key]

    def first(items, field):
        return next((r[field] for r in items if r[field]), "")

    summary = []

    def add_row(label, yearly, account="", category=""):
        summary.append({"label": label, **triple(yearly), "account": account, "category": category})

    # One row per summary_key used by a bill. Keys with no bills are left out.
    for label, key in [("Mortgage", "mortgage"), ("Car Payment", "car"), ("Student Loans", "student"),
                       ("Other Savings", "other_savings")]:
        items = keyed(key)
        if items:
            add_row(label, sum(r["yearly"] for r in items if r["counted"]), first(items, "account"), first(items, "category"))
    # Credit card goes after Mortgage when there is one, otherwise at the top.
    card_lines = sections["card"]
    card_row = {"label": "Credit Card", **triple(tot["card"]), "account": first(card_lines, "account"), "category": ""}
    summary.insert(1 if summary and summary[0]["label"] == "Mortgage" else 0, card_row)
    unkeyed = [r for r in sections["bill"] if not r["summary_key"] and not r["is_parent"]
               and r["id"] not in mortgage_kids]
    if unkeyed:
        add_row("Other bills", sum(r["yearly"] for r in unkeyed if r["counted"]), "", "")
    add_row("Discretionary Savings", target)
    add_row("Mandatory Savings", tot["mandatory"])
    summary_total = sum(r["yearly"] for r in summary)

    # Gross to net: needs the gross entered on at least one income line (info only, not used above).
    walk = None
    gross_lines = [r for r in sections["income"] if r["gross"] is not None]
    if gross_lines:
        gross_y = sum(r["gross"] for r in gross_lines)  # entered as a yearly figure
        pay_deds = [r for r in sections["deduction"] if r["summary_key"] != "employer"]

        def kind(r):
            return r["tax_type"] or "post_tax"

        pre = sum(r["yearly"] for r in pay_deds if kind(r) == "pre_tax")
        taxes = sum(r["yearly"] for r in pay_deds if kind(r) == "tax")
        post = sum(r["yearly"] for r in pay_deds if kind(r) == "post_tax")
        employer = sum(r["yearly"] for r in sections["employer_contrib"] if r["counted"])
        other_sav = sum(r["yearly"] for r in sections["bill"] if r["summary_key"] == "other_savings" and r["counted"])
        net_y = tot["income"]
        difference = gross_y - pre - taxes - post - net_y

        rows = [("Gross pay", triple(gross_y), "bold")]
        for kind_key, prefix in [("pre_tax", "Pre-tax"), ("tax", "Tax"), ("post_tax", "Post-tax")]:
            for r in pay_deds:
                if kind(r) == kind_key:
                    rows.append((f"{prefix}: {r['name']}", triple(r["yearly"]), "less"))
        rows.append(("Unexplained difference (taxes not itemized)", triple(difference), "less"))
        rows.append(("Net pay", triple(net_y), "bold"))

        savings_y = pre + post + employer + tot["mandatory"] + target + other_sav
        walk = {
            "rows": rows,
            "employer": triple(employer),
            "savings": triple(savings_y),
            "rate": (savings_y / gross_y * 100) if gross_y else 0,
        }

    return {
        "walk": walk,
        "summary": summary,
        "summary_total": triple(summary_total),
        "net_pay": triple(tot["income"]),
        "left_over": triple(tot["income"] - summary_total),
        "sections": sections,
        "lines": lines,
        "totals": {k: triple(v) for k, v in tot.items()},
        "bills": triple(bills),
        "card": triple(tot["card"]),
        "remaining": triple(remaining),
    }


def category_rollup(c):
    lines = [r for r in _enriched_lines(c) if r["section"] in EXPENSE_SECTIONS and r["counted"]]
    total = sum(r["yearly"] for r in lines)
    groups = {}
    for r in lines:
        g = groups.setdefault(r["category"] or "(none)", {"name": r["category"] or "(none)", "yearly": 0.0})
        g["yearly"] += r["yearly"]
    # Every category in the category list appears, even with no spending yet.
    for row in c.execute("SELECT name FROM category"):
        groups.setdefault(row["name"], {"name": row["name"], "yearly": 0.0})
    out = []
    for g in sorted(groups.values(), key=lambda g: -g["yearly"]):
        t = triple(g["yearly"])
        t["name"] = g["name"]
        t["counted"] = g["name"] not in NOT_COUNTED
        t["share"] = (g["yearly"] / total * 100) if total else 0
        out.append(t)
    return {"rows": out, "total": triple(total)}


def category_lines(c, name):
    key = name if name != "(none)" else ""
    lines = [r for r in _enriched_lines(c)
             if r["section"] in EXPENSE_SECTIONS and r["category"] == key and not r["is_parent"]]
    return lines, triple(sum(r["yearly"] for r in lines))


# ---------- Upcoming yearly and semi-yearly items ----------

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_MONTH_RE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.IGNORECASE)


def due_months(note):
    """Month numbers (1-12) named in an item's note, e.g. 'Semi-yearly, Sept & Mar' -> [3, 9]."""
    found = {MONTH_NAMES.index(m.group(1)[:3].capitalize()) + 1 for m in _MONTH_RE.finditer(note or "")}
    return sorted(found)


def upcoming(lines, today, months_ahead=2):
    """Yearly or semi-yearly items due this month or in the next months_ahead months.

    Only items whose note names a month are listed. Amounts are the stored yearly amounts.
    """
    window = [((today.month - 1 + i) % 12) + 1 for i in range(months_ahead + 1)]
    out = []
    for r in lines:
        if r["section"] not in EXPENSE_SECTIONS or not r["counted"] or r["per_year"] not in (1, 2):
            continue
        months = due_months(r["note"])
        hits = [m for m in months if m in window]
        if not hits:
            continue
        first = min(hits, key=window.index)
        out.append({
            "name": r["name"],
            "section": r["section"],
            "yearly": r["amount"] * r["per_year"],
            "due": MONTH_NAMES[first - 1],
            "months": ", ".join(MONTH_NAMES[m - 1] for m in months),
            "index": window.index(first),
        })
    out.sort(key=lambda x: x["index"])
    return out

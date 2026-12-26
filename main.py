import os
import sqlite3
from collections import OrderedDict
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

import calc
import auth
from db import DB_PATH, db, default_color, init_db

BASE = Path(__file__).resolve().parent
if not os.environ.get("BUDGET_PASSWORD"):
    raise RuntimeError("Set the BUDGET_PASSWORD environment variable before starting the app.")
if not os.environ.get("BUDGET_SECRET"):
    raise RuntimeError("Set the BUDGET_SECRET environment variable (a long random string) before starting the app.")
init_db()
_colors = {}

app = FastAPI(title="Budget")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


PUBLIC_PATHS = ("/login", "/static/")


@app.middleware("http")
async def require_login(request: Request, call_next):
    if request.url.path.startswith(PUBLIC_PATHS) or request.session.get("ok"):
        return await call_next(request)
    return RedirectResponse("/login", status_code=303)


# Added after require_login so it wraps it: the session is read before the login check runs.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["BUDGET_SECRET"],
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
)


def money(v):
    if v is None or v == "":
        return ""
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def money0(v):
    """Whole dollars, no cents, rounded to the nearest dollar."""
    if v is None or v == "":
        return ""
    rounded = round(v)
    return f"-${abs(rounded):,.0f}" if rounded < 0 else f"${rounded:,.0f}"


def load_colors():
    with db() as c:
        return {r["name"]: r["color"] for r in c.execute("SELECT name, color FROM category")}


def cat_color(name):
    """The color chosen for a category in the category list."""
    return _colors.get(name) or default_color(name)


_colors = load_colors()

templates.env.filters["money"] = money
templates.env.filters["money0"] = money0
templates.env.globals["cat_color"] = cat_color


def num(text):
    """Parse an optional numeric form field. Blank means None."""
    text = (text or "").strip().replace(",", "").replace("$", "")
    return float(text) if text else None


def redirect(path):
    return RedirectResponse(path, status_code=303)


def render(request, template, **ctx):
    return templates.TemplateResponse(request, template, {"freqs": calc.FREQUENCIES, **ctx})


# ---------- Snapshot (read-only overview) ----------

@app.get("/")
def snapshot(request: Request):
    with db() as c:
        snap = calc.snapshot(c)
        rollup = calc.category_rollup(c)
    upcoming = calc.upcoming(snap["lines"], date.today())
    return render(request, "snapshot.html", title="Snapshot", snap=snap, rollup=rollup, upcoming=upcoming)


# ---------- What if (temporary numbers, nothing is saved) ----------

def scenario_snapshot(paycheck, k401, extra):
    """Run the snapshot on an in-memory copy of the database with the given changes applied."""
    src = sqlite3.connect(DB_PATH)
    mem = sqlite3.connect(":memory:")
    src.backup(mem)
    src.close()
    mem.row_factory = sqlite3.Row
    try:
        if paycheck is not None:
            mem.execute("UPDATE line SET amount=? WHERE section='income' AND per_year=24", (paycheck,))
        if k401 is not None:
            mem.execute("UPDATE line SET amount=? WHERE section='deduction' AND name='401k deposit'", (k401,))
        if extra:
            mem.execute(
                "INSERT INTO line (section, name, amount, per_year, category, note, sort) "
                "VALUES ('bill', 'What-if extra spending', ?, 12, '', '', 99999)", (extra,),
            )
        return calc.snapshot(mem)
    finally:
        mem.close()


@app.get("/whatif")
def whatif(request: Request, paycheck: str | None = None, k401: str | None = None, extra: str | None = None):
    with db() as c:
        now = calc.snapshot(c)
    current_paycheck = next((r["amount"] for r in now["lines"] if r["section"] == "income" and r["per_year"] == 24), 0)
    current_401k = next((r["amount"] for r in now["lines"] if r["name"] == "401k deposit"), 0)
    # Form values: the page starts with today's numbers; a blank field means no change.
    if paycheck is None and k401 is None and extra is None:
        form = {"paycheck": f"{current_paycheck:.2f}", "k401": f"{current_401k:g}", "extra": ""}
    else:
        form = {"paycheck": paycheck or "", "k401": k401 or "", "extra": extra or ""}
    new_pay = num(form["paycheck"])
    new_401k = num(form["k401"])
    new_extra = num(form["extra"]) or 0
    later = scenario_snapshot(new_pay, new_401k, new_extra)
    rows = [
        ("Net pay", now["net_pay"]["monthly"], later["net_pay"]["monthly"], ""),
        ("Bills and credit card", now["bills"]["monthly"], later["bills"]["monthly"], ""),
        ("Mandatory savings", now["totals"]["mandatory"]["monthly"], later["totals"]["mandatory"]["monthly"], ""),
        ("Discretionary savings", now["totals"]["discretionary"]["monthly"], later["totals"]["discretionary"]["monthly"], ""),
        ("Left over (discretionary)", now["left_over"]["monthly"], later["left_over"]["monthly"], "total"),
    ]
    return render(request, "whatif.html", title="What if", form=form, rows=rows)


# ---------- Items (editing, one tab per section) ----------

@app.get("/items")
def items(request: Request, tab: str = "income", saved: int | None = None, focus: str | None = None):
    if tab not in calc.SECTION_ORDER:
        tab = "income"
    with db() as c:
        snap = calc.snapshot(c)
        cats = category_list(c)
    return render(
        request, "items.html", title="Items", snap=snap, tab=tab, cats=cats, tax_types=calc.TAX_TYPE_LABELS,
        flash_id=saved, focus=focus,
        section_labels=calc.SECTION_LABELS, section_order=calc.SECTION_ORDER,
    )


def category_list(c):
    return [dict(r) for r in c.execute(
        "SELECT c.id, c.name, c.color, (SELECT COUNT(*) FROM line l WHERE l.category = c.name) AS uses "
        "FROM category c ORDER BY c.name"
    )]


@app.post("/line/add")
def add_line(
    section: str = Form(...), name: str = Form(...), amount: str = Form("0"),
    per_year: float = Form(12), category: str = Form(""), note: str = Form(""), gross: str = Form(""),
    tax_type: str = Form(""),
):
    if section not in calc.SECTION_ORDER:
        return redirect("/items")
    with db() as c:
        sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM line").fetchone()[0]
        c.execute(
            "INSERT INTO line (section, name, amount, per_year, category, note, sort, gross, tax_type) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (section, name.strip(), num(amount) or 0, per_year, category.strip(), note.strip(), sort,
             num(gross) if section == "income" else None,
             tax_type if section == "deduction" and tax_type in calc.TAX_TYPES else ""),
        )
    return redirect(f"/items?tab={section}&focus=add")


@app.post("/line/{line_id}/save")
def save_line(
    line_id: int, name: str = Form(...), amount: str = Form("0"),
    per_year: float = Form(12), category: str = Form(""), note: str | None = Form(None), gross: str = Form(""),
    tax_type: str | None = Form(None),
):
    with db() as c:
        row = c.execute("SELECT section, tax_type FROM line WHERE id=?", (line_id,)).fetchone()
        if row is None:
            return redirect("/items")
        section = row["section"]
        # Only deductions have a tax type. If the form has no tax type field, keep the stored one.
        if section != "deduction":
            new_tax = ""
        elif tax_type is None or tax_type not in calc.TAX_TYPES:
            new_tax = row["tax_type"]
        else:
            new_tax = tax_type
        # The Items table no longer shows notes. If the form has no note field, keep the stored note.
        if note is None:
            c.execute(
                "UPDATE line SET name=?, amount=?, per_year=?, category=?, gross=?, tax_type=? WHERE id=?",
                (name.strip(), num(amount) or 0, per_year, category.strip(),
                 num(gross) if section == "income" else None, new_tax, line_id),
            )
        else:
            c.execute(
                "UPDATE line SET name=?, amount=?, per_year=?, category=?, note=?, gross=?, tax_type=? WHERE id=?",
                (name.strip(), num(amount) or 0, per_year, category.strip(), note.strip(),
                 num(gross) if section == "income" else None, new_tax, line_id),
            )
    return redirect(f"/items?tab={section}&saved={line_id}")


@app.post("/line/{line_id}/delete")
def delete_line(line_id: int):
    with db() as c:
        row = c.execute("SELECT section FROM line WHERE id=?", (line_id,)).fetchone()
        c.execute("DELETE FROM line WHERE id=?", (line_id,))
    section = row["section"] if row else "income"
    return redirect(f"/items?tab={section}")


# ---------- Categories ----------

@app.get("/categories")
def categories(request: Request, error: str = ""):
    with db() as c:
        rollup = calc.category_rollup(c)
        cats = category_list(c)
    return render(request, "categories.html", title="Categories", rollup=rollup, cats=cats, error=error)


@app.post("/category/add")
def add_category(name: str = Form(...), color: str = Form("#6b7280")):
    new = name.strip()
    if not new:
        return redirect("/categories")
    with db() as c:
        if c.execute("SELECT 1 FROM category WHERE name=?", (new,)).fetchone():
            return redirect("/categories?error=exists")
        c.execute("INSERT INTO category (name, color) VALUES (?, ?)", (new, color))
    global _colors
    _colors = load_colors()
    return redirect("/categories")


@app.post("/category/{cid}/save")
def save_category(cid: int, name: str = Form(...), color: str = Form("#6b7280")):
    new = name.strip()
    with db() as c:
        old = c.execute("SELECT name FROM category WHERE id=?", (cid,)).fetchone()
        if old is None or not new:
            return redirect("/categories")
        if new != old["name"]:
            if c.execute("SELECT 1 FROM category WHERE name=? AND id<>?", (new, cid)).fetchone():
                return redirect("/categories?error=exists")
            # Renaming moves every item that used the old name.
            c.execute("UPDATE line SET category=? WHERE category=?", (new, old["name"]))
            c.execute("UPDATE category SET name=? WHERE id=?", (new, cid))
        c.execute("UPDATE category SET color=? WHERE id=?", (color, cid))
    global _colors
    _colors = load_colors()
    return redirect("/categories")


@app.post("/category/{cid}/delete")
def delete_category(cid: int):
    with db() as c:
        row = c.execute("SELECT name FROM category WHERE id=?", (cid,)).fetchone()
        if row is None:
            return redirect("/categories")
        used = c.execute("SELECT COUNT(*) FROM line WHERE category=?", (row["name"],)).fetchone()[0]
        if used:
            return redirect("/categories?error=in-use")
        c.execute("DELETE FROM category WHERE id=?", (cid,))
    global _colors
    _colors = load_colors()
    return redirect("/categories")


@app.get("/categories/{name:path}")
def category_view(request: Request, name: str):
    with db() as c:
        lines, total = calc.category_lines(c, name)
    return render(
        request, "category.html", title=f"Category: {name}", name=name, lines=lines, total=total,
        section_labels=calc.SECTION_LABELS,
    )


# ---------- Wants ----------

@app.get("/wants")
def wants(request: Request, focus: str | None = None):
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM want ORDER BY sort, id")]
        tables = [dict(r) for r in c.execute("SELECT id, name FROM want_table ORDER BY sort, id")]
    groups = OrderedDict((t["name"], []) for t in tables)
    for r in rows:
        groups.setdefault(r["category"], []).append(r)
    group_totals = {k: sum(r["price"] or 0 for r in v) for k, v in groups.items()}
    table_ids = {t["name"]: t["id"] for t in tables}
    statuses = sorted({r["status"] for r in rows if r["status"]})
    return render(
        request, "wants.html", title="Wants", groups=groups, group_totals=group_totals,
        table_ids=table_ids, statuses=statuses, focus=focus,
    )


@app.post("/want/{want_id}/move")
def move_want(want_id: int, category: str = Form(...)):
    # Drag-and-drop move: only to a table that exists.
    with db() as c:
        c.execute(
            "UPDATE want SET category=? WHERE id=? AND EXISTS (SELECT 1 FROM want_table WHERE name=?)",
            (category, want_id, category),
        )
    return redirect("/wants")


@app.post("/want-table/add")
def add_want_table(name: str = Form(...)):
    name = name.strip()
    if name:
        with db() as c:
            sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM want_table").fetchone()[0]
            c.execute("INSERT OR IGNORE INTO want_table (name, sort) VALUES (?,?)", (name, sort))
    return redirect("/wants")


@app.post("/want-table/{table_id}/delete")
def delete_want_table(table_id: int):
    # Only empty tables can be removed, so no item is ever lost.
    with db() as c:
        row = c.execute("SELECT name FROM want_table WHERE id=?", (table_id,)).fetchone()
        if row and c.execute("SELECT COUNT(*) FROM want WHERE category=?", (row["name"],)).fetchone()[0] == 0:
            c.execute("DELETE FROM want_table WHERE id=?", (table_id,))
    return redirect("/wants")


@app.post("/want/add")
def add_want(
    category: str = Form(...), name: str = Form(...), price: str = Form(""),
    link: str = Form(""), status: str = Form(""), note: str = Form(""),
):
    with db() as c:
        sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM want").fetchone()[0]
        c.execute("INSERT OR IGNORE INTO want_table (name, sort) VALUES (?, (SELECT COALESCE(MAX(sort),0)+1 FROM want_table))", (category.strip(),))
        c.execute(
            "INSERT INTO want (category, name, price, link, status, note, sort) VALUES (?,?,?,?,?,?,?)",
            (category.strip(), name.strip(), num(price), link.strip(), status.strip(), note.strip(), sort),
        )
    return redirect(f"/wants?focus={quote(category.strip())}")


@app.post("/want/{want_id}/save")
def save_want(
    want_id: int, name: str = Form(...), price: str = Form(""), link: str = Form(""),
    status: str = Form(""), note: str = Form(""), category: str = Form(...),
):
    with db() as c:
        c.execute("INSERT OR IGNORE INTO want_table (name, sort) VALUES (?, (SELECT COALESCE(MAX(sort),0)+1 FROM want_table))", (category.strip(),))
        c.execute(
            "UPDATE want SET category=?, name=?, price=?, link=?, status=?, note=? WHERE id=?",
            (category.strip(), name.strip(), num(price), link.strip(), status.strip(), note.strip(), want_id),
        )
    return redirect("/wants")


@app.post("/want/{want_id}/delete")
def delete_want(want_id: int):
    with db() as c:
        c.execute("DELETE FROM want WHERE id=?", (want_id,))
    return redirect("/wants")


# ---------- Debts and assets ----------

@app.get("/debts")
def debts(request: Request, focus: str | None = None):
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM debt ORDER BY sort, id")]
    loans = [r for r in rows if r["kind"] == "loan"]
    assets = [r for r in rows if r["kind"] == "asset"]
    loan_total = sum(r["balance"] for r in loans)
    asset_total = sum(r["balance"] for r in assets)
    min_total = sum(r["min_payment"] or 0 for r in loans)
    return render(
        request, "debts.html", title="Debts & assets", loans=loans, assets=assets,
        loan_total=loan_total, asset_total=asset_total, min_total=min_total,
        net_worth=asset_total - loan_total, focus=focus,
    )


@app.post("/debt/add")
def add_debt(
    kind: str = Form(...), name: str = Form(...), location: str = Form(""), rate: str = Form(""),
    balance: str = Form("0"), min_payment: str = Form(""),
):
    with db() as c:
        sort = c.execute("SELECT COALESCE(MAX(sort),0)+1 FROM debt").fetchone()[0]
        c.execute(
            "INSERT INTO debt (kind, name, location, rate, balance, min_payment, sort) VALUES (?,?,?,?,?,?,?)",
            (kind, name.strip(), location.strip(), rate.strip(), num(balance) or 0, num(min_payment), sort),
        )
    return redirect(f"/debts?focus={kind}")


@app.post("/debt/{debt_id}/save")
def save_debt(
    debt_id: int, name: str = Form(...), location: str = Form(""), rate: str = Form(""),
    balance: str = Form("0"), min_payment: str = Form(""),
):
    with db() as c:
        c.execute(
            "UPDATE debt SET name=?, location=?, rate=?, balance=?, min_payment=? WHERE id=?",
            (name.strip(), location.strip(), rate.strip(), num(balance) or 0, num(min_payment), debt_id),
        )
    return redirect("/debts")


@app.post("/debt/{debt_id}/delete")
def delete_debt(debt_id: int):
    with db() as c:
        c.execute("DELETE FROM debt WHERE id=?", (debt_id,))
    return redirect("/debts")


# ---------- Login and logout ----------

@app.get("/login")
def login_page(request: Request):
    return render(request, "login.html", title="Log in", error="")


@app.post("/login")
def login(request: Request, username: str = Form(""), password: str = Form("")):
    if auth.check_login(username.strip(), password):
        request.session["ok"] = True
        return redirect("/")
    return render(request, "login.html", title="Log in", error="wrong")


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


# ---------- Settings ----------

@app.get("/settings")
def settings_page(request: Request, saved: int | None = None, error: str = "",
                  usaved: int | None = None, uerror: str = ""):
    return render(request, "settings.html", title="Settings", saved=saved, error=error,
                  usaved=usaved, uerror=uerror, username=auth.current_username())


@app.post("/settings/username")
def change_username(current: str = Form(""), new_username: str = Form("")):
    new_username = new_username.strip()
    if not auth.password_ok(current):
        return redirect("/settings?uerror=wrong")
    if not auth.valid_username(new_username):
        return redirect("/settings?uerror=invalid")
    auth.set_username(new_username)
    return redirect("/settings?usaved=1")


@app.post("/settings/password")
def change_password(current: str = Form(""), new: str = Form(""), confirm: str = Form("")):
    if not auth.password_ok(current):
        return redirect("/settings?error=wrong")
    if len(new) < auth.MIN_LENGTH:
        return redirect("/settings?error=short")
    if new != confirm:
        return redirect("/settings?error=mismatch")
    auth.set_password(new)
    return redirect("/settings?saved=1")

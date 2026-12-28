# Budget

A personal budget web app. It keeps your paycheck, deductions, bills, credit card charges, savings, wish lists, and debts in one place, and shows where the money goes each pay period, month, and year.

It is built for one person. Data is stored in a single SQLite file, so there is no database server to run. It runs on Windows, macOS, or Linux with Python 3.10 or newer.

## Features

- **Snapshot**: a summary table (bills, savings, discretionary, what remains) per pay period, month, and year, a chart of spending by category, and a "Coming up" box for yearly and semi-yearly items due soon.
- **Items**: one tab per section (income, paycheck deductions, employer contributions, monthly bills, credit card, mandatory savings, discretionary savings). Edit rows inline, or add one at the bottom of a tab. A bill can have sub-lines: its total is the sum of the sub-lines, and it shows collapsed with a Show button. A bill named Mortgage feeds the Snapshot's Mortgage row, so give it its parts (for example, principal and interest, insurance, taxes) as sub-lines.
- **Categories**: spending share by category, with a page per category.
- **Wants**: wish lists grouped into tables, with price, status, link, and note. Drag an item to move it to another table.
- **Debts & assets**: loans, assets, and net worth.
- **Settings**: change the login username or password from the browser.
- **Login**: a normal login form, so password managers can fill it in.

## Quick start (local)

Windows (PowerShell):

```powershell
python -m pip install -r requirements.txt
$env:BUDGET_PASSWORD = "choose-a-password-of-12-or-more-characters"
$env:BUDGET_SECRET = "a-long-random-string"
.\run.ps1
```

macOS or Linux:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export BUDGET_PASSWORD="choose-a-password-of-12-or-more-characters"
export BUDGET_SECRET="$(openssl rand -hex 32)"
./run.sh
```

Notes for macOS and Linux:

- You need Python 3.10 or newer. Check with `python3 --version`. On macOS, install it from python.org or with Homebrew (`brew install python`).
- On Debian or Ubuntu, if `python3 -m venv` fails, install the venv module first: `sudo apt install python3-venv`.
- `run.sh` uses the `.venv` folder automatically, so you only need the activate line in each new terminal if you run other Python commands yourself.
- The `openssl` command makes a random secret. It is installed on most systems; on a minimal system, use any long random text instead.
- Stop the app with Ctrl+C. The database is `budget.db` in the project folder, so back it up by copying the file while the app is stopped.

Open http://127.0.0.1:8080 and log in with the username `budget` and the password you chose. The app will not start without `BUDGET_PASSWORD` and `BUDGET_SECRET`.

The first time it runs, it creates an empty `budget.db` file next to the code. Add your own items from the Items page.

## Sample data

To see the app filled in, for a demo or screenshots, create a separate database with invented numbers:

```sh
BUDGET_DB=demo.db python3 demo/seed_demo.py
```

On Windows PowerShell: `$env:BUDGET_DB="demo.db"; python demo\seed_demo.py`

Then start the app with the same `BUDGET_DB` value. The script refuses to add to a database that already has items, so it can't mix sample data into real data. Delete `demo.db` when you're done.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `BUDGET_PASSWORD` | yes (first run) | The password used until someone changes it on the Settings page. |
| `BUDGET_SECRET` | yes | A long random string that signs login sessions. Changing it logs everyone out. |
| `BUDGET_USER` | no | The first username. Defaults to `budget`. |
| `BUDGET_DB` | no | Path to the SQLite file. Defaults to `budget.db` in the project folder. |

Once you change the username or password on the Settings page, those stored values are used instead of the environment variables. The password is stored as a salted scrypt hash.

## Running on a server

The app listens on the address you give uvicorn. Bind it only to a private network address (for example, a VPN such as Tailscale or WireGuard) or put it behind a reverse proxy with HTTPS. Do not expose it directly to the internet.

A minimal systemd service:

```ini
# /etc/systemd/system/budget.service
[Unit]
Description=Budget app
After=network-online.target
Wants=network-online.target

[Service]
User=budget
WorkingDirectory=/opt/budget
EnvironmentFile=/etc/budget/budget.env
ExecStart=/opt/budget/.venv/bin/uvicorn main:app --host 10.0.0.5 --port 8080
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Replace `10.0.0.5` with the address of your private network interface. Put the secrets in `/etc/budget/budget.env` (readable by root only), one `NAME=value` per line, and set `BUDGET_DB` to a path the service user can write to.

Back up the database regularly. The safe way to copy a SQLite file while the app is running is the SQLite backup command, for example `sqlite3 /var/lib/budget/budget.db ".backup '/var/backups/budget/budget-$(date +%F).db'"`, run from cron.

### Updating

1. Copy the changed files into the install folder (keep the `.venv` folder).
2. If `requirements.txt` changed: `.venv/bin/pip install -r requirements.txt`
3. Restart the service.

## How the numbers work

- Each line stores an amount and how many times per year it occurs: 24 for each paycheck, 12 for monthly, 1 for yearly, and so on. Pay period = yearly ÷ 24, monthly = yearly ÷ 12.
- A deduction with frequency "% of gross" is a percent of yearly gross, applied each paycheck (used for a 401k deposit).
- Credit card total = the sum of the card charges.
- Discretionary Savings = the total of the discretionary savings items.
- Gross on an income line is for reference only and is not used in any total.
- A bill with sub-lines counts only through its sub-lines. Its own amount is ignored, and the totals count the sub-lines once.
- The Snapshot's Mortgage row is the total of the sub-lines under the bill named Mortgage. Other bills with no tag fall into "Other bills".
- Discretionary (bottom line) = net pay − bills − mandatory savings − discretionary savings. Positive means money left over.
- The gross-to-net walk shows an "Unexplained difference" until taxes are itemized as deductions. Tag deductions as pre-tax, tax, or post-tax to include them in the walk.
- Items in a category listed in `NOT_COUNTED` (in `calc.py`) are shown but left out of every total. It is empty by default.
- The "Coming up" box reads the month names in each yearly or semi-yearly item's note, for example "Semi-yearly, Sept & Mar".

## Files

- `main.py`: web routes and the login check
- `auth.py`: username and password handling
- `calc.py`: budget math
- `db.py`: SQLite schema and setup
- `templates/`: HTML pages
- `static/style.css`: styling
- `run.ps1` / `run.sh`: start the app locally with auto-reload

## Tests

There is no test suite yet. To check the app by hand, start it locally and open each page. A quick smoke check with FastAPI's test client needs `httpx` (`pip install httpx`).

## License

MIT. See [LICENSE](LICENSE).

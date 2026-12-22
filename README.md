# LedgerFlow — Personal Expense Tracker

A full-stack personal expense and budget tracker built with **HTML, CSS, Vanilla JavaScript, Python Flask, MySQL 8.0**, **Docker**, and **GitHub Actions CI**.

## Features

- **Account Auth & Isolation** — Register, sign in, update profile/currency, and explore a one-click **Demo Account** seeded with 6 months of realistic records. Passwords are hashed with `bcrypt`, sessions use `HttpOnly` + `SameSite=Lax` cookies, and mutating API routes enforce session-bound CSRF tokens.
- **Dashboard Analytics** — KPI cards (All-time Balance, Monthly Income, Monthly Expenses, Savings Rate with month-over-month deltas), interactive 6-month **Cashflow Trend** grouped bar chart, **Spending Breakdown** donut chart, Budget Watch bars, and Recent Transactions.
- **Transactions Ledger** — Full create/edit/delete CRUD, debounced search, type/category/payment-method/date-range filters, sorting, pagination, filtered summary strip, and spreadsheet-safe **CSV Export**.
- **Monthly Budgets** — Per-category spending limits with live status indicators (`On track`, `Watch >= 80%`, `Over budget > 100%`) and one-click **Copy Last Month**.
- **Custom Categories** — Manage separate Expense and Income categories with curated color swatches, 16 crisp inline SVG icons, and safe delete guards when transactions exist.
- **Responsive Light & Dark UI** — Zero external CDN dependencies (works offline), keyboard shortcuts (`N` to add transaction, `Esc` to close modals), tabular numerals, and mobile drawer navigation.
- **DevOps Ready** — Production `Dockerfile`, `docker-compose.yml` (MySQL 8.0 with healthcheck + Flask/Gunicorn), pure MySQL DDL (`database/schema.sql`), and GitHub Actions CI testing against a live MySQL 8.0 service container.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | HTML5, CSS3 (Custom Properties), Vanilla JS (ES6+), Inline SVG Charts |
| Backend | Python 3.11, Flask 3.0, SQLAlchemy 2.0, bcrypt, Gunicorn |
| Database | MySQL 8.0 (`PyMySQL` + `cryptography`), pure DDL in `database/schema.sql` |
| DevOps & CI | Docker, Docker Compose, GitHub Actions (`ci.yml`), pytest |

## Project Structure

```text
.
├── .github/
│   ├── workflows/ci.yml        # Runs pytest against MySQL 8.0 + Docker build check
│   └── PULL_REQUEST_TEMPLATE.md
├── backend/
│   ├── app.py                  # Flask factory, CSRF guard, security headers, health endpoint
│   ├── auth.py                 # bcrypt hashing, session CSRF & @login_required
│   ├── config.py               # Environment config (MySQL default)
│   ├── database.py             # SQLAlchemy engine, scoped session, demo seeding
│   ├── models.py               # User, Category, Transaction, Budget models
│   ├── validators.py           # Strict Decimal/date/hex/CSV validation helpers
│   └── routes/                 # auth, transactions, categories, budgets, analytics blueprints
├── database/
│   ├── schema.sql              # Native MySQL 8.0 DDL (InnoDB, utf8mb4, FKs, CHECKs)
│   └── seed.sql                # Optional SQL sample dataset
├── static/
│   ├── css/styles.css          # Responsive light/dark fintech design system
│   └── js/                     # api.js, charts.js, app.js
├── templates/index.html        # SPA shell served by Flask
├── tests/                      # pytest suite (runs on MySQL CI or SQLite locally)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── run.py
└── .env.example
```

## Quick Start Option 1: Docker Compose (Recommended)

Starts both **MySQL 8.0** (auto-loading `database/schema.sql`) and the **Flask** web server:

```bash
cp .env.example .env
# Edit .env with strong DB_PASSWORD, MYSQL_ROOT_PASSWORD, and SECRET_KEY values

docker compose up --build
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) and click **Try Demo Account** or **Create Account**.

## Quick Start Option 2: Local Python + MySQL

1. **Create the MySQL schema and user:**

   ```sql
   CREATE USER 'expense_user'@'localhost' IDENTIFIED BY 'change_me_strong_password';
   GRANT ALL PRIVILEGES ON expense_tracker.* TO 'expense_user'@'localhost';
   FLUSH PRIVILEGES;
   ```

   Then import the schema:

   ```bash
   mysql -u root -p < database/schema.sql
   ```

2. **Install Python dependencies and configure `.env`:**

   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   # source .venv/bin/activate

   pip install -r requirements.txt
   cp .env.example .env
   ```

   Fill in `SECRET_KEY`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD` in `.env`.

3. **Run the server:**

   ```bash
   python run.py
   ```

   Visit [http://127.0.0.1:5000](http://127.0.0.1:5000).

> **Note for quick local evaluation without MySQL:** You can explicitly override the database URL in `.env` with `DATABASE_URL=sqlite:///instance/expense_tracker.db`. Production and Docker Compose always default to MySQL 8.0, and `/api/health` reports the active database dialect.

## REST API Overview

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Database connectivity & active dialect check |
| `GET` | `/api/auth/csrf` | Retrieve session CSRF token |
| `GET` | `/api/auth/me` | Current user & demo flag |
| `POST` | `/api/auth/register` | Create account + seed default categories |
| `POST` | `/api/auth/login` | Sign in with email/password |
| `POST` | `/api/auth/demo` | Sign into seeded 6-month demo account |
| `POST` | `/api/auth/logout` | Clear session |
| `PATCH` | `/api/auth/profile` | Update name & display currency |
| `GET/POST` | `/api/categories` | List or create user categories |
| `PUT/DELETE` | `/api/categories/<id>` | Update or safely delete category |
| `GET/POST` | `/api/transactions` | Filtered/paginated list + summary, or create |
| `GET/PUT/DELETE` | `/api/transactions/<id>` | Read, update, or delete transaction |
| `GET` | `/api/transactions/export` | Download filtered transactions as safe CSV |
| `GET/POST` | `/api/budgets` | List monthly budgets w/ spend vs limit, or upsert |
| `PUT/DELETE` | `/api/budgets/<id>` | Update or remove monthly budget |
| `POST` | `/api/budgets/copy-previous` | Copy previous month's budgets forward |
| `GET` | `/api/analytics/overview` | KPIs, deltas, 6-month trend, donut & watch list |

## Running Tests

```bash
# Local in-memory test run (SQLite):
pytest -v

# Test against a live MySQL 8.0 database:
TEST_DATABASE_URL="mysql+pymysql://ci_user:ci_password@127.0.0.1:3306/expense_tracker_test?charset=utf8mb4" pytest -v
```

## Pushing to GitHub

This repository is pre-configured with `.gitignore`, `LICENSE`, `.github/PULL_REQUEST_TEMPLATE.md`, and `.github/workflows/ci.yml`. To publish:

```bash
# 1. Create an empty repository on GitHub (e.g., personal-expense-tracker)
# 2. Set your real git email if not already set:
git config user.email "you@your-domain.com"

# 3. Connect remote and push:
git remote add origin https://github.com/<your-username>/personal-expense-tracker.git
git branch -M main
git push -u origin main
```

Once pushed, GitHub Actions automatically runs the full API test suite against MySQL 8.0 and verifies the production Docker image build.

## License

MIT License — see [LICENSE](LICENSE).

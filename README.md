# LedgerFlow — College Student Personal Expense Tracker

A full-stack **personal expense & budget tracker** designed for **college students** managing pocket money, internship stipends, scholarships, hostel/PG rent, mess bills, books, and daily UPI expenses — built with **HTML, CSS, JavaScript, Python Flask, MySQL 8.0**, **Docker**, and **GitHub Actions**.

## Project Abstract

College students typically juggle small, frequent transactions across UPI, cash, and bank transfers while trying to stay within a fixed monthly allowance. **LedgerFlow** provides a simple, secure, and responsive web application to record daily income and expenses, organize spending into student-focused categories, set monthly category budgets with overspend warnings, visualize 6-month cashflow trends, and export reports as CSV.

## Objectives

- Replace manual notebooks/spreadsheets with a clean, database-backed web tracker.
- Demonstrate end-to-end **full-stack + DevOps** skills: REST API design, relational schema modeling in MySQL 8.0, secure password hashing (`bcrypt`), session CSRF protection, automated testing (`pytest`), Docker Compose, and GitHub Actions CI.
- Format all amounts natively in **Indian Rupees (`INR`, `₹`)** with `en-IN` lakh/thousand grouping (while allowing currency switching in Settings).

## System Architecture

```mermaid
flowchart LR
    U[Browser Client<br/>HTML5 / CSS3 / JS + SVG Charts] -->|Fetch API + CSRF Token| F[Flask REST API<br/>Python 3.11 + SQLAlchemy 2.0]
    F -->|Parameterized Queries| M[(MySQL 8.0<br/>InnoDB / utf8mb4)]
    F -->|CSV Export| U
    CI[GitHub Actions CI] -->|pytest + schema.sql check| M
```

## Database ER Diagram (`database/schema.sql`)

```mermaid
erDiagram
    USERS ||--o{ CATEGORIES : owns
    USERS ||--o{ TRANSACTIONS : records
    USERS ||--o{ BUDGETS : sets
    CATEGORIES ||--o{ TRANSACTIONS : classifies
    CATEGORIES ||--o{ BUDGETS : tracks

    USERS {
        int id PK
        varchar name
        varchar email UK
        varchar password_hash
        char currency "default INR"
        tinyint is_demo
        datetime created_at
    }
    CATEGORIES {
        int id PK
        int user_id FK
        varchar name
        varchar type "expense | income"
        char color
        varchar icon
    }
    TRANSACTIONS {
        int id PK
        int user_id FK
        int category_id FK
        varchar type "expense | income"
        varchar title
        decimal amount
        date transaction_date
        varchar payment_method "upi | card | cash | bank_transfer | other"
        text notes
    }
    BUDGETS {
        int id PK
        int user_id FK
        int category_id FK
        char month_key "YYYY-MM"
        decimal monthly_limit
    }
```

## Core Modules & Features

1. **Authentication & Profile** — Sign up, sign in, logout, update display name & currency (`INR` default), and try a one-click **Demo Account** (*Rohan Verma*) pre-loaded with 6 months of realistic Indian college student data.
2. **Overview Dashboard** — KPI cards (Total Balance, Monthly Income, Monthly Expenses, Savings Rate with month-over-month deltas), 6-month **Cashflow Trend** bar chart, **Spending Breakdown** donut chart, **Budget Watch** bars, and Recent Transactions.
3. **Transactions Ledger** — Add/Edit/Delete entries, debounced search, filter by type/category/payment method (`UPI`, `Cash`, `Card`, `Bank transfer`), date range filter, sorting, pagination, summary totals strip, and safe **CSV Export**.
4. **Monthly Budgets** — Per-category spending limits with status tags (`On track`, `Watch >= 80%`, `Over budget > 100%`) and one-click **Copy Last Month**.
5. **Student Categories** — Default categories ready on signup (`Mess & Canteen`, `Hostel / PG`, `Books & Stationery`, `Tuition & Fees`, `Transport / Metro`, `Mobile & Wi-Fi`, `Outings & Fun`, `Health & Gym`, `Pocket Money`, `Internship`, `Scholarship`, `Freelance`) with custom colors, 16 inline SVG icons, and safe delete protection.
6. **AI Integration (Google Gemini)** — Powered by **`gemini-4-hydrogen`** via the official `google-genai` **Interactions API** (`store=False` for privacy so financial prompts are not retained):
   - **AI Quick-Add Bar** — Type natural language like `"Spent 120 at canteen on UPI"` or `"Got 5000 internship stipend"` to extract structured transaction JSON and pre-fill the Add Transaction modal.
   - **Monthly Spending Coach** — Generates a `0–100` health score, observations, budget alerts, and 3 student-focused saving tips from your anonymized monthly snapshot.
   - **Ask LedgerFlow AI** — Context-aware budget chat answering questions over your real ledger totals (no email/password sent).
   - *Offline / Viva-safe fallback*: When `GEMINI_API_KEY` is not set in `.env` (and `AI_REQUIRE_GEMINI=false`), the endpoints run an explicitly labeled **Local Smart Mode** so you can still demo every flow safely. Adding `GEMINI_API_KEY` switches automatically to live Gemini.
7. **Responsive UI** — Clean Light & Dark mode, keyboard shortcuts (`N` to add, `Esc` to close modal), tabular numerals, zero external CDN dependencies.

## Tech Stack

| Layer | Technology |
| --- | --- |
| Frontend | HTML5, CSS3 (Custom Properties), Vanilla JS (ES6+), Inline SVG Charts |
| Backend | Python 3.11, Flask 3.0, SQLAlchemy 2.0, bcrypt, Gunicorn |
| Database | MySQL 8.0 (`PyMySQL` + `cryptography`), pure DDL in `database/schema.sql` |
| DevOps & CI | Docker, Docker Compose, GitHub Actions (`ci.yml`), pytest |
| AI | Google Gemini (`gemini-4-hydrogen`, `google-genai` Interactions API) + Pydantic structured output |

## Project Structure

```text
.
├── .github/
│   ├── workflows/ci.yml        # Runs pytest against MySQL 8.0 + Docker build check
│   └── PULL_REQUEST_TEMPLATE.md
├── backend/
│   ├── app.py                  # Flask app factory, CSRF guard, security headers, health API
│   ├── auth.py                 # bcrypt hashing, session CSRF & @login_required
│   ├── config.py               # Environment config (MySQL default)
│   ├── database.py             # SQLAlchemy engine, scoped session, student demo seeding
│   ├── models.py               # User, Category, Transaction, Budget models
│   ├── validators.py           # Strict Decimal/date/hex/CSV validation helpers
│   └── routes/                 # auth, transactions, categories, budgets, analytics blueprints
├── database/
│   ├── schema.sql              # Native MySQL 8.0 DDL (InnoDB, utf8mb4, FKs, CHECKs)
│   └── seed.sql                # Optional SQL student sample dataset
├── static/
│   ├── css/styles.css          # Responsive light/dark UI stylesheet
│   └── js/                     # api.js, charts.js, app.js
├── templates/index.html        # SPA shell served by Flask
├── tests/                      # pytest suite (MySQL in CI, SQLite locally)
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── run.py
└── .env.example
```

## How to Run

### Option 1: Docker Compose (Recommended)

Starts both **MySQL 8.0** (auto-running `database/schema.sql`) and the **Flask** web server:

```bash
cp .env.example .env
# Update DB_PASSWORD, MYSQL_ROOT_PASSWORD, and SECRET_KEY in .env
docker compose up --build
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) and click **Try Demo Account** or **Create Account**.

### Option 2: Local Python + MySQL

1. Create a MySQL user and import the schema:

   ```sql
   CREATE USER 'expense_user'@'localhost' IDENTIFIED BY 'change_me_strong_password';
   GRANT ALL PRIVILEGES ON expense_tracker.* TO 'expense_user'@'localhost';
   FLUSH PRIVILEGES;
   ```

   ```bash
   mysql -u root -p < database/schema.sql
   ```

2. Install dependencies and configure `.env`:

   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   # source .venv/bin/activate

   pip install -r requirements.txt
   cp .env.example .env
   ```

3. **(Optional) Enable live Gemini AI:**

   Add a free API key from [Google AI Studio](https://aistudio.google.com/apikey) to `.env`:

   ```env
   GEMINI_API_KEY=your_api_key_here
   GEMINI_MODEL=gemini-4-hydrogen
   ```

4. Start the Flask server:

   ```bash
   python run.py
   ```

> **Quick offline evaluation without MySQL:** Set `DATABASE_URL=sqlite:///instance/expense_tracker.db` explicitly in `.env`. Production and Docker Compose always default to MySQL 8.0, and `/api/health` shows the active database dialect.

## REST API Summary

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Check DB connection & active dialect |
| `GET` | `/api/auth/csrf` | Get session CSRF token |
| `GET` | `/api/auth/me` | Current user session & demo flag |
| `POST` | `/api/auth/register` | Register account & seed student categories |
| `POST` | `/api/auth/login` | Sign in with email & password |
| `POST` | `/api/auth/demo` | Sign into seeded INR student demo account |
| `POST` | `/api/auth/logout` | Clear session |
| `PATCH` | `/api/auth/profile` | Update name & display currency |
| `GET/POST` | `/api/categories` | List or create user categories |
| `PUT/DELETE` | `/api/categories/<id>` | Update or safely delete category |
| `GET/POST` | `/api/transactions` | Filtered/paginated ledger + summary, or create |
| `GET/PUT/DELETE` | `/api/transactions/<id>` | Read, update, or delete transaction |
| `GET` | `/api/transactions/export` | Export filtered entries as safe CSV |
| `GET/POST` | `/api/budgets` | Monthly budgets w/ spent vs limit, or upsert |
| `PUT/DELETE` | `/api/budgets/<id>` | Update or delete budget |
| `POST` | `/api/budgets/copy-previous` | Copy last month's budgets forward |
| `GET` | `/api/analytics/overview` | KPIs, deltas, 6-month trend, donut & watch list |
| `GET` | `/api/ai/status` | Active AI mode (`gemini` vs `local_fallback`) & model |
| `POST` | `/api/ai/parse-expense` | Parse natural-language entry into structured transaction JSON |
| `POST` | `/api/ai/insights` | Generate monthly health score, alerts & saving tips |
| `POST` | `/api/ai/chat` | Ask questions against your anonymized monthly ledger snapshot |

## Testing

```bash
# Run locally (in-memory SQLite):
pytest -v

# Run against a live MySQL 8.0 database:
TEST_DATABASE_URL="mysql+pymysql://ci_user:ci_password@127.0.0.1:3306/expense_tracker_test?charset=utf8mb4" pytest -v
```

## Future Enhancements

- Split bills with hostel/PG roommates and track IOUs
- Recurring reminders for monthly mess/PG rent & exam fee deadlines
- PDF semester spending report export

## License

MIT License — see [LICENSE](LICENSE).

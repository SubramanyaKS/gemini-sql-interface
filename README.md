# Text-to-SQL — Gemini + Streamlit + SQLAlchemy

A Streamlit application that converts natural-language questions into SQL using Google's Gemini API and executes validated, read-only queries against **PostgreSQL**, **MySQL**, or **SQLite** databases.

---

## Key features

- **Natural Language to SQL** via Google Gemini (`google-genai`) with optional multi-turn follow-up context and **automatic fallback** to `gemini-2.5-flash-lite` on `503`/`504` API spikes
- **One-Click Suggested Questions** tailored to your connected database schema
- **Multi-database support** (PostgreSQL, MySQL, SQLite) using SQLAlchemy's dialect-agnostic Inspector
- **Flexible connection setup & Saved Profiles** via raw connection URL, structured fields (Host, Port, User, Password, DB), **drag-and-drop SQLite `.db`/`.sqlite` file upload**, and named local connection profiles (passwords are never stored)
- **Direct SQL Scratchpad** tab for running, explaining, and AI-fixing custom read-only SQL queries
- **Searchable Schema Explorer & ER Diagram** showing tables, column types, primary keys, foreign keys, on-demand sample row previews, and a visual Graphviz Entity-Relationship diagram (with multi-schema support for PostgreSQL)
- **Live Token Usage, Estimated Cost & Call Log** per query and across the session (input, output, thinking, total tokens, estimated USD cost, and recent API call table)
- **SQL Preview, Edit, Explain & Performance Advisor** with syntax highlighting, plain-English SQL explanations, and **⚡ Analyze Plan** (`EXPLAIN` / `EXPLAIN QUERY PLAN`) for index and optimization advice
- **AI Auto-Fix** to automatically repair failed queries using the database error message and schema
- **Static + DB-Level Read-Only Guardrails & Timeouts** allowing only single `SELECT` / `WITH` queries, plus database-enforced read-only transactions (`SET TRANSACTION READ ONLY` / `PRAGMA query_only = ON`) and configurable query timeouts
- **Interactive Results Panel** with execution metrics (row count, columns, latency in ms), **CSV / JSON / Markdown Report (.md) export**, concise **AI summaries**, and **smart-default Altair visualizations** (Bar, Line, Scatter, Area)
- **Persistent Bookmarks & Query History** saved locally (`.local_data/state.json`) so starred queries and history survive refreshes and restarts, plus sidebar controls for Gemini model, temperature, timeout, max rows, and opt-in sample rows in prompts
- **Docker & GitHub Actions CI** ready for containerized deployment and automated testing on every push/PR

---

## Project structure

```text
text-to-sql/
├── app.py                      # Slim Streamlit entry point and tab orchestration
├── ui/
│   ├── helpers.py              # Cached loaders, token/cost tracking, execution & shared result panels
│   ├── sidebar.py              # DB connection, saved profiles, settings, token usage, bookmarks & history
│   ├── workspace.py            # Natural-language query workspace tab
│   ├── scratchpad.py           # Direct read-only SQL scratchpad tab
│   └── schema_explorer.py      # Searchable schema table, sample preview & Graphviz ER diagram tab
├── services/
│   ├── charts.py               # Altair chart builder and smart column/type auto-detection
│   ├── connect.py              # Cached SQLAlchemy engine, URL builder, DB-level read-only & EXPLAIN
│   ├── llm.py                  # Lazy Gemini client, 503/504 fallback, token & cost tracking
│   ├── schema.py               # Cross-DB schema inspection, multi-schema, samples & ER DOT generator
│   ├── services.py             # Prompts (SQL, follow-up, explain, optimize, fix), Markdown reports
│   ├── sql_validator.py        # Static read-only SQL validator & markdown fence cleaner
│   └── storage.py              # Persistent local JSON storage for profiles, bookmarks & history
├── utils/
│   ├── config.py               # Supported databases, pricing table, and default limits/model settings
│   └── constant.py             # UI labels and dynamic status messages
├── tests/
│   ├── test_phase1.py          # Unit tests for SQL validation, schema inspection, and table matching
│   ├── test_phase2.py          # Unit tests for URL builder, schema search, prompts, and charts
│   ├── test_phase3.py          # Unit tests for model fallback, starter questions, and SQLite upload
│   ├── test_phase4.py          # Unit tests for token/cost tracking, ER diagrams, and smart chart defaults
│   └── test_phase5.py          # Unit tests for DB-level read-only, timeouts, EXPLAIN, profiles & reports
├── .github/
│   ├── ISSUE_TEMPLATE/         # Bug report & feature request templates
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/ci.yml        # GitHub Actions CI workflow
├── Dockerfile                  # Container build for production deployment
├── .dockerignore
├── CODE_OF_CONDUCT.md          # Community guidelines (Contributor Covenant v2.1)
├── CONTRIBUTING.md             # Local setup, architecture, and PR guide
├── SECURITY.md                 # Vulnerability reporting and security architecture
├── LICENSE                     # MIT License
├── sample_db_postgres.sql      # Sample PostgreSQL e-commerce database script
├── .streamlit/secrets.toml     # Local secrets (not committed)
├── requirements.txt            # Pinned Python dependencies
└── README.md
```

---

## Architecture overview

1. **UI (`app.py`, `ui/`):** Modular wide-layout Streamlit interface with sidebar connection/profile/model controls, token & cost tracking, bookmarks, history, **Query Workspace**, **SQL Scratchpad**, and **Schema Explorer** (including ER diagrams).
2. **Database & Schema Layer (`services/connect.py`, `services/schema.py`):** Caches SQLAlchemy engines via `@st.cache_resource`, constructs URLs safely with `URL.create()`, enforces DB-level read-only transactions + query timeouts, runs `EXPLAIN`, and inspects tables, column types, primary keys, foreign keys, multi-schema Postgres, and sample rows.
3. **LLM Layer (`services/llm.py`, `services/services.py`):** Selects relevant tables (including FK-linked tables) and calls Gemini (with automatic `503`/`504` fallback and token/cost tracking) for SQL generation, starter questions, follow-ups, explanations, performance advice, error auto-fixing, summaries, and Markdown reports.
4. **SQL Safety Layer (`services/sql_validator.py`):** Lexes and validates queries prior to execution to enforce single-statement, read-only `SELECT`/`WITH` execution.
5. **Visualization Layer (`services/charts.py`):** Auto-recommends chart types/axes and builds interactive Altair charts directly from query result DataFrames.
6. **Persistence Layer (`services/storage.py`):** Atomically stores saved connection profiles (without passwords), bookmarks, and query history locally in `.local_data/state.json`.

---

## Prerequisites

- Python 3.10+
- Access to a PostgreSQL, MySQL, or SQLite database
- A Google Gemini API key

---

## Installation

1. Clone the repository:
   ```bash
   git clone https://github.com/SubramanyaKS/gemini-sql-interface.git
   cd text-to-sql
   ```

2. Create and activate a virtual environment:
   - **PowerShell (Windows):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate
     ```
   - **CMD (Windows):**
     ```cmd
     python -m venv .venv
     .venv\Scripts\activate.bat
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

---

## Configuration

Create `.streamlit/secrets.toml` (do **not** commit this file):

```toml
GEMINI_API_KEY = "your-gemini-api-key"

# Optional overrides (defaults shown below; also editable in the sidebar)
GEMINI_MODEL = "gemini-2.5-flash"
MAXTOKEN = 2048
TEMPERATURE = 0.2
```

Alternatively, you can provide the same keys as environment variables or in a local `.env` file. Database connections are configured in the sidebar via either a **Connection URL** or **Connection Fields**:

- **PostgreSQL:** `postgresql+psycopg2://username:password@host:port/dbname`
- **MySQL:** `mysql+pymysql://username:password@host:port/dbname`
- **SQLite:** `sqlite:///path/to/database.db`

---

## Running the app

### Locally
```bash
streamlit run app.py
```

Open the URL printed by Streamlit (typically `http://localhost:8501`).

### With Docker
```bash
docker build -t text-to-sql .
docker run -p 8501:8501 -e GEMINI_API_KEY="your-gemini-api-key" text-to-sql
```

---

## Running tests

```bash
python -m unittest discover -s tests -v
```

---

## Security & operational notes

See [SECURITY.md](SECURITY.md) for the full security policy and private vulnerability reporting instructions.

- Never commit `.streamlit/secrets.toml`, `.env`, `.local_data/`, or database credentials.
- Static SQL validation + DB-level read-only transactions and timeouts protect against destructive or runaway queries, but in production you should also:
  - Connect using a **read-only database user/role**
  - Enforce server-side statement timeouts
  - Keep *"Include sample rows in prompt"* off when querying sensitive PII
  - Monitor and audit executed queries

---

## Contributing & Community

- Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, coding guidelines, and pull request steps.
- Please follow our [Code of Conduct](CODE_OF_CONDUCT.md).
- Report bugs or suggest features using the GitHub issue templates under `.github/ISSUE_TEMPLATE/`.

---

## Troubleshooting

- **Database connection fails:** Verify the URL or host/port/credentials, network access, and that the required driver (`psycopg2-binary` for PostgreSQL, `PyMySQL` for MySQL) is installed.
- **Gemini authentication failed:** Confirm `GEMINI_API_KEY` is set in `.streamlit/secrets.toml` or your environment variables.
- **Query blocked by safety check:** Only single read-only `SELECT` (or `WITH ... SELECT`) queries are allowed.

---

## License & acknowledgements

- Licensed under the [MIT License](LICENSE).
- Acknowledgements: Google Gemini API, Streamlit, SQLAlchemy, Altair.

# Text-to-SQL — Gemini + Streamlit + SQLAlchemy

A compact Streamlit application that converts natural-language questions into SQL using Google's Gemini API and executes validated, read-only queries against **PostgreSQL**, **MySQL**, or **SQLite** databases.

---

## Key features

- **Natural Language to SQL** via Google Gemini (`google-genai`)
- **Multi-database support** (PostgreSQL, MySQL, SQLite) using SQLAlchemy's dialect-agnostic Inspector
- **Rich schema inspection** displaying tables, column types, primary keys, and foreign key relationships
- **Preview and edit** generated SQL with syntax highlighting before execution
- **Static read-only SQL guardrails** allowing only single `SELECT` / `WITH` queries and blocking destructive DDL/DML statements (`DELETE`, `DROP`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `PRAGMA`, `SELECT ... INTO`, multi-statement queries, etc.)
- **Result row capping & concise AI summaries** bounded to a safe sample size
- **Flexible configuration** via `.streamlit/secrets.toml` or environment variables (`.env`)

---

## Project structure

```text
text-to-sql/
├── app.py                      # Streamlit UI and query orchestration
├── services/
│   ├── connect.py              # Cached SQLAlchemy engine creation & connection testing
│   ├── schema.py               # Cross-DB schema inspection & prompt formatting
│   ├── services.py             # Prompt construction, table relevance matching, summary formatting
│   ├── sql_validator.py        # Static read-only SQL validator & markdown fence cleaner
│   └── llm.py                  # Lazy Gemini client with secrets/env fallback & error handling
├── utils/
│   ├── config.py               # Supported databases and default limits/model settings
│   └── constant.py             # UI labels and dynamic status messages
├── tests/
│   └── test_phase1.py          # Unit tests for SQL validation, schema inspection, and table matching
├── .streamlit/secrets.toml     # Local secrets (not committed)
├── requirements.txt            # Pinned Python dependencies
└── README.md
```

---

## Architecture overview

1. **UI (`app.py`):** Manages explicit database connection state, displays inspected schema, renders/edits SQL, and displays query results and summaries.
2. **Database & Schema Layer (`services/connect.py`, `services/schema.py`):** Caches SQLAlchemy engines via `@st.cache_resource` and inspects tables, column types, primary keys, and foreign keys across PostgreSQL, MySQL, and SQLite.
3. **LLM Layer (`services/llm.py`, `services/services.py`):** Selects relevant tables (including foreign-key related tables) and calls Gemini to generate SQL and summarize bounded query result samples.
4. **SQL Safety Layer (`services/sql_validator.py`):** Lexes and validates queries prior to execution to enforce single-statement, read-only `SELECT`/`WITH` execution.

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

# Optional overrides (defaults shown below)
GEMINI_MODEL = "gemini-2.0-flash"
MAXTOKEN = 1024
TEMPERATURE = 0.2
```

Alternatively, you can provide the same keys as environment variables or in a local `.env` file. Database URLs are entered directly in the sidebar when connecting:

- **PostgreSQL:** `postgresql+psycopg2://username:password@host:port/dbname`
- **MySQL:** `mysql+pymysql://username:password@host:port/dbname`
- **SQLite:** `sqlite:///path/to/database.db`

---

## Running the app

```bash
streamlit run app.py
```

Open the URL printed by Streamlit (typically `http://localhost:8501`).

---

## Running tests

```bash
python -m unittest discover -s tests -v
```

---

## Security & operational notes

- Never commit `.streamlit/secrets.toml`, `.env`, or database credentials.
- Static SQL validation blocks destructive statements and multi-statement queries, but in production you should also:
  - Connect using a **read-only database user/role**
  - Enforce server-side statement timeouts
  - Monitor and audit executed queries

---

## Troubleshooting

- **Database connection fails:** Verify the SQLAlchemy URL format, credentials, network access, and that the required driver (`psycopg2-binary` for PostgreSQL, `PyMySQL` for MySQL) is installed.
- **Gemini authentication failed:** Confirm `GEMINI_API_KEY` is set in `.streamlit/secrets.toml` or your environment variables.
- **Query blocked by safety check:** Only single read-only `SELECT` (or `WITH ... SELECT`) queries are allowed.

---

## License & acknowledgements

- Provided as-is for demonstration and internal tooling. Add a `LICENSE` file appropriate for your project.
- Acknowledgements: Google Gemini API, Streamlit, SQLAlchemy.

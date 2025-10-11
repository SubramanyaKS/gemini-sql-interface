# Text-to-SQL — Gemini + Streamlit + RDB

A compact, production-minded Streamlit application that converts natural-language questions into SQL using Google's Gemini API and executes safe, read-mostly queries against a Relational database. The app is designed for experimentation, demos, and as a starting point for integrating LLM-driven SQL generation into internal tools.

---

## Key features

- Convert natural language to SQL via Gemini
- Preview and edit generated SQL before execution
- Inspect database schema (tables, columns)
- Execute queries and display results in a table
- Basic safeguards to block destructive SQL (DELETE, DROP, TRUNCATE, ALTER, etc.)
- Configurable via Streamlit secrets / environment variables

---

## Project structure (top-level)

- app.py — Streamlit application entry point (UI + orchestration)
- requirements.txt — pinned Python dependencies
- .streamlit/secrets.toml — local secrets (API keys, DB connection string) — not committed
- README.md — this document

(If you add modules they typically live alongside app.py or under a src/ package, e.g. db.py, sql_generator.py, utils.py.)

---

## Architecture overview

1. UI (Streamlit): collect user prompt and show SQL suggestions / results.
2. LLM layer (Gemini): translate natural language to SQL using a constrained system prompt and schema information.
3. SQL safety layer: simple static checks to prevent execution of destructive statements.
4. Database layer (Postgres): execute allowed queries and return results for display.

---

## Prerequisites

- Python 3.10+
- Access to a PostgreSQL database
- Gemini API key and model name
- Windows machine (development & run instructions shown below)

---

## Installation

1. Clone the repository
```bash
git clone https://github.com/SubramanyaKS/gemini-sql-interface.git
cd text-to-sql
```

2. Create and activate a virtual environment (Windows)
- PowerShell:
```powershell
python -m venv .venv
.venv\Scripts\Activate
```
- CMD:
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

3. Install dependencies
```bash
pip install -r requirements.txt
```

---

## Configuration

Create a file at .streamlit/secrets.toml (do NOT commit this file). Example:

```toml
GEMINI_API_KEY = "your-gemini-api-key"
GEMINI_MODEL = "gemini-pro-model"   # or appropriate model id
POSTGRES_URL = "postgresql://user:password@host:port/database"
```

The app reads these values via Streamlit's st.secrets. Alternatively set environment variables with equivalent names if preferred.

---

## Running the app

```bash
streamlit run app.py
```

Open the URL printed by Streamlit (typically http://localhost:8501).

---

## Security & operational notes

- Treat .streamlit/secrets.toml and any credentials as sensitive — do not commit them.
- The project includes basic static blocking of destructive SQL, but you should not rely on this alone in production. Consider:
  - Running the app against a read-only database role
  - Implementing parameterized query execution and query timeouts
  - Adding limits on returned rows and query runtime
- Monitor and audit logs if user-provided SQL is executed.

---

## Development tips

- Add unit tests for SQL generation and safety checks.
- Keep model prompts and schema extraction logic in separate modules to make testing easier.
- Use a linter (flake8/ruff) and type checking (mypy) for maintainability.

---

## Troubleshooting

- "Cannot connect to Postgres": verify POSTGRES_URL, network access, and DB credentials.
- "Gemini authentication failed": confirm GEMINI_API_KEY and GEMINI_MODEL in secrets.toml.
- Slow responses: LLM latency is expected — consider caching schema and previous model outputs.

---

## Contributing

1. Fork the repo
2. Create a feature branch
3. Add tests and documentation for changes
4. Open a pull request with a concise description

---

## License & acknowledgements

- This repository is provided as-is for demonstration purposes. Add a LICENSE file appropriate for your project.
- Acknowledgements: Google Gemini API, Streamlit, PostgreSQL.
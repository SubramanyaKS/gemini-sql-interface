# Contributing to Text-to-SQL Explorer

Thank you for your interest in contributing! This guide explains how to set up the project locally, follow the codebase structure, and submit a pull request.

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md).

---

## Development Setup

1. **Fork and clone** the repository:
   ```bash
   git clone https://github.com/SubramanyaKS/gemini-sql-interface.git
   cd text-to-sql
   ```

2. **Create and activate a virtual environment:**
   - **PowerShell (Windows):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   - **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure local secrets (do NOT commit):**
   Create `.streamlit/secrets.toml` (or set environment variables in `.env`):
   ```toml
   GEMINI_API_KEY = "your-gemini-api-key"
   GEMINI_MODEL = "gemini-2.5-flash"
   MAXTOKEN = 2048
   TEMPERATURE = 0.2
   ```

5. **Run the app locally:**
   ```bash
   streamlit run app.py
   ```

---

## Project Architecture

Keep business logic cleanly separated from Streamlit UI code so it remains unit-testable:

- `app.py` — Slim Streamlit entry point and tab orchestration
- `ui/` — Streamlit UI modules (`sidebar.py`, `workspace.py`, `scratchpad.py`, `schema_explorer.py`, `helpers.py`)
- `services/` — Core logic (`connect.py`, `schema.py`, `llm.py`, `services.py`, `sql_validator.py`, `charts.py`, `storage.py`)
- `utils/` — Configuration defaults and UI constants (`config.py`, `constant.py`)
- `tests/` — `unittest` suites covering validation, schema inspection, LLM helpers, charts, and persistence

---

## Security & Quality Guidelines

- **Read-only safety first:** Never weaken `services/sql_validator.py` or DB-level read-only enforcement in `services/connect.py`.
- **No secrets in commits:** Never commit `.streamlit/secrets.toml`, `.env`, `.local_data/`, or database credentials.
- **Cross-DB compatibility:** Schema and query features should work across **PostgreSQL**, **MySQL**, and **SQLite** using SQLAlchemy abstractions.
- **Add tests:** Include unit tests under `tests/` for any new service logic or bug fix.

---

## Running Checks Before Opening a PR

Run the same checks enforced by GitHub Actions CI:

```bash
python -m py_compile app.py services/*.py ui/*.py utils/*.py
python -m unittest discover -s tests -v
```

---

## Pull Request Process

1. Create a descriptive branch from `main` (e.g., `feat/export-excel` or `fix/mysql-schema-quoting`).
2. Keep commits focused and well-described.
3. Update `README.md` if you add user-facing features or configuration options.
4. Open a pull request using the PR template and link any related issue.

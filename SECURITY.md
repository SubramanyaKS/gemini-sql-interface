# Security Policy

## Supported Versions

Security fixes are applied to the latest commit on the `main` branch.

| Version / Branch | Supported |
| ---------------- | --------- |
| `main` (latest)  | Yes       |
| Older commits    | No        |

---

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues or pull requests.

Instead, report them privately by:
1. Using GitHub's **Private Vulnerability Reporting** feature on the repository's **Security** tab (`Security → Advisories → Report a vulnerability`), or
2. Contacting the repository maintainer directly via their GitHub profile.

Please include:
- A clear description of the vulnerability and its potential impact
- Steps to reproduce or a minimal proof-of-concept (redact any real API keys or database credentials)
- Affected component(s) (e.g., `services/sql_validator.py`, `services/connect.py`, `services/storage.py`)

We aim to acknowledge reports within **72 hours** and provide a timeline or fix as quickly as possible.

---

## Security Architecture & Best Practices

Text-to-SQL Explorer includes multiple defense-in-depth layers, and operators should pair them with sound database hygiene:

- **Static SQL Validation (`services/sql_validator.py`):** Blocks non-`SELECT`/`WITH` statements, multi-statement queries, and destructive/admin SQL keywords before execution.
- **Database-Level Read-Only & Timeouts (`services/connect.py`):** Enforces `SET TRANSACTION READ ONLY` + `SET LOCAL statement_timeout` (PostgreSQL), `SET TRANSACTION READ ONLY` + `max_execution_time` (MySQL), and `PRAGMA query_only = ON` + progress-handler deadline aborts (SQLite).
- **Credential Handling:** Saved connection profiles in `.local_data/state.json` never store database passwords. Keep `.streamlit/secrets.toml`, `.env`, and `.local_data/` out of version control.
- **Production Recommendations:**
  - Always connect using a **dedicated read-only database user/role** with least-privilege table grants.
  - Keep *"Include sample rows in prompt"* disabled when querying databases containing PII or regulated data.
  - Run behind authentication/TLS when deploying beyond `localhost`.

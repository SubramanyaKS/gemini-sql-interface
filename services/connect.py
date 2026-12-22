import hashlib
from pathlib import Path
import tempfile
import time
from typing import Any

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL

from utils.config import DEFAULT_QUERY_TIMEOUT_SECONDS


@st.cache_resource(show_spinner=False)
def get_engine(db_url: str) -> Engine:
    """Create and cache a SQLAlchemy Engine for the given database URL."""
    return create_engine(db_url, pool_pre_ping=True)


def test_connection(engine: Engine) -> None:
    """Verify the database engine can establish a working connection."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def execute_readonly_query(
    engine: Engine,
    sql: str,
    max_rows: int,
    timeout_seconds: float = DEFAULT_QUERY_TIMEOUT_SECONDS,
) -> tuple[list[tuple[Any, ...]], list[str], bool, float]:
    """Execute a SQL query inside a DB-enforced read-only context with a timeout.

    Returns:
        (rows, columns, truncated, elapsed_ms)
    """
    dialect = engine.dialect.name.lower()
    timeout_ms = max(1, int(timeout_seconds * 1000))
    start_time = time.perf_counter()

    with engine.connect() as conn:
        if dialect == "postgresql":
            with conn.begin():
                conn.execute(text("SET TRANSACTION READ ONLY"))
                conn.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
                res = conn.execute(text(sql))
                rows = [tuple(r) for r in res.fetchmany(max_rows + 1)]
                columns = list(res.keys())
        elif dialect == "mysql":
            try:
                conn.execute(text(f"SET SESSION max_execution_time = {timeout_ms}"))
            except Exception:
                pass
            try:
                conn.execute(text("SET TRANSACTION READ ONLY"))
                with conn.begin():
                    res = conn.execute(text(sql))
                    rows = [tuple(r) for r in res.fetchmany(max_rows + 1)]
                    columns = list(res.keys())
            finally:
                try:
                    conn.execute(text("SET SESSION max_execution_time = 0"))
                except Exception:
                    pass
        elif dialect == "sqlite":
            deadline = time.monotonic() + max(0.05, float(timeout_seconds))
            raw_conn = conn.connection.driver_connection

            def _check_timeout() -> int:
                return 1 if time.monotonic() > deadline else 0

            if hasattr(raw_conn, "set_progress_handler"):
                raw_conn.set_progress_handler(_check_timeout, 10_000)
            conn.execute(text("PRAGMA query_only = ON"))
            try:
                res = conn.execute(text(sql))
                rows = [tuple(r) for r in res.fetchmany(max_rows + 1)]
                columns = list(res.keys())
            finally:
                if hasattr(raw_conn, "set_progress_handler"):
                    raw_conn.set_progress_handler(None, 0)
                try:
                    conn.execute(text("PRAGMA query_only = OFF"))
                except Exception:
                    pass
        else:
            res = conn.execute(text(sql))
            rows = [tuple(r) for r in res.fetchmany(max_rows + 1)]
            columns = list(res.keys())

    elapsed_ms = (time.perf_counter() - start_time) * 1000.0
    truncated = len(rows) > max_rows
    if truncated:
        rows = rows[:max_rows]

    return rows, columns, truncated, elapsed_ms


def explain_readonly_query(
    engine: Engine,
    sql: str,
    timeout_seconds: float = DEFAULT_QUERY_TIMEOUT_SECONDS,
) -> tuple[str, list[tuple[Any, ...]], list[str]]:
    """Run a dialect-appropriate read-only EXPLAIN on a validated SELECT/WITH query.

    Returns:
        (formatted_plan_text, rows, columns)
    """
    clean_sql = sql.strip().rstrip(";").strip()
    dialect = engine.dialect.name.lower()

    if dialect == "sqlite":
        explain_sql = f"EXPLAIN QUERY PLAN {clean_sql}"
    elif dialect == "postgresql":
        explain_sql = f"EXPLAIN (FORMAT TEXT) {clean_sql}"
    else:
        explain_sql = f"EXPLAIN {clean_sql}"

    rows, columns, _, _ = execute_readonly_query(
        engine,
        explain_sql,
        max_rows=200,
        timeout_seconds=timeout_seconds,
    )

    if len(columns) == 1:
        plan_text = "\n".join(str(r[0]) for r in rows)
    else:
        header = " | ".join(str(c) for c in columns)
        body = "\n".join(" | ".join(str(v) for v in r) for r in rows)
        plan_text = f"{header}\n{body}" if body else header

    return plan_text, rows, columns


def get_placeholder(option: str) -> str:
    if option == "MySQL":
        return "mysql+pymysql://username:password@host:port/dbname"
    if option == "PostgreSQL":
        return "postgresql+psycopg2://username:password@host:port/dbname"
    return "sqlite:///path/to/database.db"


def get_default_port(option: str) -> int:
    if option == "MySQL":
        return 3306
    return 5432


def build_db_url(
    option: str,
    host: str = "",
    port: int | None = None,
    username: str = "",
    password: str = "",
    database: str = "",
    sqlite_path: str = "",
) -> str:
    """Safely construct a SQLAlchemy connection URL from structured form fields."""
    if option == "SQLite":
        path = sqlite_path.strip()
        if not path:
            raise ValueError("Please provide a SQLite database file path.")
        if path.startswith("sqlite:///"):
            return path
        return f"sqlite:///{Path(path).as_posix()}"

    driver = "postgresql+psycopg2" if option == "PostgreSQL" else "mysql+pymysql"
    if not host.strip() or not database.strip():
        raise ValueError("Host and Database name are required.")

    url_obj = URL.create(
        drivername=driver,
        username=username.strip() or None,
        password=password or None,
        host=host.strip(),
        port=int(port) if port else get_default_port(option),
        database=database.strip(),
    )
    return url_obj.render_as_string(hide_password=False)


def save_uploaded_sqlite(file_bytes: bytes, filename: str = "uploaded.db") -> str:
    """Persist uploaded SQLite bytes to a deterministic temp file and return a SQLAlchemy URL."""
    if not file_bytes:
        raise ValueError("Uploaded SQLite file is empty.")

    digest = hashlib.sha256(file_bytes).hexdigest()[:12]
    safe_name = Path(filename).name.replace(" ", "_") or "uploaded.db"
    upload_dir = Path(tempfile.gettempdir()) / "text_to_sql_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    target_path = upload_dir / f"{digest}_{safe_name}"
    if not target_path.exists():
        target_path.write_bytes(file_bytes)

    return f"sqlite:///{target_path.resolve().as_posix()}"

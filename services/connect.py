import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL


@st.cache_resource(show_spinner=False)
def get_engine(db_url: str) -> Engine:
    """Create and cache a SQLAlchemy Engine for the given database URL."""
    return create_engine(db_url, pool_pre_ping=True)


def test_connection(engine: Engine) -> None:
    """Verify the database engine can establish a working connection."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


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
        return f"sqlite:///{path}"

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

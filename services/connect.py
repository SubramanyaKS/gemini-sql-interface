import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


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

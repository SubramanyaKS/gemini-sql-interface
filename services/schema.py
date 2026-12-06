from typing import Any

import pandas as pd
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def extract_schema(engine: Engine) -> dict[str, dict[str, Any]]:
    """Extract tables, columns (with types), primary keys, and foreign keys
    using SQLAlchemy's dialect-agnostic Inspector (PostgreSQL, MySQL, SQLite).
    """
    inspector = inspect(engine)
    schema_dict: dict[str, dict[str, Any]] = {}

    for table_name in inspector.get_table_names():
        columns = inspector.get_columns(table_name)
        pk_constraint = inspector.get_pk_constraint(table_name) or {}
        primary_keys = pk_constraint.get("constrained_columns") or []
        foreign_keys = inspector.get_foreign_keys(table_name) or []

        schema_dict[table_name] = {
            "columns": [
                {
                    "name": col["name"],
                    "type": str(col["type"]),
                    "nullable": col.get("nullable", True),
                }
                for col in columns
            ],
            "primary_keys": list(primary_keys),
            "foreign_keys": [
                {
                    "constrained_columns": fk.get("constrained_columns") or [],
                    "referred_table": fk.get("referred_table"),
                    "referred_columns": fk.get("referred_columns") or [],
                }
                for fk in foreign_keys
                if fk.get("referred_table")
            ],
        }

    return schema_dict


def fetch_sample_rows(
    engine: Engine, table_name: str, limit: int = 3
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Fetch a small sample of rows from a table using dialect-safe quoting."""
    quoted_table = engine.dialect.identifier_preparer.quote(table_name)
    query = text(f"SELECT * FROM {quoted_table} LIMIT :row_limit")
    with engine.connect() as conn:
        res = conn.execute(query, {"row_limit": limit})
        columns = list(res.keys())
        rows = [tuple(row) for row in res.fetchall()]
    return columns, rows


def generate_schema_prompt(
    relevant_tables: list[str],
    schema: dict[str, dict[str, Any]],
    sample_rows: dict[str, list[tuple[Any, ...]]] | None = None,
) -> str:
    """Format selected tables, column types, PKs, FKs, and optional sample rows."""
    schema_lines: list[str] = []

    for table in relevant_tables:
        table_info = schema.get(table)
        if not table_info:
            continue

        pk_set = set(table_info.get("primary_keys", []))
        col_parts: list[str] = []
        for col in table_info.get("columns", []):
            col_label = f"{col['name']} ({col['type']}"
            if col["name"] in pk_set:
                col_label += ", PK"
            col_label += ")"
            col_parts.append(col_label)

        schema_lines.append(f"Table: {table}")
        schema_lines.append(f"  Columns: {', '.join(col_parts)}")

        fks = table_info.get("foreign_keys", [])
        if fks:
            fk_parts = [
                f"{', '.join(fk['constrained_columns'])} -> "
                f"{fk['referred_table']}({', '.join(fk['referred_columns'])})"
                for fk in fks
            ]
            schema_lines.append(f"  Foreign Keys: {'; '.join(fk_parts)}")

        if sample_rows and table in sample_rows and sample_rows[table]:
            formatted_samples = "; ".join(str(r) for r in sample_rows[table])
            schema_lines.append(f"  Sample Rows: {formatted_samples}")

    return "\n".join(schema_lines)


def schema_to_dataframe(
    schema: dict[str, dict[str, Any]], search_term: str = ""
) -> pd.DataFrame:
    """Flatten schema metadata into a searchable DataFrame for UI display."""
    term = search_term.strip().lower()
    records: list[dict[str, Any]] = []

    for table, info in schema.items():
        pk_set = set(info.get("primary_keys", []))
        fk_map: dict[str, str] = {}
        for fk in info.get("foreign_keys", []):
            ref = f"{fk['referred_table']}({', '.join(fk['referred_columns'])})"
            for col_name in fk.get("constrained_columns", []):
                fk_map[col_name] = ref

        for col in info.get("columns", []):
            row = {
                "Table": table,
                "Column": col["name"],
                "Type": col["type"],
                "Primary Key": "Yes" if col["name"] in pk_set else "",
                "Foreign Key": fk_map.get(col["name"], ""),
            }
            if not term or (
                term in table.lower()
                or term in col["name"].lower()
                or term in col["type"].lower()
            ):
                records.append(row)

    return pd.DataFrame(
        records, columns=["Table", "Column", "Type", "Primary Key", "Foreign Key"]
    )

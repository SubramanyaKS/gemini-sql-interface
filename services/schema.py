from typing import Any

from sqlalchemy import inspect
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


def generate_schema_prompt(
    relevant_tables: list[str], schema: dict[str, dict[str, Any]]
) -> str:
    """Format selected tables, column types, PKs, and FKs for the LLM prompt."""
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

    return "\n".join(schema_lines)

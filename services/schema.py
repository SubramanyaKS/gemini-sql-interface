from typing import Any

import pandas as pd
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

_PG_SYSTEM_SCHEMAS = frozenset({"pg_catalog", "information_schema", "pg_toast"})


def list_db_schemas(engine: Engine) -> list[str]:
    """Return user-accessible schema names (primarily useful for PostgreSQL)."""
    inspector = inspect(engine)
    try:
        all_schemas = inspector.get_schema_names()
    except Exception:
        return []

    filtered = [
        s
        for s in all_schemas
        if s not in _PG_SYSTEM_SCHEMAS and not s.startswith("pg_temp")
    ]
    # Put 'public' first if available
    if "public" in filtered:
        filtered.remove("public")
        filtered.insert(0, "public")
    return filtered


def extract_schema(
    engine: Engine, schema_name: str | None = None
) -> dict[str, dict[str, Any]]:
    """Extract tables, columns (with types), primary keys, and foreign keys
    using SQLAlchemy's dialect-agnostic Inspector (PostgreSQL, MySQL, SQLite).
    """
    inspector = inspect(engine)
    schema_dict: dict[str, dict[str, Any]] = {}

    for table_name in inspector.get_table_names(schema=schema_name):
        columns = inspector.get_columns(table_name, schema=schema_name)
        pk_constraint = (
            inspector.get_pk_constraint(table_name, schema=schema_name) or {}
        )
        primary_keys = pk_constraint.get("constrained_columns") or []
        foreign_keys = (
            inspector.get_foreign_keys(table_name, schema=schema_name) or []
        )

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
    engine: Engine,
    table_name: str,
    limit: int = 3,
    schema_name: str | None = None,
) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Fetch a small sample of rows from a table using dialect-safe quoting."""
    preparer = engine.dialect.identifier_preparer
    quoted_table = preparer.quote(table_name)
    if schema_name:
        quoted_table = f"{preparer.quote(schema_name)}.{quoted_table}"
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
    schema_name: str | None = None,
) -> str:
    """Format selected tables, column types, PKs, FKs, and optional sample rows."""
    schema_lines: list[str] = []
    if schema_name and schema_name != "public":
        schema_lines.append(f"Active Schema: {schema_name} (qualify tables as {schema_name}.table_name)")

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


def _escape_dot(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("<", "\\<")
        .replace(">", "\\>")
        .replace("|", "\\|")
    )


def generate_er_graphviz(schema: dict[str, dict[str, Any]]) -> str:
    """Generate a Graphviz DOT Entity-Relationship diagram from schema metadata."""
    lines = [
        "digraph ER {",
        '  graph [rankdir=LR, splines=ortho, pad=0.3, nodesep=0.5, ranksep=0.8, bgcolor="transparent"];',
        '  node [shape=record, fontname="Helvetica", fontsize=10, style="filled", fillcolor="#1e293b", fontcolor="#f8fafc", color="#475569"];',
        '  edge [fontname="Helvetica", fontsize=9, color="#60a5fa", fontcolor="#94a3b8", arrowhead=crow, arrowtail=none];',
    ]

    for table, info in schema.items():
        pk_set = set(info.get("primary_keys", []))
        fk_cols = {
            c
            for fk in info.get("foreign_keys", [])
            for c in fk.get("constrained_columns", [])
        }
        col_rows: list[str] = []
        for col in info.get("columns", []):
            badges: list[str] = []
            if col["name"] in pk_set:
                badges.append("PK")
            if col["name"] in fk_cols:
                badges.append("FK")
            prefix = f"[{'/'.join(badges)}] " if badges else ""
            col_rows.append(
                f"{_escape_dot(prefix + col['name'])} : {_escape_dot(col['type'])}"
            )

        body = "\\l".join(col_rows) + "\\l" if col_rows else ""
        label = f"{{{_escape_dot(table)}|{body}}}"
        lines.append(f'  "{_escape_dot(table)}" [label="{label}"];')

    for table, info in schema.items():
        for fk in info.get("foreign_keys", []):
            ref_table = fk.get("referred_table")
            if ref_table and ref_table in schema:
                src_cols = ", ".join(fk.get("constrained_columns", []))
                dst_cols = ", ".join(fk.get("referred_columns", []))
                edge_label = _escape_dot(f"{src_cols} -> {dst_cols}")
                lines.append(
                    f'  "{_escape_dot(table)}" -> "{_escape_dot(ref_table)}" [xlabel="{edge_label}"];'
                )

    lines.append("}")
    return "\n".join(lines)

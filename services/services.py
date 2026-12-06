import re
from typing import Any


def _identifier_matches(identifier: str, question_lower: str) -> bool:
    name = identifier.lower()
    if not name:
        return False
    if len(name) < 3:
        return bool(re.search(rf"\b{re.escape(name)}\b", question_lower))
    return bool(re.search(rf"\b{re.escape(name)}", question_lower))


def generate_instruction(option: str, schema_text: str) -> str:
    return (
        f"You are a {option} SQL expert. Convert the user's natural language question "
        f"into a single, accurate, read-only {option} SELECT query using only the tables "
        f"and columns defined in the schema below.\n\n"
        f"Schema:\n{schema_text}\n\n"
        "Rules:\n"
        "- Return ONLY the raw SQL query with no markdown fences, comments, or explanation.\n"
        "- Only generate read-only SELECT (or WITH ... SELECT) statements.\n"
        "- Never use DROP, DELETE, UPDATE, INSERT, ALTER, TRUNCATE, CREATE, or any data-modifying command."
    )


def get_relevant_tables(
    question: str, schema: dict[str, Any]
) -> list[str]:
    """Select tables whose name or columns match the question (case-insensitive),
    plus any tables linked via foreign keys. Falls back to all tables if none match.
    """
    question_lower = question.lower()
    matched: set[str] = set()

    for table, table_info in schema.items():
        if _identifier_matches(table, question_lower):
            matched.add(table)
            continue

        # Support both rich schema dicts and legacy list[str] column lists
        if isinstance(table_info, dict):
            col_names = [col["name"] for col in table_info.get("columns", [])]
        else:
            col_names = list(table_info)

        if any(_identifier_matches(col, question_lower) for col in col_names):
            matched.add(table)

    if not matched:
        return list(schema.keys())

    # Include foreign-key referenced tables so JOINs have complete context
    expanded = set(matched)
    for table in list(matched):
        table_info = schema.get(table)
        if isinstance(table_info, dict):
            for fk in table_info.get("foreign_keys", []):
                ref_table = fk.get("referred_table")
                if ref_table in schema:
                    expanded.add(ref_table)

    return [table for table in schema if table in expanded]


def format_result_for_summary(
    rows: list[Any], columns: list[str], total_fetched: int, sample_limit: int
) -> str:
    """Format a bounded sample of query results for LLM summarization."""
    sample_rows = rows[:sample_limit]
    lines = [
        f"Columns: {', '.join(str(c) for c in columns)}",
        f"Rows shown to summarizer: {len(sample_rows)} (total returned: {total_fetched})",
        "Sample rows:",
    ]
    for row in sample_rows:
        lines.append(str(tuple(row)))
    return "\n".join(lines)

import re
from typing import Any


def _identifier_matches(identifier: str, question_lower: str) -> bool:
    name = identifier.lower()
    if not name:
        return False
    if len(name) < 3:
        return bool(re.search(rf"\b{re.escape(name)}\b", question_lower))
    return bool(re.search(rf"\b{re.escape(name)}", question_lower))


def generate_instruction(
    option: str,
    schema_text: str,
    previous_question: str | None = None,
    previous_sql: str | None = None,
) -> str:
    context_block = ""
    if previous_question and previous_sql:
        context_block = (
            "\n\nPrevious conversation context (the user may be asking a follow-up):\n"
            f"- Previous question: {previous_question}\n"
            f"- Previous SQL: {previous_sql}\n"
        )

    return (
        f"You are a {option} SQL expert. Convert the user's natural language question "
        f"into a single, accurate, read-only {option} SELECT query using only the tables "
        f"and columns defined in the schema below.\n\n"
        f"Schema:\n{schema_text}"
        f"{context_block}\n"
        "Rules:\n"
        "- Return ONLY the raw SQL query with no markdown fences, comments, or explanation.\n"
        "- Only generate read-only SELECT (or WITH ... SELECT) statements.\n"
        "- Never use DROP, DELETE, UPDATE, INSERT, ALTER, TRUNCATE, CREATE, or any data-modifying command."
    )


def generate_fix_instruction(option: str, schema_text: str) -> str:
    return (
        f"You are a {option} SQL debugging expert. Fix the failing {option} SQL query "
        f"based on the database error message and schema below.\n\n"
        f"Schema:\n{schema_text}\n\n"
        "Rules:\n"
        "- Return ONLY the corrected raw SQL query with no markdown fences or explanation.\n"
        "- Only return a single read-only SELECT (or WITH ... SELECT) query."
    )


def build_fix_prompt(question: str, failed_sql: str, error_message: str) -> str:
    return (
        f"Original user question: {question}\n\n"
        f"Failed SQL:\n{failed_sql}\n\n"
        f"Database error:\n{error_message}\n\n"
        "Provide the corrected SQL query."
    )


def generate_explain_instruction(option: str) -> str:
    return (
        f"You are a helpful {option} SQL tutor. Explain what the given SQL query does "
        "in clear, plain English using short bullet points (tables used, filters, joins, "
        "aggregations, and sorting). Keep it concise."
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

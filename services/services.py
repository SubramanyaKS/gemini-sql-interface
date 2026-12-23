from datetime import datetime
import json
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


def generate_optimize_instruction(option: str, schema_text: str) -> str:
    return (
        f"You are a senior {option} database performance engineer. Analyze the SQL query, "
        f"its execution plan, and the table schema below.\n\n"
        f"Schema:\n{schema_text}\n\n"
        "Provide concise, actionable advice in short bullet points:\n"
        "1. Key bottlenecks observed in the execution plan (e.g., full table scans, sorts, joins).\n"
        "2. Recommended indexes (include exact CREATE INDEX statements if helpful).\n"
        "3. Query rewrite suggestions (only if they meaningfully improve performance).\n"
        "If the query is already optimal for the schema, say so briefly."
    )


def build_optimize_prompt(sql: str, plan_text: str) -> str:
    return (
        f"SQL Query:\n{sql}\n\n"
        f"Execution Plan:\n{plan_text}\n\n"
        "Analyze performance and suggest optimizations."
    )


def generate_starter_questions_instruction(option: str, schema_text: str) -> str:
    return (
        f"You are a data analyst helping a user explore a {option} database. "
        f"Given the schema below, suggest 4 diverse, insightful natural-language questions "
        f"that showcase aggregations, joins, filtering, or trends.\n\n"
        f"Schema:\n{schema_text}\n\n"
        "Rules:\n"
        "- Return ONLY a JSON array of 4 short question strings (no markdown fences or extra prose).\n"
        "- Keep each question under 12 words."
    )


def parse_starter_questions(raw_text: str, max_items: int = 4) -> list[str]:
    """Parse Gemini's JSON array (or fallback bulleted/numbered list) into clean questions."""
    if not raw_text:
        return []
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()][:max_items]
    except json.JSONDecodeError:
        pass

    # Fallback: parse line-by-line bulleted or numbered lists
    questions: list[str] = []
    for line in cleaned.splitlines():
        item = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip().strip('"').strip("'")
        if item:
            questions.append(item)
    return questions[:max_items]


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


def _escape_md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def build_markdown_report(
    question: str,
    sql: str,
    db_type: str,
    df: Any,
    summary: str,
    elapsed_ms: float,
    max_preview_rows: int = 25,
) -> str:
    """Build a shareable Markdown report bundling question, SQL, summary, and results."""
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    row_count = len(df)
    columns = [str(c) for c in getattr(df, "columns", [])]

    lines = [
        "# Text-to-SQL Query Report",
        "",
        f"- **Generated:** {generated_at}",
        f"- **Database:** {db_type or 'SQL'}",
        f"- **Rows Returned:** {row_count}",
        f"- **Columns:** {len(columns)}",
        f"- **Execution Time:** {elapsed_ms:.1f} ms",
        "",
    ]

    if question and question.strip():
        lines.extend(["## Question", "", question.strip(), ""])

    lines.extend(["## SQL Query", "", "```sql", sql.strip(), "```", ""])

    if summary and summary.strip():
        lines.extend(["## AI Summary", "", summary.strip(), ""])

    lines.append("## Results")
    lines.append("")

    if row_count == 0 or not columns:
        lines.append("_Query returned 0 rows._")
    else:
        preview_df = df.head(max_preview_rows)
        header = "| " + " | ".join(_escape_md_cell(c) for c in columns) + " |"
        divider = "| " + " | ".join("---" for _ in columns) + " |"
        lines.append(header)
        lines.append(divider)
        for row in preview_df.itertuples(index=False, name=None):
            lines.append(
                "| " + " | ".join(_escape_md_cell(v) for v in row) + " |"
            )
        if row_count > max_preview_rows:
            lines.append("")
            lines.append(
                f"_Showing first {max_preview_rows} of {row_count} rows._"
            )

    lines.append("")
    return "\n".join(lines)

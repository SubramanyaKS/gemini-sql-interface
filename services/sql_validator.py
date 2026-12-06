import re

FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "REPLACE",
        "MERGE",
        "GRANT",
        "REVOKE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "LOCK",
        "SET",
        "PRAGMA",
        "ATTACH",
        "DETACH",
        "VACUUM",
        "COPY",
        "INTO",
    }
)

ALLOWED_START_KEYWORDS = frozenset({"SELECT", "WITH"})

_FENCE_PATTERN = re.compile(
    r"```(?:sql)?\s*(.*?)\s*```", re.IGNORECASE | re.DOTALL
)


def clean_sql_output(raw_text: str) -> str:
    """Extract clean SQL from raw LLM output, stripping markdown code fences."""
    if not raw_text:
        return ""
    text = raw_text.strip()
    match = _FENCE_PATTERN.search(text)
    if match:
        return match.group(1).strip()
    return text.replace("```sql", "").replace("```", "").strip()


def _strip_comments_and_literals(sql: str) -> str:
    """Replace SQL comments, string literals, and quoted identifiers with spaces
    so keyword and semicolon checks only inspect executable SQL syntax.
    """
    result: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        # Single-line comment: -- ...
        if ch == "-" and nxt == "-":
            i += 2
            while i < n and sql[i] != "\n":
                i += 1
            result.append(" ")
            continue

        # Block comment: /* ... */
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
            result.append(" ")
            continue

        # Single-quoted string literal: '...' (with '' escape)
        if ch == "'":
            i += 1
            while i < n:
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            result.append(" ")
            continue

        # Double-quoted or backtick-quoted identifier: "..." or `...`
        if ch in ('"', "`"):
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            result.append(" ")
            continue

        result.append(ch)
        i += 1

    return "".join(result)


def validate_readonly_sql(raw_sql: str) -> tuple[bool, str]:
    """Validate that a SQL query is a single read-only SELECT/WITH statement.

    Returns:
        (True, cleaned_sql) if valid, or (False, error_message) if blocked.
    """
    cleaned = clean_sql_output(raw_sql)
    if not cleaned:
        return False, "SQL query is empty."

    sanitized = _strip_comments_and_literals(cleaned).strip()
    if not sanitized:
        return False, "SQL query contains no executable statements."

    # Allow at most one optional trailing semicolon; reject multi-statement queries
    without_trailing_semi = sanitized.rstrip(";").strip()
    if ";" in without_trailing_semi:
        return (
            False,
            "Multiple SQL statements are not allowed. Please run a single SELECT query.",
        )

    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", without_trailing_semi)
    if not tokens:
        return False, "Could not parse any SQL keywords from the query."

    first_keyword = tokens[0].upper()
    if first_keyword not in ALLOWED_START_KEYWORDS:
        return (
            False,
            f"Only read-only SELECT queries are allowed (query starts with '{first_keyword}').",
        )

    for token in tokens:
        upper = token.upper()
        if upper in FORBIDDEN_KEYWORDS:
            return (
                False,
                f"Blocked potentially unsafe SQL keyword: '{upper}'. Only read-only queries are permitted.",
            )

    return True, cleaned

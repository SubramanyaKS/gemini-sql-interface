import unittest

from sqlalchemy import create_engine, text

from services.schema import extract_schema, generate_schema_prompt
from services.services import format_result_for_summary, get_relevant_tables
from services.sql_validator import clean_sql_output, validate_readonly_sql


class TestSqlValidator(unittest.TestCase):
    def test_valid_select(self):
        ok, sql = validate_readonly_sql("SELECT id, name FROM users WHERE active = 1;")
        self.assertTrue(ok)
        self.assertEqual(sql, "SELECT id, name FROM users WHERE active = 1;")

    def test_valid_cte_with_fences_and_prose(self):
        raw = (
            "Here is the query:\n"
            "```sql\n"
            "WITH top_orders AS (SELECT user_id, SUM(total) AS s FROM orders GROUP BY user_id)\n"
            "SELECT * FROM top_orders ORDER BY s DESC LIMIT 10\n"
            "```"
        )
        ok, sql = validate_readonly_sql(raw)
        self.assertTrue(ok)
        self.assertTrue(sql.startswith("WITH top_orders"))

    def test_allows_keywords_in_strings_comments_and_column_names(self):
        query = """
        -- This comment mentions DROP TABLE and DELETE
        SELECT id, updated_at, deleted_flag, 'DELETE FROM users' AS label
        FROM audit_logs
        WHERE action != 'DROP'
        """
        ok, _ = validate_readonly_sql(query)
        self.assertTrue(ok)

    def test_blocks_destructive_statements(self):
        dangerous_queries = [
            "DELETE FROM users WHERE id = 1",
            "DROP TABLE users",
            "UPDATE users SET active = 0",
            "INSERT INTO users (name) VALUES ('x')",
            "ALTER TABLE users ADD COLUMN x INT",
            "TRUNCATE TABLE users",
            "PRAGMA table_info(users)",
            "SELECT * INTO backup_users FROM users",
            "SELECT * FROM users; DROP TABLE users;",
            "WITH cte AS (DELETE FROM users RETURNING *) SELECT * FROM cte",
        ]
        for q in dangerous_queries:
            with self.subTest(query=q):
                ok, err = validate_readonly_sql(q)
                self.assertFalse(ok, f"Expected query to be blocked: {q}")
                self.assertTrue(len(err) > 0)

    def test_empty_query(self):
        ok, _ = validate_readonly_sql("   -- only a comment   ")
        self.assertFalse(ok)
        self.assertEqual(clean_sql_output(""), "")


class TestSchemaAndServices(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE Users ("
                    "  UserId INTEGER PRIMARY KEY,"
                    "  FullName TEXT NOT NULL"
                    ")"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE Orders ("
                    "  OrderId INTEGER PRIMARY KEY,"
                    "  UserId INTEGER,"
                    "  Amount REAL,"
                    "  FOREIGN KEY(UserId) REFERENCES Users(UserId)"
                    ")"
                )
            )
            conn.execute(
                text(
                    "CREATE TABLE Unrelated ("
                    "  Id INTEGER PRIMARY KEY,"
                    "  Note TEXT"
                    ")"
                )
            )

    def tearDown(self):
        self.engine.dispose()

    def test_extract_schema_sqlite(self):
        schema = extract_schema(self.engine)
        self.assertIn("Users", schema)
        self.assertIn("Orders", schema)
        self.assertEqual(schema["Users"]["primary_keys"], ["UserId"])
        self.assertEqual(len(schema["Orders"]["foreign_keys"]), 1)
        self.assertEqual(schema["Orders"]["foreign_keys"][0]["referred_table"], "Users")

        prompt = generate_schema_prompt(["Orders", "Users"], schema)
        self.assertIn("Table: Orders", prompt)
        self.assertIn("Foreign Keys: UserId -> Users(UserId)", prompt)
        self.assertIn("UserId (INTEGER, PK)", prompt)

    def test_get_relevant_tables_case_insensitive_and_fk_expansion(self):
        schema = extract_schema(self.engine)
        relevant = get_relevant_tables("Show total amount per order", schema)
        # "amount" matches Orders; FK expansion pulls in Users; Unrelated is excluded
        self.assertIn("Orders", relevant)
        self.assertIn("Users", relevant)
        self.assertNotIn("Unrelated", relevant)

    def test_get_relevant_tables_fallback(self):
        schema = extract_schema(self.engine)
        relevant = get_relevant_tables("how many records exist overall", schema)
        self.assertEqual(set(relevant), {"Users", "Orders", "Unrelated"})

    def test_format_result_for_summary_truncates(self):
        rows = [(i, f"user_{i}") for i in range(100)]
        formatted = format_result_for_summary(rows, ["id", "name"], 100, sample_limit=5)
        self.assertIn("Rows shown to summarizer: 5 (total returned: 100)", formatted)
        self.assertIn("(4, 'user_4')", formatted)
        self.assertNotIn("(5, 'user_5')", formatted)


if __name__ == "__main__":
    unittest.main()

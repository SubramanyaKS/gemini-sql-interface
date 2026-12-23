from pathlib import Path
import tempfile
import unittest

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from services.connect import execute_readonly_query, explain_readonly_query
from services.services import (
    build_markdown_report,
    build_optimize_prompt,
    generate_optimize_instruction,
)
from services.storage import (
    append_history,
    clear_history,
    delete_bookmark,
    delete_profile,
    load_bookmarks,
    load_history,
    load_profiles,
    save_bookmark,
    save_profile,
)


class TestPhase5Hardening(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)"))
            conn.execute(
                text("INSERT INTO items (id, name) VALUES (1, 'a'), (2, 'b'), (3, 'c')")
            )

    def tearDown(self):
        self.engine.dispose()

    def test_execute_readonly_query_returns_rows_and_truncates(self):
        rows, cols, truncated, elapsed = execute_readonly_query(
            self.engine, "SELECT id, name FROM items ORDER BY id", max_rows=2
        )
        self.assertEqual(cols, ["id", "name"])
        self.assertEqual(rows, [(1, "a"), (2, "b")])
        self.assertTrue(truncated)
        self.assertGreaterEqual(elapsed, 0.0)

    def test_execute_readonly_query_enforces_db_level_readonly(self):
        # Even if someone bypasses static validation, SQLite PRAGMA query_only blocks writes
        with self.assertRaises(OperationalError):
            execute_readonly_query(
                self.engine,
                "INSERT INTO items (id, name) VALUES (99, 'blocked')",
                max_rows=10,
            )

    def test_execute_readonly_query_enforces_timeout(self):
        infinite_cte = (
            "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM cnt) "
            "SELECT COUNT(*) FROM cnt"
        )
        with self.assertRaises(OperationalError):
            execute_readonly_query(
                self.engine, infinite_cte, max_rows=10, timeout_seconds=0.1
            )

    def test_persistent_bookmarks_and_history(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            store_path = Path(tmp_dir) / "state.json"

            # Empty initial state
            self.assertEqual(load_bookmarks(store_path), [])
            self.assertEqual(load_history(store_path), [])

            # Save & reload bookmarks
            bms = save_bookmark(
                "Top Items", "List items", "SELECT * FROM items", "SQLite", store_path
            )
            self.assertEqual(len(bms), 1)
            self.assertEqual(load_bookmarks(store_path)[0]["name"], "Top Items")

            # Validation on empty bookmark name
            with self.assertRaises(ValueError):
                save_bookmark("   ", "q", "SELECT 1", "SQLite", store_path)

            # Delete bookmark
            bm_id = bms[0]["id"]
            self.assertEqual(delete_bookmark(bm_id, store_path), [])

            # History append & cap & clear
            for i in range(5):
                append_history(
                    {"question": f"q{i}", "sql": f"SELECT {i}", "status": "ok"},
                    max_items=3,
                    path=store_path,
                )
            loaded_hist = load_history(store_path)
            self.assertEqual(len(loaded_hist), 3)
            self.assertEqual(loaded_hist[0]["question"], "q4")

            clear_history(store_path)
            self.assertEqual(load_history(store_path), [])

    def test_persistent_connection_profiles(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            store_path = Path(tmp_dir) / "state.json"

            self.assertEqual(load_profiles(store_path), [])

            profiles = save_profile(
                "Local Postgres Demo",
                "PostgreSQL",
                host="localhost",
                port=5432,
                username="postgres",
                database="text_to_sql_demo",
                path=store_path,
            )
            self.assertEqual(len(profiles), 1)
            self.assertEqual(profiles[0]["host"], "localhost")
            self.assertNotIn("password", profiles[0])

            # Upsert by case-insensitive name updates existing profile
            updated = save_profile(
                "local postgres demo",
                "PostgreSQL",
                host="127.0.0.1",
                port=5433,
                username="postgres",
                database="text_to_sql_demo",
                path=store_path,
            )
            self.assertEqual(len(updated), 1)
            self.assertEqual(updated[0]["host"], "127.0.0.1")
            self.assertEqual(updated[0]["port"], 5433)

            # SQLite profile
            with_sqlite = save_profile(
                "Demo SQLite",
                "SQLite",
                sqlite_path="data/demo.db",
                path=store_path,
            )
            self.assertEqual(len(with_sqlite), 2)

            # Validation
            with self.assertRaises(ValueError):
                save_profile("", "PostgreSQL", host="localhost", database="db", path=store_path)
            with self.assertRaises(ValueError):
                save_profile("Bad", "SQLite", sqlite_path="", path=store_path)

            # Delete
            remaining = delete_profile(with_sqlite[0]["id"], store_path)
            self.assertEqual(len(remaining), 1)

    def test_explain_readonly_query_and_optimizer_prompts(self):
        plan_text, rows, cols = explain_readonly_query(
            self.engine, "SELECT id, name FROM items WHERE name = 'a';"
        )
        self.assertTrue(len(rows) >= 1)
        self.assertTrue(len(cols) >= 1)
        self.assertIn("items", plan_text.lower())

        opt_instruct = generate_optimize_instruction("PostgreSQL", "Table: items")
        self.assertIn("performance engineer", opt_instruct)
        self.assertIn("CREATE INDEX", opt_instruct)

        opt_prompt = build_optimize_prompt("SELECT * FROM items", plan_text)
        self.assertIn("Execution Plan:", opt_prompt)
        self.assertIn("SELECT * FROM items", opt_prompt)

    def test_build_markdown_report(self):
        df = pd.DataFrame(
            {
                "category": ["Books | Sci-Fi", "Games", "Music"],
                "revenue": [120.5, 300.0, 45.0],
            }
        )
        md = build_markdown_report(
            question="Revenue by category",
            sql="SELECT category, revenue FROM sales",
            db_type="PostgreSQL",
            df=df,
            summary="Games led with $300.",
            elapsed_ms=12.34,
            max_preview_rows=2,
        )
        self.assertIn("# Text-to-SQL Query Report", md)
        self.assertIn("Revenue by category", md)
        self.assertIn("```sql\nSELECT category, revenue FROM sales\n```", md)
        self.assertIn("Books \\| Sci-Fi", md)
        self.assertIn("_Showing first 2 of 3 rows._", md)

        empty_md = build_markdown_report(
            question="Empty test",
            sql="SELECT * FROM items WHERE 1=0",
            db_type="SQLite",
            df=pd.DataFrame(columns=["id", "name"]),
            summary="No rows.",
            elapsed_ms=1.0,
        )
        self.assertIn("_Query returned 0 rows._", empty_md)


if __name__ == "__main__":
    unittest.main()

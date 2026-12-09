from pathlib import Path
import tempfile
import unittest

from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from services.connect import execute_readonly_query
from services.storage import (
    append_history,
    clear_history,
    delete_bookmark,
    load_bookmarks,
    load_history,
    save_bookmark,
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


if __name__ == "__main__":
    unittest.main()

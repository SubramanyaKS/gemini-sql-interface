from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from services.connect import save_uploaded_sqlite
from services.llm import gemini_call_with_fallback
from services.services import (
    generate_starter_questions_instruction,
    parse_starter_questions,
)


class TestPhase3Features(unittest.TestCase):
    def test_parse_starter_questions_json(self):
        raw = '["Top 5 customers by spend", "Monthly sales trend", "Low stock items", "Orders by country"]'
        parsed = parse_starter_questions(raw)
        self.assertEqual(len(parsed), 4)
        self.assertEqual(parsed[0], "Top 5 customers by spend")

    def test_parse_starter_questions_fenced_and_bullets(self):
        raw_fenced = '```json\n["Q1", "Q2", "Q3"]\n```'
        self.assertEqual(parse_starter_questions(raw_fenced), ["Q1", "Q2", "Q3"])

        raw_bullets = "1. Revenue by category\n2. Top customers\n- Pending orders\n"
        self.assertEqual(
            parse_starter_questions(raw_bullets),
            ["Revenue by category", "Top customers", "Pending orders"],
        )

    def test_starter_questions_instruction(self):
        instr = generate_starter_questions_instruction("PostgreSQL", "Table: orders")
        self.assertIn("PostgreSQL", instr)
        self.assertIn("JSON array", instr)

    def test_save_uploaded_sqlite(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            conn = sqlite3.connect(tmp_path)
            conn.execute("CREATE TABLE demo (id INTEGER PRIMARY KEY, name TEXT)")
            conn.execute("INSERT INTO demo VALUES (1, 'alpha')")
            conn.commit()
            conn.close()

            raw_bytes = tmp_path.read_bytes()
            url1 = save_uploaded_sqlite(raw_bytes, "my demo.db")
            url2 = save_uploaded_sqlite(raw_bytes, "my demo.db")
            self.assertTrue(url1.startswith("sqlite:///"))
            self.assertEqual(url1, url2)

            with self.assertRaises(ValueError):
                save_uploaded_sqlite(b"", "empty.db")
        finally:
            tmp_path.unlink(missing_ok=True)

    @patch("services.llm._get_client")
    @patch("services.llm.get_config_value")
    @patch("services.llm._invoke_model")
    def test_automatic_model_fallback_on_503(
        self, mock_invoke, mock_config, mock_client
    ):
        mock_config.side_effect = lambda k, default=None: (
            "fake-key" if k == "GEMINI_API_KEY" else default
        )
        mock_client.return_value = object()
        mock_invoke.side_effect = [
            RuntimeError("503 UNAVAILABLE"),
            "SELECT 1",
        ]

        text_out, fallback_used = gemini_call_with_fallback(
            "test",
            "instruct",
            model="gemini-3.8-flash",
            fallback_model="gemini-2.5-flash-lite",
        )
        self.assertEqual(text_out, "SELECT 1")
        self.assertEqual(fallback_used, "gemini-2.5-flash-lite")
        self.assertEqual(mock_invoke.call_count, 2)


if __name__ == "__main__":
    unittest.main()

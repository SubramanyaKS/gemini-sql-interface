import unittest

import pandas as pd
from sqlalchemy import create_engine, text

from services.charts import build_altair_chart, suggest_chart_columns
from services.connect import build_db_url
from services.schema import (
    extract_schema,
    fetch_sample_rows,
    generate_schema_prompt,
    schema_to_dataframe,
)
from services.services import (
    build_fix_prompt,
    generate_explain_instruction,
    generate_fix_instruction,
    generate_instruction,
)


class TestPhase2Features(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE TABLE Products ("
                    "  ProductId INTEGER PRIMARY KEY,"
                    "  Category TEXT,"
                    "  Price REAL"
                    ")"
                )
            )
            conn.execute(
                text(
                    "INSERT INTO Products (ProductId, Category, Price) VALUES "
                    "(1, 'Books', 19.99), (2, 'Games', 49.50), (3, 'Books', 12.00)"
                )
            )

    def tearDown(self):
        self.engine.dispose()

    def test_build_db_url_variants(self):
        pg_url = build_db_url(
            "PostgreSQL",
            host="localhost",
            port=5432,
            username="admin",
            password="p@ss:word",
            database="shop",
        )
        self.assertTrue(pg_url.startswith("postgresql+psycopg2://"))
        self.assertIn("p%40ss%3Aword", pg_url)
        self.assertTrue(pg_url.endswith("/shop"))

        sqlite_url = build_db_url("SQLite", sqlite_path="data/demo.db")
        self.assertEqual(sqlite_url, "sqlite:///data/demo.db")

        with self.assertRaises(ValueError):
            build_db_url("MySQL", host="", database="shop")

    def test_fetch_sample_rows_and_prompt(self):
        schema = extract_schema(self.engine)
        cols, rows = fetch_sample_rows(self.engine, "Products", limit=2)
        self.assertEqual(cols, ["ProductId", "Category", "Price"])
        self.assertEqual(len(rows), 2)

        prompt = generate_schema_prompt(
            ["Products"], schema, sample_rows={"Products": rows}
        )
        self.assertIn("Sample Rows:", prompt)
        self.assertIn("Books", prompt)

    def test_schema_to_dataframe_search(self):
        schema = extract_schema(self.engine)
        full_df = schema_to_dataframe(schema)
        self.assertEqual(len(full_df), 3)

        filtered_df = schema_to_dataframe(schema, search_term="price")
        self.assertEqual(len(filtered_df), 1)
        self.assertEqual(filtered_df.iloc[0]["Column"], "Price")

    def test_followup_fix_and_explain_prompts(self):
        followup_instruct = generate_instruction(
            "SQLite",
            "Table: Products",
            previous_question="List all products",
            previous_sql="SELECT * FROM Products",
        )
        self.assertIn("Previous question: List all products", followup_instruct)
        self.assertIn("Previous SQL: SELECT * FROM Products", followup_instruct)

        fix_instruct = generate_fix_instruction("SQLite", "Table: Products")
        self.assertIn("SQL debugging expert", fix_instruct)

        fix_prompt = build_fix_prompt(
            "Total price", "SELECT SUM(cost) FROM Products", "no such column: cost"
        )
        self.assertIn("no such column: cost", fix_prompt)

        explain_instruct = generate_explain_instruction("PostgreSQL")
        self.assertIn("PostgreSQL SQL tutor", explain_instruct)

    def test_chart_helpers(self):
        df = pd.DataFrame(
            {
                "Category": ["Books", "Games"],
                "TotalSales": [31.99, 49.50],
            }
        )
        all_cols, numeric_cols = suggest_chart_columns(df)
        self.assertEqual(all_cols, ["Category", "TotalSales"])
        self.assertEqual(numeric_cols, ["TotalSales"])

        for chart_type in ("Bar", "Line", "Scatter", "Area"):
            chart = build_altair_chart(df, chart_type, "Category", "TotalSales")
            spec = chart.to_dict()
            self.assertIn("encoding", spec)


if __name__ == "__main__":
    unittest.main()

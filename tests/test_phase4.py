from types import SimpleNamespace
import unittest

import pandas as pd
from sqlalchemy import create_engine, text

from services.charts import recommend_chart_config
from services.llm import (
    estimate_call_cost_usd,
    extract_response_text,
    extract_usage_metadata,
    format_cost_usd,
)
from services.schema import extract_schema, generate_er_graphviz, list_db_schemas


class TestPhase4Features(unittest.TestCase):
    def test_extract_usage_metadata(self):
        fake_response = SimpleNamespace(
            usage_metadata=SimpleNamespace(
                prompt_token_count=240,
                candidates_token_count=55,
                thoughts_token_count=120,
                total_token_count=415,
            )
        )
        usage = extract_usage_metadata(fake_response)
        self.assertEqual(usage["prompt_tokens"], 240)
        self.assertEqual(usage["output_tokens"], 55)
        self.assertEqual(usage["thoughts_tokens"], 120)
        self.assertEqual(usage["total_tokens"], 415)

        empty_usage = extract_usage_metadata(SimpleNamespace())
        self.assertEqual(empty_usage["total_tokens"], 0)

    def test_extract_response_text_skips_thought_parts(self):
        fake_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=SimpleNamespace(
                        parts=[
                            SimpleNamespace(text="internal reasoning", thought=True),
                            SimpleNamespace(text=None, thought_signature=b"sig"),
                            SimpleNamespace(text="SELECT 1;", thought=False),
                        ]
                    )
                )
            ]
        )
        self.assertEqual(extract_response_text(fake_response), "SELECT 1;")

    def test_estimate_call_cost_and_formatting(self):
        usage = {
            "prompt_tokens": 1000,
            "output_tokens": 200,
            "thoughts_tokens": 300,
            "total_tokens": 1500,
        }
        # gemini-2.5-flash: input $0.30/1M, output (+thoughts) $2.50/1M
        cost_flash = estimate_call_cost_usd("gemini-2.5-flash", usage)
        expected_flash = (1000 / 1_000_000) * 0.30 + (500 / 1_000_000) * 2.50
        self.assertAlmostEqual(cost_flash, expected_flash, places=9)

        # Prefixed model name and lite model pricing ($0.10 / $0.40)
        cost_lite = estimate_call_cost_usd("models/gemini-2.5-flash-lite", usage)
        expected_lite = (1000 / 1_000_000) * 0.10 + (500 / 1_000_000) * 0.40
        self.assertAlmostEqual(cost_lite, expected_lite, places=9)

        self.assertEqual(format_cost_usd(0.0), "$0.0000")
        self.assertEqual(format_cost_usd(0.00001), "<$0.0001")
        self.assertEqual(format_cost_usd(0.00156), "$0.0016")
        self.assertEqual(format_cost_usd(0.025), "$0.025")

    def test_recommend_chart_config(self):
        # Temporal -> Line
        ts_df = pd.DataFrame(
            {"order_month": ["2025-06", "2025-07"], "revenue": [100.0, 250.0]}
        )
        rec_ts = recommend_chart_config(ts_df)
        self.assertEqual(rec_ts["chart_type"], "Line")
        self.assertEqual(rec_ts["x_col"], "order_month")
        self.assertEqual(rec_ts["y_col"], "revenue")

        # Category + numeric -> Bar
        cat_df = pd.DataFrame(
            {"category": ["Books", "Games"], "total_sales": [30.0, 50.0]}
        )
        rec_cat = recommend_chart_config(cat_df)
        self.assertEqual(rec_cat["chart_type"], "Bar")
        self.assertEqual(rec_cat["x_col"], "category")
        self.assertEqual(rec_cat["y_col"], "total_sales")

        # Two numeric columns -> Scatter
        num_df = pd.DataFrame({"price": [10.0, 20.0], "stock": [5, 12]})
        rec_num = recommend_chart_config(num_df)
        self.assertEqual(rec_num["chart_type"], "Scatter")
        self.assertEqual(rec_num["x_col"], "price")
        self.assertEqual(rec_num["y_col"], "stock")

    def test_er_diagram_and_list_schemas(self):
        engine = create_engine("sqlite:///:memory:")
        try:
            with engine.begin() as conn:
                conn.execute(
                    text("CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT)")
                )
                conn.execute(
                    text(
                        "CREATE TABLE orders ("
                        "  order_id INTEGER PRIMARY KEY,"
                        "  customer_id INTEGER REFERENCES customers(id),"
                        "  total REAL"
                        ")"
                    )
                )

            schemas = list_db_schemas(engine)
            self.assertIsInstance(schemas, list)

            schema = extract_schema(engine)
            dot = generate_er_graphviz(schema)
            self.assertIn("digraph ER {", dot)
            self.assertIn('"customers"', dot)
            self.assertIn('"orders" -> "customers"', dot)
            self.assertIn("[PK]", dot)
            self.assertIn("[FK]", dot)
        finally:
            engine.dispose()


if __name__ == "__main__":
    unittest.main()

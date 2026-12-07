import re

import altair as alt
import pandas as pd

CHART_TYPES = ["Bar", "Line", "Scatter", "Area"]

_DATE_NAME_PATTERN = re.compile(
    r"(date|time|month|year|day|week|quarter|period|created_at|updated_at)",
    re.IGNORECASE,
)


def suggest_chart_columns(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Return (all_columns, numeric_columns) for chart axis selection."""
    all_cols = list(df.columns)
    numeric_cols = list(df.select_dtypes(include="number").columns)
    return all_cols, numeric_cols


def _is_temporal_column(df: pd.DataFrame, col: str) -> bool:
    if pd.api.types.is_datetime64_any_dtype(df[col]):
        return True
    if _DATE_NAME_PATTERN.search(str(col)):
        return True
    return False


def recommend_chart_config(df: pd.DataFrame) -> dict[str, str]:
    """Recommend default chart_type, x_col, and y_col based on DataFrame column types."""
    all_cols, numeric_cols = suggest_chart_columns(df)
    if not all_cols or not numeric_cols:
        return {"chart_type": "Bar", "x_col": all_cols[0] if all_cols else "", "y_col": ""}

    temporal_cols = [c for c in all_cols if _is_temporal_column(df, c)]
    non_numeric_cols = [c for c in all_cols if c not in numeric_cols]

    # Time series -> Line chart
    if temporal_cols:
        x_col = temporal_cols[0]
        y_col = next((c for c in numeric_cols if c != x_col), numeric_cols[0])
        return {"chart_type": "Line", "x_col": x_col, "y_col": y_col}

    # Category + numeric -> Bar chart
    if non_numeric_cols:
        return {"chart_type": "Bar", "x_col": non_numeric_cols[0], "y_col": numeric_cols[0]}

    # Two numeric columns -> Scatter plot
    if len(numeric_cols) >= 2:
        return {"chart_type": "Scatter", "x_col": numeric_cols[0], "y_col": numeric_cols[1]}

    return {"chart_type": "Bar", "x_col": all_cols[0], "y_col": numeric_cols[0]}


def build_altair_chart(
    df: pd.DataFrame,
    chart_type: str,
    x_col: str,
    y_col: str,
    color_col: str | None = None,
) -> alt.Chart:
    """Build an interactive Altair chart from a query result DataFrame."""
    base = alt.Chart(df)
    if chart_type == "Bar":
        mark = base.mark_bar()
    elif chart_type == "Line":
        mark = base.mark_line(point=True)
    elif chart_type == "Area":
        mark = base.mark_area(opacity=0.6)
    else:
        mark = base.mark_circle(size=70)

    encodings: dict = {
        "x": alt.X(x_col, title=x_col),
        "y": alt.Y(y_col, title=y_col),
        "tooltip": list(df.columns[:8]),
    }
    if color_col and color_col != "None":
        encodings["color"] = alt.Color(color_col, title=color_col)

    return mark.encode(**encodings).interactive().properties(height=400)

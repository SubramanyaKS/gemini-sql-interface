import altair as alt
import pandas as pd

CHART_TYPES = ["Bar", "Line", "Scatter", "Area"]


def suggest_chart_columns(df: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Return (all_columns, numeric_columns) for chart axis selection."""
    all_cols = list(df.columns)
    numeric_cols = list(df.select_dtypes(include="number").columns)
    return all_cols, numeric_cols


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

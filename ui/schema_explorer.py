import pandas as pd
import streamlit as st

from services.schema import generate_er_graphviz, schema_to_dataframe
from ui.helpers import load_sample_rows


def render_schema_explorer_tab(
    connected_url: str,
    result_schema: dict,
    active_schema: str | None = None,
) -> None:
    """Render the Schema Explorer tab (searchable table, sample preview, ER diagram)."""
    total_tables = len(result_schema)
    total_columns = sum(len(info.get("columns", [])) for info in result_schema.values())
    total_fks = sum(len(info.get("foreign_keys", [])) for info in result_schema.values())

    sm1, sm2, sm3 = st.columns(3)
    sm1.metric("Tables", total_tables)
    sm2.metric("Columns", total_columns)
    sm3.metric("Foreign Keys", total_fks)

    sub_tables, sub_er = st.tabs(["📋 Tables & Columns", "🔗 ER Diagram"])

    with sub_tables:
        search_term = st.text_input(
            "🔍 Search tables, columns, or data types",
            placeholder="e.g., user, amount, INTEGER",
        )
        schema_df = schema_to_dataframe(result_schema, search_term=search_term)
        st.dataframe(schema_df, use_container_width=True, hide_index=True)

        st.subheader("Preview Table Sample Data")
        preview_table = st.selectbox("Select a table", list(result_schema.keys()))
        if st.button("Load Sample (5 rows)"):
            with st.spinner(f"Fetching sample rows from {preview_table}..."):
                try:
                    cols, s_rows = load_sample_rows(
                        connected_url,
                        preview_table,
                        limit=5,
                        schema_name=active_schema,
                    )
                    st.dataframe(
                        pd.DataFrame(s_rows, columns=cols), use_container_width=True
                    )
                except Exception as exc:
                    st.error(f"Failed to load sample rows: {exc}")

    with sub_er:
        dot_source = generate_er_graphviz(result_schema)
        st.graphviz_chart(dot_source, use_container_width=True)
        with st.expander("View Graphviz DOT source"):
            st.code(dot_source, language="dot")

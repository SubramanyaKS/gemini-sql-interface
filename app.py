import pandas as pd
import streamlit as st
from sqlalchemy import text

from services.connect import get_engine, get_placeholder, test_connection
from services.llm import geminiCall
from services.schema import extract_schema, generate_schema_prompt
from services.services import (
    format_result_for_summary,
    generate_instruction,
    get_relevant_tables,
)
from services.sql_validator import clean_sql_output, validate_readonly_sql
from utils import constant as cnt
from utils.config import (
    DEFAULT_MAX_ROWS,
    SUMMARY_SAMPLE_ROWS,
    supported_databases,
)


@st.cache_data(show_spinner=False)
def load_schema(db_url: str) -> dict:
    engine = get_engine(db_url)
    return extract_schema(engine)


st.title(cnt.title)
st.subheader(cnt.subtitle)
st.caption(cnt.caption)

with st.sidebar:
    st.title("Database Connection")
    option = st.selectbox("Select the Database", supported_databases)
    db_url_input = st.text_input(
        f"{option} URL",
        placeholder=get_placeholder(option),
        type="password",
    )

    col_connect, col_disconnect = st.columns(2)
    with col_connect:
        connect_btn = st.button("Connect", use_container_width=True)
    with col_disconnect:
        disconnect_btn = st.button("Disconnect", use_container_width=True)

    if disconnect_btn:
        for key in ("connected_db_url", "connected_db_type", "generated_sql"):
            st.session_state.pop(key, None)
        st.info("Disconnected from database.")

    if connect_btn:
        if not db_url_input.strip():
            st.warning("Please enter a database URL before connecting.")
        else:
            with st.spinner(f"Connecting to {option}..."):
                try:
                    engine = get_engine(db_url_input.strip())
                    test_connection(engine)
                    st.session_state["connected_db_url"] = db_url_input.strip()
                    st.session_state["connected_db_type"] = option
                    st.session_state.pop("generated_sql", None)
                except Exception as exc:
                    st.session_state.pop("connected_db_url", None)
                    st.session_state.pop("connected_db_type", None)
                    st.error(f"{cnt.connect_failure(option)} Details: {exc}")

    if "connected_db_url" in st.session_state:
        st.success(cnt.connect_success(st.session_state["connected_db_type"]))

connected_url = st.session_state.get("connected_db_url")
connected_type = st.session_state.get("connected_db_type")

if not connected_url:
    st.info("Enter your database URL in the sidebar and click **Connect** to begin.")
    st.stop()

result_schema = None
try:
    with st.spinner("Loading database schema..."):
        result_schema = load_schema(connected_url)
except Exception as exc:
    st.error(f"Failed to extract schema: {exc}")
    st.stop()

if not result_schema:
    st.warning("Connected successfully, but no tables were found in this database.")
    st.stop()

with st.expander(cnt.view_schema):
    st.write(f"Found {len(result_schema)} table(s):")
    for table, info in result_schema.items():
        pk_set = set(info.get("primary_keys", []))
        col_display = ", ".join(
            f"`{c['name']}` ({c['type']}{', PK' if c['name'] in pk_set else ''})"
            for c in info.get("columns", [])
        )
        st.markdown(f"**{table}**")
        st.markdown(f"Columns: {col_display}")
        fks = info.get("foreign_keys", [])
        if fks:
            fk_display = "; ".join(
                f"`{', '.join(fk['constrained_columns'])}` → `{fk['referred_table']}({', '.join(fk['referred_columns'])})`"
                for fk in fks
            )
            st.markdown(f"Foreign Keys: {fk_display}")

st.markdown(cnt.ask_question)
with st.form("text_to_sql_form"):
    user_input = st.text_input(cnt.enter_question)
    submitted = st.form_submit_button("Generate SQL")

if submitted:
    if not user_input.strip():
        st.warning("Please enter a question.")
    else:
        with st.spinner("Generating SQL query..."):
            try:
                relevant_tables = get_relevant_tables(user_input, result_schema)
                schema_text = generate_schema_prompt(relevant_tables, result_schema)
                sql_instruction = generate_instruction(connected_type, schema_text)
                raw_result_sql = geminiCall(user_input, sql_instruction)
                st.session_state["generated_sql"] = clean_sql_output(raw_result_sql)
            except Exception as exc:
                st.error(f"Failed to generate SQL: {exc}")

if "generated_sql" in st.session_state:
    st.subheader("Generated SQL Query")
    st.code(st.session_state["generated_sql"], language="sql")

    edit_sql = st.checkbox("Edit query", value=False)
    if edit_sql:
        raw_sql = st.text_area(
            "Modified SQL",
            value=st.session_state["generated_sql"],
            height=150,
        )
    else:
        raw_sql = st.session_state["generated_sql"]

    if st.button("Execute the SQL"):
        is_valid, validated_or_err = validate_readonly_sql(raw_sql)
        if not is_valid:
            st.error(f"Query blocked by safety check: {validated_or_err}")
        else:
            with st.spinner("Executing query..."):
                try:
                    engine = get_engine(connected_url)
                    with engine.connect() as conn:
                        res = conn.execute(text(validated_or_err))
                        rows = res.fetchmany(DEFAULT_MAX_ROWS + 1)
                        columns = list(res.keys())

                    truncated = len(rows) > DEFAULT_MAX_ROWS
                    if truncated:
                        rows = rows[:DEFAULT_MAX_ROWS]

                    df = pd.DataFrame(rows, columns=columns)
                    st.dataframe(df, use_container_width=True)

                    if truncated:
                        st.info(
                            f"Showing the first {DEFAULT_MAX_ROWS} rows. "
                            "Add a LIMIT clause to control result size."
                        )

                    if rows:
                        with st.spinner("Summarizing results..."):
                            try:
                                summary_input = format_result_for_summary(
                                    rows,
                                    columns,
                                    len(rows),
                                    SUMMARY_SAMPLE_ROWS,
                                )
                                api_instruct = (
                                    f"You are a concise data analyst. Summarize the given "
                                    f"{connected_type} SQL query result in 2-3 short sentences."
                                )
                                nl_result = geminiCall(summary_input, api_instruct)
                                st.write(nl_result)
                            except Exception as exc:
                                st.warning(f"Could not summarize results: {exc}")
                    else:
                        st.info("Query executed successfully and returned 0 rows.")

                except Exception as exc:
                    st.error(f"Error executing query: {exc}")

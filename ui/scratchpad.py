from typing import Any

import streamlit as st

from services.schema import generate_schema_prompt
from services.services import (
    build_fix_prompt,
    generate_explain_instruction,
    generate_fix_instruction,
    get_relevant_tables,
)
from services.sql_validator import clean_sql_output, validate_readonly_sql
from services.storage import save_bookmark
from ui.helpers import (
    add_history_entry,
    analyze_sql_plan,
    call_llm,
    execute_readonly_query_with_summary,
    render_plan_analysis,
    render_results_panel,
)


def render_scratchpad_tab(
    connected_url: str,
    connected_type: str,
    result_schema: dict,
    settings: dict[str, Any],
) -> None:
    """Render the Direct Read-Only SQL Scratchpad tab."""
    active_schema = settings["active_schema"]
    selected_model = settings["selected_model"]
    max_rows = settings["max_rows"]
    query_timeout = settings["query_timeout"]

    st.markdown("### ⌨️ Direct Read-Only SQL Scratchpad")
    st.caption(
        "Write and run read-only `SELECT` / `WITH` queries directly against your database."
    )

    first_table = next(iter(result_schema.keys()))
    qualified_first = (
        f"{active_schema}.{first_table}"
        if active_schema and active_schema != "public"
        else first_table
    )
    default_scratch_sql = st.session_state.get(
        "scratchpad_sql", f"SELECT * FROM {qualified_first} LIMIT 25;"
    )
    scratch_sql = st.text_area(
        "SQL Editor",
        value=default_scratch_sql,
        height=180,
        key="scratch_editor_input",
    )

    sc1, sc2, sc3, sc4, _ = st.columns([1.2, 1.2, 1.3, 1.2, 2.1])
    with sc1:
        run_scratch = st.button(
            "▶️ Run Query",
            type="primary",
            key="run_scratch_btn",
            use_container_width=True,
        )
    with sc2:
        explain_scratch = st.button(
            "💡 Explain SQL", key="explain_scratch_btn", use_container_width=True
        )
    with sc3:
        analyze_scratch = st.button(
            "⚡ Analyze Plan", key="analyze_scratch_btn", use_container_width=True
        )
    with sc4:
        with st.popover("⭐ Bookmark", use_container_width=True):
            sc_bm_name = st.text_input(
                "Bookmark Name",
                placeholder="e.g., Monthly Revenue",
                key="sc_bm_name",
            )
            if st.button("Save", key="sc_bm_save", type="primary"):
                try:
                    st.session_state["bookmarks"] = save_bookmark(
                        sc_bm_name,
                        f"[SQL] {sc_bm_name}",
                        scratch_sql,
                        connected_type,
                    )
                    st.toast(f"Saved bookmark: {sc_bm_name}", icon="⭐")
                    st.rerun()
                except ValueError as exc:
                    st.warning(str(exc))

    if explain_scratch:
        if not scratch_sql.strip():
            st.warning("Enter a SQL query to explain.")
        else:
            with st.spinner("Explaining SQL query..."):
                try:
                    exp_text, _ = call_llm(
                        scratch_sql,
                        generate_explain_instruction(connected_type),
                        model=selected_model,
                        temperature=0.2,
                        action="Explain SQL",
                    )
                    st.session_state["scratchpad_explanation"] = exp_text
                except Exception as exc:
                    st.error(f"Could not explain query: {exc}")

    if "scratchpad_explanation" in st.session_state:
        st.info(st.session_state["scratchpad_explanation"])

    if analyze_scratch:
        is_valid, validated_or_err = validate_readonly_sql(scratch_sql)
        if not is_valid:
            st.error(f"Query blocked by safety check: {validated_or_err}")
        else:
            with st.spinner("Running EXPLAIN and analyzing query plan..."):
                try:
                    st.session_state["scratchpad_plan_analysis"] = analyze_sql_plan(
                        connected_url,
                        connected_type,
                        validated_or_err,
                        result_schema,
                        selected_model,
                        query_timeout,
                        schema_name=active_schema,
                    )
                except Exception as exc:
                    st.error(f"Could not analyze query plan: {exc}")

    if "scratchpad_plan_analysis" in st.session_state:
        render_plan_analysis(st.session_state["scratchpad_plan_analysis"])

    if run_scratch:
        is_valid, validated_or_err = validate_readonly_sql(scratch_sql)
        if not is_valid:
            st.error(f"Query blocked by safety check: {validated_or_err}")
        else:
            with st.spinner("Executing query..."):
                try:
                    res_data = execute_readonly_query_with_summary(
                        connected_url,
                        connected_type,
                        validated_or_err,
                        max_rows,
                        selected_model,
                        timeout_seconds=query_timeout,
                        question="Direct SQL Scratchpad query",
                    )
                    st.session_state["scratchpad_sql"] = validated_or_err
                    st.session_state["scratchpad_result"] = res_data
                    st.session_state.pop("scratchpad_error", None)
                    st.session_state.pop("scratchpad_failed_sql", None)
                    add_history_entry(
                        question=f"[SQL] {validated_or_err.splitlines()[0]}",
                        sql=validated_or_err,
                        status="ok",
                        row_count=len(res_data["df"]),
                        duration_ms=res_data["elapsed_ms"],
                    )
                except Exception as exc:
                    st.session_state["scratchpad_error"] = str(exc)
                    st.session_state["scratchpad_failed_sql"] = validated_or_err

    if "scratchpad_error" in st.session_state:
        st.error(f"Error executing query: {st.session_state['scratchpad_error']}")
        if st.button("✨ Fix SQL with AI", key="fix_scratch_btn"):
            with st.spinner("Asking Gemini to fix the SQL query..."):
                try:
                    relevant_tables = get_relevant_tables(
                        st.session_state["scratchpad_failed_sql"], result_schema
                    )
                    schema_text = generate_schema_prompt(
                        relevant_tables, result_schema, schema_name=active_schema
                    )
                    fix_instruct = generate_fix_instruction(connected_type, schema_text)
                    fix_prompt = build_fix_prompt(
                        "Direct SQL Scratchpad query",
                        st.session_state["scratchpad_failed_sql"],
                        st.session_state["scratchpad_error"],
                    )
                    raw_fixed, _ = call_llm(
                        fix_prompt,
                        fix_instruct,
                        model=selected_model,
                        temperature=0.1,
                        action="Fix SQL",
                    )
                    st.session_state["scratchpad_sql"] = clean_sql_output(raw_fixed)
                    st.session_state.pop("scratchpad_error", None)
                    st.session_state.pop("scratchpad_failed_sql", None)
                    st.rerun()
                except Exception as exc:
                    st.error(f"AI Auto-Fix failed: {exc}")

    if "scratchpad_result" in st.session_state:
        render_results_panel(
            st.session_state["scratchpad_result"], key_prefix="scratch"
        )

from typing import Any

import streamlit as st

from services.schema import generate_schema_prompt
from services.services import (
    build_fix_prompt,
    generate_explain_instruction,
    generate_fix_instruction,
    generate_starter_questions_instruction,
    get_relevant_tables,
    parse_starter_questions,
)
from services.sql_validator import clean_sql_output, validate_readonly_sql
from services.storage import save_bookmark
from ui.helpers import (
    add_history_entry,
    analyze_sql_plan,
    call_llm,
    execute_readonly_query_with_summary,
    format_token_caption,
    generate_sql_for_question,
    render_plan_analysis,
    render_results_panel,
)
from utils import constant as cnt


def render_workspace_tab(
    connected_url: str,
    connected_type: str,
    result_schema: dict,
    settings: dict[str, Any],
) -> None:
    """Render the Natural-Language Query Workspace tab."""
    active_schema = settings["active_schema"]
    selected_model = settings["selected_model"]
    selected_temp = settings["selected_temp"]
    max_rows = settings["max_rows"]
    query_timeout = settings["query_timeout"]
    include_samples = settings["include_samples"]
    history = st.session_state.get("query_history", [])

    header_c1, header_c2 = st.columns([4, 1.3])
    with header_c1:
        st.markdown(cnt.ask_question)
    with header_c2:
        if st.button("💡 Suggest Questions", use_container_width=True):
            with st.spinner("Generating starter questions..."):
                try:
                    full_schema_text = generate_schema_prompt(
                        list(result_schema.keys())[:15],
                        result_schema,
                        schema_name=active_schema,
                    )
                    q_instruct = generate_starter_questions_instruction(
                        connected_type, full_schema_text
                    )
                    raw_questions, _ = call_llm(
                        "Suggest 4 starter questions for this database.",
                        q_instruct,
                        model=selected_model,
                        temperature=0.4,
                        action="Suggest Questions",
                    )
                    st.session_state["starter_questions"] = parse_starter_questions(
                        raw_questions
                    )
                except Exception as exc:
                    st.warning(f"Could not generate starter questions: {exc}")

    starter_questions = st.session_state.get("starter_questions", [])
    if starter_questions:
        st.caption("Click a suggested question to generate SQL immediately:")
        q_cols = st.columns(len(starter_questions))
        for idx, suggestion in enumerate(starter_questions):
            with q_cols[idx]:
                if st.button(
                    suggestion,
                    key=f"starter_q_{idx}",
                    use_container_width=True,
                ):
                    st.session_state["current_question"] = suggestion
                    with st.spinner("Generating SQL query..."):
                        try:
                            sql_out, sql_tokens = generate_sql_for_question(
                                suggestion,
                                connected_url,
                                connected_type,
                                result_schema,
                                selected_model,
                                selected_temp,
                                include_samples,
                                schema_name=active_schema,
                            )
                            st.session_state["generated_sql"] = sql_out
                            st.session_state["last_sql_tokens"] = sql_tokens
                            st.session_state.pop("sql_explanation", None)
                            st.session_state.pop("sql_plan_analysis", None)
                            st.session_state.pop("last_error", None)
                            st.session_state.pop("last_failed_sql", None)
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Failed to generate SQL: {exc}")

    with st.form("text_to_sql_form"):
        user_input = st.text_area(
            cnt.enter_question,
            value=st.session_state.get("current_question", ""),
            height=90,
            placeholder="e.g., Show the top 10 customers by total order value in the last year",
        )
        use_followup = False
        if history:
            use_followup = st.checkbox(
                "Use previous query as follow-up context",
                value=False,
            )
        submitted = st.form_submit_button("✨ Generate SQL", type="primary")

    if submitted:
        if not user_input.strip():
            st.warning("Please enter a question.")
        else:
            st.session_state["current_question"] = user_input.strip()
            with st.spinner("Generating SQL query..."):
                try:
                    prev_q = history[0]["question"] if (use_followup and history) else None
                    prev_sql = history[0]["sql"] if (use_followup and history) else None
                    sql_out, sql_tokens = generate_sql_for_question(
                        user_input,
                        connected_url,
                        connected_type,
                        result_schema,
                        selected_model,
                        selected_temp,
                        include_samples,
                        schema_name=active_schema,
                        previous_question=prev_q,
                        previous_sql=prev_sql,
                    )
                    st.session_state["generated_sql"] = sql_out
                    st.session_state["last_sql_tokens"] = sql_tokens
                    st.session_state.pop("sql_explanation", None)
                    st.session_state.pop("sql_plan_analysis", None)
                    st.session_state.pop("last_error", None)
                    st.session_state.pop("last_failed_sql", None)
                except Exception as exc:
                    st.error(f"Failed to generate SQL: {exc}")

    if "generated_sql" not in st.session_state:
        return

    st.subheader("Generated SQL Query")
    st.code(st.session_state["generated_sql"], language="sql")
    if "last_sql_tokens" in st.session_state:
        st.caption(format_token_caption(st.session_state["last_sql_tokens"]))

    edit_sql = st.checkbox("Edit query before executing", value=False)
    if edit_sql:
        active_sql = st.text_area(
            "Modified SQL",
            value=st.session_state["generated_sql"],
            height=160,
        )
    else:
        active_sql = st.session_state["generated_sql"]

    act_col1, act_col2, act_col3, act_col4, _ = st.columns([1.2, 1.2, 1.3, 1.2, 2.1])
    with act_col1:
        execute_clicked = st.button(
            "▶️ Execute SQL", type="primary", use_container_width=True
        )
    with act_col2:
        explain_clicked = st.button("💡 Explain SQL", use_container_width=True)
    with act_col3:
        analyze_clicked = st.button("⚡ Analyze Plan", use_container_width=True)
    with act_col4:
        with st.popover("⭐ Bookmark", use_container_width=True):
            bm_name = st.text_input(
                "Bookmark Name",
                value=st.session_state.get("current_question", "")[:40],
                key="ws_bm_name",
            )
            if st.button("Save", key="ws_bm_save", type="primary"):
                try:
                    st.session_state["bookmarks"] = save_bookmark(
                        bm_name,
                        st.session_state.get("current_question", ""),
                        active_sql,
                        connected_type,
                    )
                    st.toast(f"Saved bookmark: {bm_name}", icon="⭐")
                    st.rerun()
                except ValueError as exc:
                    st.warning(str(exc))

    if explain_clicked:
        with st.spinner("Explaining SQL query..."):
            try:
                explanation, _ = call_llm(
                    active_sql,
                    generate_explain_instruction(connected_type),
                    model=selected_model,
                    temperature=0.2,
                    action="Explain SQL",
                )
                st.session_state["sql_explanation"] = explanation
            except Exception as exc:
                st.error(f"Could not explain query: {exc}")

    if "sql_explanation" in st.session_state:
        st.info(st.session_state["sql_explanation"])

    if analyze_clicked:
        is_valid, validated_or_err = validate_readonly_sql(active_sql)
        if not is_valid:
            st.error(f"Query blocked by safety check: {validated_or_err}")
        else:
            with st.spinner("Running EXPLAIN and analyzing query plan..."):
                try:
                    st.session_state["sql_plan_analysis"] = analyze_sql_plan(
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

    if "sql_plan_analysis" in st.session_state:
        render_plan_analysis(st.session_state["sql_plan_analysis"])

    if execute_clicked:
        is_valid, validated_or_err = validate_readonly_sql(active_sql)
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
                        question=st.session_state.get("current_question", ""),
                    )
                    st.session_state["generated_sql"] = validated_or_err
                    st.session_state["last_result"] = res_data
                    st.session_state.pop("last_error", None)
                    st.session_state.pop("last_failed_sql", None)
                    add_history_entry(
                        question=st.session_state.get(
                            "current_question", validated_or_err
                        ),
                        sql=validated_or_err,
                        status="ok",
                        row_count=len(res_data["df"]),
                        duration_ms=res_data["elapsed_ms"],
                    )
                except Exception as exc:
                    st.session_state["last_error"] = str(exc)
                    st.session_state["last_failed_sql"] = validated_or_err
                    add_history_entry(
                        question=st.session_state.get(
                            "current_question", validated_or_err
                        ),
                        sql=validated_or_err,
                        status="error",
                    )

    if "last_error" in st.session_state:
        st.error(f"Error executing query: {st.session_state['last_error']}")
        if st.button("✨ Fix SQL with AI", type="secondary"):
            with st.spinner("Asking Gemini to fix the SQL query..."):
                try:
                    question_ctx = st.session_state.get("current_question", "")
                    relevant_tables = get_relevant_tables(
                        question_ctx or st.session_state["last_failed_sql"],
                        result_schema,
                    )
                    schema_text = generate_schema_prompt(
                        relevant_tables, result_schema, schema_name=active_schema
                    )
                    fix_instruct = generate_fix_instruction(connected_type, schema_text)
                    fix_prompt = build_fix_prompt(
                        question_ctx,
                        st.session_state["last_failed_sql"],
                        st.session_state["last_error"],
                    )
                    raw_fixed, fix_tokens = call_llm(
                        fix_prompt,
                        fix_instruct,
                        model=selected_model,
                        temperature=0.1,
                        action="Fix SQL",
                    )
                    st.session_state["generated_sql"] = clean_sql_output(raw_fixed)
                    st.session_state["last_sql_tokens"] = fix_tokens
                    st.session_state.pop("last_error", None)
                    st.session_state.pop("last_failed_sql", None)
                    st.rerun()
                except Exception as exc:
                    st.error(f"AI Auto-Fix failed: {exc}")

    if "last_result" in st.session_state:
        render_results_panel(st.session_state["last_result"], key_prefix="ws")

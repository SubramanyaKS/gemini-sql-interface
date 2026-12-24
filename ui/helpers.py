from datetime import datetime
import time

import pandas as pd
import streamlit as st

from services.charts import (
    CHART_TYPES,
    build_altair_chart,
    recommend_chart_config,
    suggest_chart_columns,
)
from services.connect import (
    execute_readonly_query,
    explain_readonly_query,
    get_engine,
)
from services.llm import (
    estimate_call_cost_usd,
    format_cost_usd,
    gemini_call_detailed,
)
from services.schema import (
    extract_schema,
    fetch_sample_rows,
    generate_schema_prompt,
    list_db_schemas,
)
from services.services import (
    build_markdown_report,
    build_optimize_prompt,
    format_result_for_summary,
    generate_instruction,
    generate_optimize_instruction,
    get_relevant_tables,
)
from services.sql_validator import clean_sql_output
from services.storage import append_history
from utils.config import (
    DEFAULT_QUERY_TIMEOUT_SECONDS,
    SUMMARY_SAMPLE_ROWS,
)


@st.cache_data(show_spinner=False)
def load_db_schemas(db_url: str) -> list[str]:
    engine = get_engine(db_url)
    return list_db_schemas(engine)


@st.cache_data(show_spinner=False)
def load_schema(db_url: str, schema_name: str | None = None) -> dict:
    engine = get_engine(db_url)
    return extract_schema(engine, schema_name=schema_name)


@st.cache_data(show_spinner=False)
def load_sample_rows(
    db_url: str, table_name: str, limit: int = 3, schema_name: str | None = None
):
    engine = get_engine(db_url)
    return fetch_sample_rows(engine, table_name, limit=limit, schema_name=schema_name)


def record_token_usage(usage: dict[str, int], model_used: str, action: str) -> float:
    cost_usd = estimate_call_cost_usd(model_used, usage)
    totals = st.session_state.setdefault(
        "token_usage",
        {
            "calls": 0,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "thoughts_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
        },
    )
    totals["calls"] += 1
    totals["prompt_tokens"] += usage.get("prompt_tokens", 0)
    totals["output_tokens"] += usage.get("output_tokens", 0)
    totals["thoughts_tokens"] += usage.get("thoughts_tokens", 0)
    totals["total_tokens"] += usage.get("total_tokens", 0)
    totals["estimated_cost_usd"] = totals.get("estimated_cost_usd", 0.0) + cost_usd

    st.session_state["last_call_tokens"] = {
        **usage,
        "model": model_used,
        "action": action,
        "cost_usd": cost_usd,
    }

    call_log = st.session_state.setdefault("llm_call_log", [])
    call_log.insert(
        0,
        {
            "Time": datetime.now().strftime("%H:%M:%S"),
            "Action": action,
            "Model": model_used,
            "Tokens": usage.get("total_tokens", 0),
            "Est. Cost": format_cost_usd(cost_usd),
        },
    )
    st.session_state["llm_call_log"] = call_log[:25]
    return cost_usd


def format_token_caption(usage: dict) -> str:
    parts = [
        f"Total: **{usage.get('total_tokens', 0):,}**",
        f"Input: {usage.get('prompt_tokens', 0):,}",
        f"Output: {usage.get('output_tokens', 0):,}",
    ]
    if usage.get("thoughts_tokens", 0):
        parts.append(f"Thinking: {usage['thoughts_tokens']:,}")
    if "cost_usd" in usage:
        parts.append(f"Est. Cost: **{format_cost_usd(usage['cost_usd'])}**")
    if usage.get("model"):
        parts.append(f"Model: `{usage['model']}`")
    return "🪙 Tokens — " + " · ".join(parts)


def call_llm(
    prompt: str,
    api_instruct: str,
    model: str,
    temperature: float | None = None,
    action: str = "LLM Call",
) -> tuple[str, dict]:
    text_out, fallback_used, usage = gemini_call_detailed(
        prompt,
        api_instruct,
        model=model,
        temperature=temperature,
    )
    effective_model = fallback_used or model
    cost_usd = record_token_usage(usage, effective_model, action)
    if fallback_used:
        st.toast(
            f"Primary model overloaded — used fallback: {fallback_used}",
            icon="⚡",
        )
    return text_out, {
        **usage,
        "model": effective_model,
        "action": action,
        "cost_usd": cost_usd,
    }


def reset_query_state() -> None:
    for key in (
        "generated_sql",
        "last_sql_tokens",
        "sql_explanation",
        "sql_plan_analysis",
        "last_result",
        "last_error",
        "last_failed_sql",
        "starter_questions",
        "scratchpad_result",
        "scratchpad_error",
        "scratchpad_failed_sql",
        "scratchpad_explanation",
        "scratchpad_plan_analysis",
    ):
        st.session_state.pop(key, None)


def add_history_entry(
    question: str,
    sql: str,
    status: str,
    row_count: int | None = None,
    duration_ms: float | None = None,
) -> None:
    entry = {
        "timestamp": datetime.now().strftime("%H:%M:%S"),
        "question": question,
        "sql": sql,
        "status": status,
        "row_count": row_count,
        "duration_ms": duration_ms,
    }
    st.session_state["query_history"] = append_history(entry, max_items=20)


def generate_sql_for_question(
    question: str,
    connected_url: str,
    connected_type: str,
    result_schema: dict,
    selected_model: str,
    selected_temp: float,
    include_samples: bool,
    schema_name: str | None = None,
    previous_question: str | None = None,
    previous_sql: str | None = None,
) -> tuple[str, dict]:
    relevant_tables = get_relevant_tables(question, result_schema)
    sample_map = None
    if include_samples:
        sample_map = {}
        for tbl in relevant_tables:
            try:
                _, s_rows = load_sample_rows(
                    connected_url, tbl, limit=3, schema_name=schema_name
                )
                sample_map[tbl] = s_rows
            except Exception:
                pass

    schema_text = generate_schema_prompt(
        relevant_tables,
        result_schema,
        sample_rows=sample_map,
        schema_name=schema_name,
    )
    sql_instruction = generate_instruction(
        connected_type,
        schema_text,
        previous_question=previous_question,
        previous_sql=previous_sql,
    )
    raw_result_sql, usage = call_llm(
        question,
        sql_instruction,
        model=selected_model,
        temperature=selected_temp,
        action="Generate SQL",
    )
    return clean_sql_output(raw_result_sql), usage


def execute_readonly_query_with_summary(
    connected_url: str,
    connected_type: str,
    validated_sql: str,
    max_rows: int,
    selected_model: str,
    timeout_seconds: int = DEFAULT_QUERY_TIMEOUT_SECONDS,
    question: str = "",
) -> dict:
    engine = get_engine(connected_url)
    rows, columns, truncated, elapsed_ms = execute_readonly_query(
        engine,
        validated_sql,
        max_rows=max_rows,
        timeout_seconds=timeout_seconds,
    )

    df = pd.DataFrame(rows, columns=columns)

    summary_text = ""
    summary_tokens = None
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
                summary_text, summary_tokens = call_llm(
                    summary_input,
                    api_instruct,
                    model=selected_model,
                    temperature=0.2,
                    action="Summarize Results",
                )
            except Exception as exc:
                summary_text = f"_Summary unavailable: {exc}_"
    else:
        summary_text = "Query executed successfully and returned 0 rows."

    return {
        "df": df,
        "summary": summary_text,
        "summary_tokens": summary_tokens,
        "truncated": truncated,
        "max_rows": max_rows,
        "elapsed_ms": elapsed_ms,
        "sql": validated_sql,
        "question": question,
        "db_type": connected_type,
        "result_id": f"{time.time_ns()}",
    }


def analyze_sql_plan(
    connected_url: str,
    connected_type: str,
    validated_sql: str,
    result_schema: dict,
    selected_model: str,
    timeout_seconds: int,
    schema_name: str | None = None,
) -> dict:
    engine = get_engine(connected_url)
    plan_text, plan_rows, plan_cols = explain_readonly_query(
        engine, validated_sql, timeout_seconds=timeout_seconds
    )
    relevant_tables = get_relevant_tables(validated_sql, result_schema)
    schema_text = generate_schema_prompt(
        relevant_tables, result_schema, schema_name=schema_name
    )
    opt_instruct = generate_optimize_instruction(connected_type, schema_text)
    opt_prompt = build_optimize_prompt(validated_sql, plan_text)
    advice, tokens = call_llm(
        opt_prompt,
        opt_instruct,
        model=selected_model,
        temperature=0.2,
        action="Analyze Plan",
    )
    return {
        "advice": advice,
        "plan_text": plan_text,
        "plan_df": pd.DataFrame(plan_rows, columns=plan_cols) if plan_rows else None,
        "tokens": tokens,
    }


def render_plan_analysis(analysis: dict) -> None:
    with st.expander("⚡ SQL Performance Advisor", expanded=True):
        st.markdown(analysis["advice"])
        if analysis.get("tokens"):
            st.caption(format_token_caption(analysis["tokens"]))
        st.markdown("**Database Execution Plan:**")
        if analysis.get("plan_df") is not None and len(analysis["plan_df"].columns) > 1:
            st.dataframe(analysis["plan_df"], use_container_width=True, hide_index=True)
        else:
            st.code(analysis["plan_text"], language="text")


def render_results_panel(result_data: dict, key_prefix: str) -> None:
    df: pd.DataFrame = result_data["df"]
    res_id = result_data.get("result_id", "0")

    st.divider()
    m1, m2, m3 = st.columns(3)
    m1.metric("Rows Returned", len(df))
    m2.metric("Columns", len(df.columns))
    m3.metric("Execution Time", f"{result_data['elapsed_ms']:.1f} ms")

    if result_data["truncated"]:
        st.info(
            f"Showing the first {result_data['max_rows']} rows. "
            "Add a LIMIT clause or raise Max Rows in settings to view more."
        )

    res_tab_table, res_tab_summary, res_tab_chart = st.tabs(
        ["📋 Table", "📝 AI Summary", "📈 Chart"]
    )

    with res_tab_table:
        st.dataframe(df, use_container_width=True)
        report_md = build_markdown_report(
            question=result_data.get("question", ""),
            sql=result_data.get("sql", ""),
            db_type=result_data.get("db_type", ""),
            df=df,
            summary=result_data.get("summary", ""),
            elapsed_ms=result_data.get("elapsed_ms", 0.0),
        )
        if not df.empty:
            dl1, dl2, dl3, _ = st.columns([1.2, 1.2, 1.4, 2.6])
            with dl1:
                st.download_button(
                    "⬇️ Download CSV",
                    data=df.to_csv(index=False).encode("utf-8"),
                    file_name="query_result.csv",
                    mime="text/csv",
                    key=f"{key_prefix}_dl_csv_{res_id}",
                    use_container_width=True,
                )
            with dl2:
                st.download_button(
                    "⬇️ Download JSON",
                    data=df.to_json(orient="records", indent=2).encode("utf-8"),
                    file_name="query_result.json",
                    mime="application/json",
                    key=f"{key_prefix}_dl_json_{res_id}",
                    use_container_width=True,
                )
            with dl3:
                st.download_button(
                    "⬇️ Export Report (.md)",
                    data=report_md.encode("utf-8"),
                    file_name="query_report.md",
                    mime="text/markdown",
                    key=f"{key_prefix}_dl_md_{res_id}",
                    use_container_width=True,
                )
        else:
            st.download_button(
                "⬇️ Export Report (.md)",
                data=report_md.encode("utf-8"),
                file_name="query_report.md",
                mime="text/markdown",
                key=f"{key_prefix}_dl_md_empty_{res_id}",
            )

    with res_tab_summary:
        st.markdown(result_data["summary"])
        if result_data.get("summary_tokens"):
            st.caption(format_token_caption(result_data["summary_tokens"]))

    with res_tab_chart:
        if df.empty or len(df.columns) < 2:
            st.info("Need at least 2 columns and 1 row to build a chart.")
        else:
            all_cols, numeric_cols = suggest_chart_columns(df)
            if not numeric_cols:
                st.info(
                    "No numeric columns were found in the result set to plot on the Y-axis."
                )
            else:
                rec = recommend_chart_config(df)
                default_type_idx = (
                    CHART_TYPES.index(rec["chart_type"])
                    if rec["chart_type"] in CHART_TYPES
                    else 0
                )
                default_x_idx = (
                    all_cols.index(rec["x_col"]) if rec["x_col"] in all_cols else 0
                )
                default_y_idx = (
                    numeric_cols.index(rec["y_col"])
                    if rec["y_col"] in numeric_cols
                    else 0
                )

                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    chart_type = st.selectbox(
                        "Chart Type",
                        CHART_TYPES,
                        index=default_type_idx,
                        key=f"{key_prefix}_chart_type_{res_id}",
                    )
                with c2:
                    x_col = st.selectbox(
                        "X-Axis",
                        all_cols,
                        index=default_x_idx,
                        key=f"{key_prefix}_x_col_{res_id}",
                    )
                with c3:
                    y_col = st.selectbox(
                        "Y-Axis",
                        numeric_cols,
                        index=default_y_idx,
                        key=f"{key_prefix}_y_col_{res_id}",
                    )
                with c4:
                    color_options = ["None"] + all_cols
                    color_col = st.selectbox(
                        "Color (optional)",
                        color_options,
                        key=f"{key_prefix}_color_col_{res_id}",
                    )

                try:
                    chart = build_altair_chart(df, chart_type, x_col, y_col, color_col)
                    st.altair_chart(chart, use_container_width=True)
                except Exception as exc:
                    st.warning(f"Could not render chart: {exc}")

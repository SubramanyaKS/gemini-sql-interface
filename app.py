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
    build_db_url,
    execute_readonly_query,
    explain_readonly_query,
    get_default_port,
    get_engine,
    get_placeholder,
    save_uploaded_sqlite,
    test_connection,
)
from services.llm import (
    estimate_call_cost_usd,
    format_cost_usd,
    gemini_call_detailed,
    get_config_value,
)
from services.schema import (
    extract_schema,
    fetch_sample_rows,
    generate_er_graphviz,
    generate_schema_prompt,
    list_db_schemas,
    schema_to_dataframe,
)
from services.services import (
    build_fix_prompt,
    build_markdown_report,
    build_optimize_prompt,
    format_result_for_summary,
    generate_explain_instruction,
    generate_fix_instruction,
    generate_instruction,
    generate_optimize_instruction,
    generate_starter_questions_instruction,
    get_relevant_tables,
    parse_starter_questions,
)
from services.sql_validator import clean_sql_output, validate_readonly_sql
from services.storage import (
    append_history,
    clear_history,
    delete_bookmark,
    delete_profile,
    load_bookmarks,
    load_history,
    load_profiles,
    save_bookmark,
    save_profile,
)
from utils import constant as cnt
from utils.config import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_ROWS,
    DEFAULT_QUERY_TIMEOUT_SECONDS,
    DEFAULT_TEMPERATURE,
    SUMMARY_SAMPLE_ROWS,
    supported_databases,
)

st.set_page_config(
    page_title=cnt.title,
    page_icon="🗄️",
    layout="wide",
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


def _record_token_usage(usage: dict[str, int], model_used: str, action: str) -> float:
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


def _format_token_caption(usage: dict) -> str:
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


def _call_llm(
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
    cost_usd = _record_token_usage(usage, effective_model, action)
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


def _reset_query_state() -> None:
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


def _add_history_entry(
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


def _generate_sql_for_question(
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
    raw_result_sql, usage = _call_llm(
        question,
        sql_instruction,
        model=selected_model,
        temperature=selected_temp,
        action="Generate SQL",
    )
    return clean_sql_output(raw_result_sql), usage


def _execute_readonly_query(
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
                summary_text, summary_tokens = _call_llm(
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


def _analyze_sql_plan(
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
    advice, tokens = _call_llm(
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


def _render_plan_analysis(analysis: dict) -> None:
    with st.expander("⚡ SQL Performance Advisor", expanded=True):
        st.markdown(analysis["advice"])
        if analysis.get("tokens"):
            st.caption(_format_token_caption(analysis["tokens"]))
        st.markdown("**Database Execution Plan:**")
        if analysis.get("plan_df") is not None and len(analysis["plan_df"].columns) > 1:
            st.dataframe(analysis["plan_df"], use_container_width=True, hide_index=True)
        else:
            st.code(analysis["plan_text"], language="text")


def _render_results_panel(result_data: dict, key_prefix: str) -> None:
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
            st.caption(_format_token_caption(result_data["summary_tokens"]))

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


# --- Header ---
if "query_history" not in st.session_state:
    st.session_state["query_history"] = load_history()
if "bookmarks" not in st.session_state:
    st.session_state["bookmarks"] = load_bookmarks()
if "connection_profiles" not in st.session_state:
    st.session_state["connection_profiles"] = load_profiles()

st.title(f"🗄️ {cnt.title}")
st.caption(cnt.caption)

# --- Sidebar ---
with st.sidebar:
    st.header("Database Connection")

    profiles = st.session_state.get("connection_profiles", [])
    active_profile = None
    if profiles:
        profile_names = ["— New / Manual —"] + [p["name"] for p in profiles]
        p_col1, p_col2 = st.columns([4, 1])
        with p_col1:
            selected_profile_name = st.selectbox(
                "Saved Profile",
                options=profile_names,
                index=0,
            )
        active_profile = next(
            (p for p in profiles if p["name"] == selected_profile_name), None
        )
        with p_col2:
            st.markdown("<div style='height: 28px'></div>", unsafe_allow_html=True)
            if active_profile and st.button(
                "🗑️",
                key=f"del_prof_{active_profile['id']}",
                use_container_width=True,
                help="Delete selected profile",
            ):
                st.session_state["connection_profiles"] = delete_profile(
                    active_profile["id"]
                )
                st.rerun()

    profile_key = active_profile["id"] if active_profile else "manual"
    default_db_idx = (
        supported_databases.index(active_profile["db_type"])
        if active_profile and active_profile.get("db_type") in supported_databases
        else 0
    )
    option = st.selectbox(
        "Database Type",
        supported_databases,
        index=default_db_idx,
        key=f"db_type_{profile_key}",
    )

    if option == "SQLite":
        sqlite_modes = ["Upload File", "File Path", "Connection URL"]
        default_mode_idx = 1 if active_profile else 0
        conn_mode = st.radio(
            "Connection Mode",
            sqlite_modes,
            index=default_mode_idx,
            horizontal=True,
            key=f"conn_mode_sqlite_{profile_key}",
        )
    else:
        rdb_modes = ["Connection URL", "Connection Fields"]
        default_mode_idx = 1 if active_profile else 0
        conn_mode = st.radio(
            "Connection Mode",
            rdb_modes,
            index=default_mode_idx,
            horizontal=True,
            key=f"conn_mode_rdb_{profile_key}",
        )

    db_url_candidate = ""
    field_error = None
    savable_profile_kwargs: dict | None = None

    if conn_mode == "Connection URL":
        db_url_candidate = st.text_input(
            f"{option} URL",
            placeholder=get_placeholder(option),
            type="password",
        )
    elif conn_mode == "Upload File" and option == "SQLite":
        uploaded_sqlite = st.file_uploader(
            "Upload SQLite Database",
            type=["db", "sqlite", "sqlite3"],
            help="Drag and drop a local .db / .sqlite file to query immediately.",
        )
        if uploaded_sqlite is not None:
            try:
                db_url_candidate = save_uploaded_sqlite(
                    uploaded_sqlite.getvalue(), uploaded_sqlite.name
                )
            except Exception as exc:
                field_error = str(exc)
    elif conn_mode == "File Path" and option == "SQLite":
        sqlite_path = st.text_input(
            "SQLite File Path",
            value=active_profile.get("sqlite_path", "") if active_profile else "",
            placeholder="path/to/database.db",
            key=f"sqlite_path_{profile_key}",
        )
        savable_profile_kwargs = {"db_type": option, "sqlite_path": sqlite_path}
        if sqlite_path.strip():
            try:
                db_url_candidate = build_db_url(option, sqlite_path=sqlite_path)
            except ValueError as exc:
                field_error = str(exc)
    else:
        if active_profile:
            st.caption("🔒 Passwords are never saved — enter your password to connect.")
        c_host, c_port = st.columns([3, 1])
        with c_host:
            host = st.text_input(
                "Host",
                value=active_profile.get("host", "") if active_profile else "",
                placeholder="localhost",
                key=f"host_{profile_key}",
            )
        with c_port:
            default_port_val = (
                int(active_profile["port"])
                if active_profile and active_profile.get("port")
                else get_default_port(option)
            )
            port = st.number_input(
                "Port",
                min_value=1,
                max_value=65535,
                value=default_port_val,
                step=1,
                key=f"port_{profile_key}",
            )
        username = st.text_input(
            "Username",
            value=active_profile.get("username", "") if active_profile else "",
            key=f"user_{profile_key}",
        )
        password = st.text_input(
            "Password",
            type="password",
            key=f"pass_{profile_key}",
        )
        database = st.text_input(
            "Database Name",
            value=active_profile.get("database", "") if active_profile else "",
            key=f"db_{profile_key}",
        )
        savable_profile_kwargs = {
            "db_type": option,
            "host": host,
            "port": int(port),
            "username": username,
            "database": database,
        }
        if host.strip() and database.strip():
            try:
                db_url_candidate = build_db_url(
                    option,
                    host=host,
                    port=int(port),
                    username=username,
                    password=password,
                    database=database,
                )
            except ValueError as exc:
                field_error = str(exc)

    if savable_profile_kwargs is not None:
        with st.popover("💾 Save Profile", use_container_width=True):
            st.caption("Saves host/port/user/DB locally. Passwords are never stored.")
            prof_name = st.text_input(
                "Profile Name",
                value=active_profile["name"] if active_profile else "",
                placeholder="e.g., Local Postgres Demo",
                key=f"save_prof_name_{profile_key}",
            )
            if st.button("Save Profile", key=f"save_prof_btn_{profile_key}", type="primary"):
                try:
                    st.session_state["connection_profiles"] = save_profile(
                        prof_name, **savable_profile_kwargs
                    )
                    st.toast(f"Saved profile: {prof_name}", icon="💾")
                    st.rerun()
                except ValueError as exc:
                    st.warning(str(exc))

    col_connect, col_disconnect = st.columns(2)
    with col_connect:
        connect_btn = st.button("Connect", type="primary", use_container_width=True)
    with col_disconnect:
        disconnect_btn = st.button("Disconnect", use_container_width=True)

    if disconnect_btn:
        for key in (
            "connected_db_url",
            "connected_db_type",
            "current_question",
            "selected_schema",
        ):
            st.session_state.pop(key, None)
        _reset_query_state()
        st.info("Disconnected from database.")

    if connect_btn:
        if field_error:
            st.warning(field_error)
        elif not db_url_candidate.strip():
            st.warning("Please provide database connection details before connecting.")
        else:
            with st.spinner(f"Connecting to {option}..."):
                try:
                    engine = get_engine(db_url_candidate.strip())
                    test_connection(engine)
                    st.session_state["connected_db_url"] = db_url_candidate.strip()
                    st.session_state["connected_db_type"] = option
                    st.session_state.pop("selected_schema", None)
                    _reset_query_state()
                except Exception as exc:
                    st.session_state.pop("connected_db_url", None)
                    st.session_state.pop("connected_db_type", None)
                    st.error(f"{cnt.connect_failure(option)} Details: {exc}")

    active_schema: str | None = None
    if "connected_db_url" in st.session_state:
        st.success(f"● {cnt.connect_success(st.session_state['connected_db_type'])}")
        if st.session_state["connected_db_type"] == "PostgreSQL":
            available_schemas = load_db_schemas(st.session_state["connected_db_url"])
            if len(available_schemas) > 1:
                active_schema = st.selectbox(
                    "PostgreSQL Schema",
                    options=available_schemas,
                    index=0,
                )
            elif len(available_schemas) == 1:
                active_schema = available_schemas[0]

    st.divider()

    # Model & Query Controls
    with st.expander("⚙️ Model & Query Settings", expanded=False):
        default_model = str(get_config_value("GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
        default_temp = float(get_config_value("TEMPERATURE", DEFAULT_TEMPERATURE))

        model_options = list(AVAILABLE_GEMINI_MODELS)
        if default_model not in model_options:
            model_options.insert(0, default_model)
        selected_model = st.selectbox(
            "Gemini Model",
            options=model_options,
            index=model_options.index(default_model),
        )
        selected_temp = st.slider(
            "Temperature",
            min_value=0.0,
            max_value=1.0,
            value=min(max(default_temp, 0.0), 1.0),
            step=0.05,
        )
        max_rows = st.slider(
            "Max Rows Returned",
            min_value=50,
            max_value=2000,
            value=DEFAULT_MAX_ROWS,
            step=50,
        )
        query_timeout = st.slider(
            "Query Timeout (sec)",
            min_value=5,
            max_value=60,
            value=DEFAULT_QUERY_TIMEOUT_SECONDS,
            step=5,
            help="Database-enforced maximum execution time per query.",
        )
        include_samples = st.toggle(
            "Include sample rows in prompt",
            value=False,
            help="Sends up to 3 sample rows per relevant table to Gemini for better filter accuracy.",
        )

    # Token Usage & Cost Panel
    token_usage = st.session_state.get("token_usage")
    call_log = st.session_state.get("llm_call_log", [])
    with st.expander("🪙 Session Token Usage & Cost", expanded=bool(token_usage)):
        if token_usage:
            t1, t2 = st.columns(2)
            t1.metric("Total Tokens", f"{token_usage['total_tokens']:,}")
            t2.metric("API Calls", token_usage["calls"])
            st.metric(
                "Est. Session Cost",
                format_cost_usd(token_usage.get("estimated_cost_usd", 0.0)),
            )
            st.caption(
                f"Input: {token_usage['prompt_tokens']:,} · "
                f"Output: {token_usage['output_tokens']:,} · "
                f"Thinking: {token_usage['thoughts_tokens']:,}"
            )
            if call_log:
                st.caption("Recent API Calls:")
                st.dataframe(
                    pd.DataFrame(call_log),
                    use_container_width=True,
                    hide_index=True,
                    height=160,
                )
            st.caption("Estimated USD based on standard per-1M-token rates.")
            if st.button("Reset Token Counter", use_container_width=True):
                st.session_state.pop("token_usage", None)
                st.session_state.pop("last_call_tokens", None)
                st.session_state.pop("llm_call_log", None)
                st.rerun()
        else:
            st.caption("No Gemini API calls made in this session yet.")

    # Saved Bookmarks
    bookmarks = st.session_state.get("bookmarks", [])
    if bookmarks:
        st.divider()
        st.subheader("⭐ Bookmarks")
        for b_idx, bm in enumerate(bookmarks):
            b_col1, b_col2 = st.columns([4, 1])
            with b_col1:
                if st.button(
                    f"⭐ {bm['name']}",
                    key=f"bm_load_{bm.get('id', b_idx)}",
                    use_container_width=True,
                ):
                    st.session_state["current_question"] = bm.get("question", "")
                    st.session_state["generated_sql"] = bm.get("sql", "")
                    st.session_state.pop("sql_explanation", None)
                    st.session_state.pop("last_error", None)
                    st.rerun()
            with b_col2:
                if st.button(
                    "🗑️",
                    key=f"bm_del_{bm.get('id', b_idx)}",
                    use_container_width=True,
                    help="Delete bookmark",
                ):
                    st.session_state["bookmarks"] = delete_bookmark(bm["id"])
                    st.rerun()

    # Query History
    history = st.session_state.get("query_history", [])
    if history:
        st.divider()
        h_col1, h_col2 = st.columns([3, 1])
        with h_col1:
            st.subheader("🕒 History")
        with h_col2:
            if st.button("Clear", use_container_width=True):
                clear_history()
                st.session_state["query_history"] = []
                st.rerun()

        for idx, item in enumerate(history):
            badge = "✅" if item["status"] == "ok" else "⚠️"
            label = item["question"]
            if len(label) > 36:
                label = label[:33] + "..."
            if st.button(
                f"{badge} [{item['timestamp']}] {label}",
                key=f"history_btn_{idx}",
                use_container_width=True,
            ):
                st.session_state["current_question"] = item["question"]
                st.session_state["generated_sql"] = item["sql"]
                st.session_state.pop("sql_explanation", None)
                st.session_state.pop("last_error", None)
                st.rerun()


# --- Main Content ---
connected_url = st.session_state.get("connected_db_url")
connected_type = st.session_state.get("connected_db_type", "")

if not connected_url:
    st.info(
        "Enter your database connection details (or upload a SQLite file) in the sidebar and click **Connect** to begin."
    )
    st.stop()

result_schema: dict = {}
try:
    with st.spinner("Loading database schema..."):
        result_schema = load_schema(connected_url, schema_name=active_schema)
except Exception as exc:
    st.error(f"Failed to extract schema: {exc}")
    st.stop()

if not result_schema:
    st.warning("Connected successfully, but no tables were found in this schema.")
    st.stop()

tab_workspace, tab_scratchpad, tab_schema = st.tabs(
    ["💬 Query Workspace", "⌨️ SQL Scratchpad", "🗂️ Schema Explorer"]
)

# --- Tab 1: Query Workspace ---
with tab_workspace:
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
                    raw_questions, _ = _call_llm(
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
                            sql_out, sql_tokens = _generate_sql_for_question(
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
                    sql_out, sql_tokens = _generate_sql_for_question(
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
                    st.session_state.pop("last_error", None)
                    st.session_state.pop("last_failed_sql", None)
                except Exception as exc:
                    st.error(f"Failed to generate SQL: {exc}")

    if "generated_sql" in st.session_state:
        st.subheader("Generated SQL Query")
        st.code(st.session_state["generated_sql"], language="sql")
        if "last_sql_tokens" in st.session_state:
            st.caption(_format_token_caption(st.session_state["last_sql_tokens"]))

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
                    explanation, _ = _call_llm(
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
                        st.session_state["sql_plan_analysis"] = _analyze_sql_plan(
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
            _render_plan_analysis(st.session_state["sql_plan_analysis"])

        if execute_clicked:
            is_valid, validated_or_err = validate_readonly_sql(active_sql)
            if not is_valid:
                st.error(f"Query blocked by safety check: {validated_or_err}")
            else:
                with st.spinner("Executing query..."):
                    try:
                        res_data = _execute_readonly_query(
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
                        _add_history_entry(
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
                        _add_history_entry(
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
                        fix_instruct = generate_fix_instruction(
                            connected_type, schema_text
                        )
                        fix_prompt = build_fix_prompt(
                            question_ctx,
                            st.session_state["last_failed_sql"],
                            st.session_state["last_error"],
                        )
                        raw_fixed, fix_tokens = _call_llm(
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
            _render_results_panel(st.session_state["last_result"], key_prefix="ws")

# --- Tab 2: Direct SQL Scratchpad ---
with tab_scratchpad:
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
                    exp_text, _ = _call_llm(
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
                    st.session_state["scratchpad_plan_analysis"] = _analyze_sql_plan(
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
        _render_plan_analysis(st.session_state["scratchpad_plan_analysis"])

    if run_scratch:
        is_valid, validated_or_err = validate_readonly_sql(scratch_sql)
        if not is_valid:
            st.error(f"Query blocked by safety check: {validated_or_err}")
        else:
            with st.spinner("Executing query..."):
                try:
                    res_data = _execute_readonly_query(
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
                    _add_history_entry(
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
                    raw_fixed, _ = _call_llm(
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
        _render_results_panel(
            st.session_state["scratchpad_result"], key_prefix="scratch"
        )

# --- Tab 3: Schema Explorer ---
with tab_schema:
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

from typing import Any

import pandas as pd
import streamlit as st

from services.connect import (
    build_db_url,
    get_default_port,
    get_engine,
    get_placeholder,
    save_uploaded_sqlite,
    test_connection,
)
from services.llm import format_cost_usd, get_config_value
from services.storage import (
    clear_history,
    delete_bookmark,
    delete_profile,
    save_profile,
)
from ui.helpers import load_db_schemas, reset_query_state
from utils import constant as cnt
from utils.config import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_ROWS,
    DEFAULT_QUERY_TIMEOUT_SECONDS,
    DEFAULT_TEMPERATURE,
    supported_databases,
)


def render_sidebar() -> dict[str, Any]:
    """Render the sidebar and return active schema and query/model settings."""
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
                if st.button(
                    "Save Profile", key=f"save_prof_btn_{profile_key}", type="primary"
                ):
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
            reset_query_state()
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
                        reset_query_state()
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
                        st.session_state.pop("sql_plan_analysis", None)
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
                    st.session_state.pop("sql_plan_analysis", None)
                    st.session_state.pop("last_error", None)
                    st.rerun()

    return {
        "active_schema": active_schema,
        "selected_model": selected_model,
        "selected_temp": selected_temp,
        "max_rows": max_rows,
        "query_timeout": query_timeout,
        "include_samples": include_samples,
    }

import streamlit as st

from services.storage import load_bookmarks, load_history, load_profiles
from ui.helpers import load_schema
from ui.schema_explorer import render_schema_explorer_tab
from ui.scratchpad import render_scratchpad_tab
from ui.sidebar import render_sidebar
from ui.workspace import render_workspace_tab
from utils import constant as cnt

st.set_page_config(
    page_title=cnt.title,
    page_icon="🗄️",
    layout="wide",
)

# Seed persistent local state once per session
if "query_history" not in st.session_state:
    st.session_state["query_history"] = load_history()
if "bookmarks" not in st.session_state:
    st.session_state["bookmarks"] = load_bookmarks()
if "connection_profiles" not in st.session_state:
    st.session_state["connection_profiles"] = load_profiles()

# Header
st.title(f"🗄️ {cnt.title}")
st.caption(cnt.caption)

# Sidebar (connection, profiles, model settings, token usage, bookmarks, history)
settings = render_sidebar()

# Main Content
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
        result_schema = load_schema(
            connected_url, schema_name=settings["active_schema"]
        )
except Exception as exc:
    st.error(f"Failed to extract schema: {exc}")
    st.stop()

if not result_schema:
    st.warning("Connected successfully, but no tables were found in this schema.")
    st.stop()

tab_workspace, tab_scratchpad, tab_schema = st.tabs(
    ["💬 Query Workspace", "⌨️ SQL Scratchpad", "🗂️ Schema Explorer"]
)

with tab_workspace:
    render_workspace_tab(connected_url, connected_type, result_schema, settings)

with tab_scratchpad:
    render_scratchpad_tab(connected_url, connected_type, result_schema, settings)

with tab_schema:
    render_schema_explorer_tab(
        connected_url, result_schema, active_schema=settings["active_schema"]
    )

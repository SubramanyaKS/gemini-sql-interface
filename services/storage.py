from datetime import datetime
import json
from pathlib import Path
from typing import Any
import uuid

DEFAULT_STORAGE_PATH = Path(".local_data") / "state.json"


def _read_state(path: Path = DEFAULT_STORAGE_PATH) -> dict[str, list[dict[str, Any]]]:
    if not path.exists():
        return {"bookmarks": [], "history": [], "profiles": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"bookmarks": [], "history": [], "profiles": []}
        return {
            "bookmarks": list(data.get("bookmarks", [])),
            "history": list(data.get("history", [])),
            "profiles": list(data.get("profiles", [])),
        }
    except Exception:
        return {"bookmarks": [], "history": [], "profiles": []}


def _write_state(
    state: dict[str, list[dict[str, Any]]], path: Path = DEFAULT_STORAGE_PATH
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp_path.replace(path)


def load_bookmarks(path: Path = DEFAULT_STORAGE_PATH) -> list[dict[str, Any]]:
    return _read_state(path)["bookmarks"]


def save_bookmark(
    name: str,
    question: str,
    sql: str,
    db_type: str = "",
    path: Path = DEFAULT_STORAGE_PATH,
) -> list[dict[str, Any]]:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Bookmark name cannot be empty.")
    if not sql.strip():
        raise ValueError("Cannot bookmark an empty SQL query.")

    state = _read_state(path)
    entry = {
        "id": uuid.uuid4().hex[:10],
        "name": clean_name,
        "question": question.strip(),
        "sql": sql.strip(),
        "db_type": db_type,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    state["bookmarks"].insert(0, entry)
    state["bookmarks"] = state["bookmarks"][:50]
    _write_state(state, path)
    return state["bookmarks"]


def delete_bookmark(
    bookmark_id: str, path: Path = DEFAULT_STORAGE_PATH
) -> list[dict[str, Any]]:
    state = _read_state(path)
    state["bookmarks"] = [
        b for b in state["bookmarks"] if b.get("id") != bookmark_id
    ]
    _write_state(state, path)
    return state["bookmarks"]


def load_history(path: Path = DEFAULT_STORAGE_PATH) -> list[dict[str, Any]]:
    return _read_state(path)["history"]


def append_history(
    entry: dict[str, Any],
    max_items: int = 20,
    path: Path = DEFAULT_STORAGE_PATH,
) -> list[dict[str, Any]]:
    state = _read_state(path)
    state["history"].insert(0, entry)
    state["history"] = state["history"][:max_items]
    _write_state(state, path)
    return state["history"]


def clear_history(path: Path = DEFAULT_STORAGE_PATH) -> None:
    state = _read_state(path)
    state["history"] = []
    _write_state(state, path)


def load_profiles(path: Path = DEFAULT_STORAGE_PATH) -> list[dict[str, Any]]:
    return _read_state(path)["profiles"]


def save_profile(
    name: str,
    db_type: str,
    host: str = "",
    port: int | None = None,
    username: str = "",
    database: str = "",
    sqlite_path: str = "",
    path: Path = DEFAULT_STORAGE_PATH,
) -> list[dict[str, Any]]:
    """Save or update a named database connection profile (never stores passwords)."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Profile name cannot be empty.")

    if db_type == "SQLite":
        if not sqlite_path.strip():
            raise ValueError("SQLite file path is required to save a profile.")
        profile_data: dict[str, Any] = {
            "db_type": db_type,
            "sqlite_path": sqlite_path.strip(),
        }
    else:
        if not host.strip() or not database.strip():
            raise ValueError("Host and Database name are required to save a profile.")
        profile_data = {
            "db_type": db_type,
            "host": host.strip(),
            "port": int(port) if port else (3306 if db_type == "MySQL" else 5432),
            "username": username.strip(),
            "database": database.strip(),
        }

    state = _read_state(path)
    existing = next(
        (p for p in state["profiles"] if p.get("name", "").lower() == clean_name.lower()),
        None,
    )
    entry = {
        "id": existing["id"] if existing else uuid.uuid4().hex[:10],
        "name": clean_name,
        **profile_data,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    state["profiles"] = [
        p for p in state["profiles"] if p.get("id") != entry["id"]
    ]
    state["profiles"].insert(0, entry)
    state["profiles"] = state["profiles"][:30]
    _write_state(state, path)
    return state["profiles"]


def delete_profile(
    profile_id: str, path: Path = DEFAULT_STORAGE_PATH
) -> list[dict[str, Any]]:
    state = _read_state(path)
    state["profiles"] = [
        p for p in state["profiles"] if p.get("id") != profile_id
    ]
    _write_state(state, path)
    return state["profiles"]

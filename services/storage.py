from datetime import datetime
import json
from pathlib import Path
from typing import Any
import uuid

DEFAULT_STORAGE_PATH = Path(".local_data") / "state.json"


def _read_state(path: Path = DEFAULT_STORAGE_PATH) -> dict[str, list[dict[str, Any]]]:
    if not path.exists():
        return {"bookmarks": [], "history": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"bookmarks": [], "history": []}
        return {
            "bookmarks": list(data.get("bookmarks", [])),
            "history": list(data.get("history", [])),
        }
    except Exception:
        return {"bookmarks": [], "history": []}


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

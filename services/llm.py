import os
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types
import streamlit as st

from utils.config import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_TEMPERATURE,
)

load_dotenv()


def get_config_value(key: str, default: Any = None) -> Any:
    """Read a setting from Streamlit secrets first, then environment variables."""
    try:
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        pass
    return os.getenv(key, default)


@st.cache_resource(show_spinner=False)
def _get_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=60_000),
    )


def geminiCall(
    prompt: str,
    api_instruct: str,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    """Call Gemini with safe config lookup, optional overrides, and error handling."""
    api_key = get_config_value("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured. Add it to .streamlit/secrets.toml "
            "or set it as an environment variable."
        )

    resolved_model = str(model or get_config_value("GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
    resolved_max_tokens = int(
        max_tokens
        if max_tokens is not None
        else get_config_value("MAXTOKEN", DEFAULT_MAX_TOKENS)
    )
    resolved_temp = float(
        temperature
        if temperature is not None
        else get_config_value("TEMPERATURE", DEFAULT_TEMPERATURE)
    )

    client = _get_client(api_key)
    try:
        response = client.models.generate_content(
            model=resolved_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=api_instruct,
                max_output_tokens=resolved_max_tokens,
                temperature=resolved_temp,
            ),
        )
    except Exception as exc:
        err_str = str(exc)
        if any(code in err_str for code in ("503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED")):
            raise RuntimeError(
                f"Model '{resolved_model}' timed out or is temporarily overloaded. "
                "Try again in a moment or switch to 'gemini-2.5-flash' or 'gemini-2.5-flash-lite' "
                "in sidebar ⚙️ Model & Query Settings."
            ) from exc
        raise RuntimeError(f"Gemini API request failed: {exc}") from exc

    if not response or not getattr(response, "text", None):
        raise RuntimeError(
            "Gemini returned an empty response. Please try rephrasing your question."
        )

    candidates = getattr(response, "candidates", None) or []
    if candidates:
        finish_reason = str(getattr(candidates[0], "finish_reason", "")).upper()
        if "MAX_TOKENS" in finish_reason:
            raise RuntimeError(
                f"Response was truncated because MAXTOKEN ({resolved_max_tokens}) was too low "
                "(thinking models count reasoning tokens toward max_output_tokens). "
                "Increase MAXTOKEN in .streamlit/secrets.toml (e.g., 2048)."
            )

    return response.text.strip()

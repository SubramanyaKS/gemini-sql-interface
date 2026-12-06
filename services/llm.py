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


def _get_config_value(key: str, default: Any = None) -> Any:
    """Read a setting from Streamlit secrets first, then environment variables."""
    try:
        if key in st.secrets:
            return st.secrets[key]
    except Exception:
        # st.secrets raises if no secrets.toml exists
        pass
    return os.getenv(key, default)


@st.cache_resource(show_spinner=False)
def _get_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def geminiCall(prompt: str, api_instruct: str) -> str:
    """Call Gemini with safe config lookup and structured error handling."""
    api_key = _get_config_value("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not configured. Add it to .streamlit/secrets.toml "
            "or set it as an environment variable."
        )

    model = str(_get_config_value("GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
    max_tokens = int(_get_config_value("MAXTOKEN", DEFAULT_MAX_TOKENS))
    temperature = float(_get_config_value("TEMPERATURE", DEFAULT_TEMPERATURE))

    client = _get_client(api_key)
    try:
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=api_instruct,
                max_output_tokens=max_tokens,
                temperature=temperature,
            ),
        )
    except Exception as exc:
        raise RuntimeError(f"Gemini API request failed: {exc}") from exc

    if not response or not getattr(response, "text", None):
        raise RuntimeError(
            "Gemini returned an empty response. Please try rephrasing your question."
        )

    return response.text.strip()

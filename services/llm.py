import os
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types
import streamlit as st

from utils.config import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_PRICING_PER_MILLION_USD,
    DEFAULT_TEMPERATURE,
    FALLBACK_GEMINI_MODEL,
    GEMINI_PRICING_PER_MILLION_USD,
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


def _is_transient_overload(exc: Exception) -> bool:
    err_str = str(exc)
    return any(
        code in err_str
        for code in ("503", "UNAVAILABLE", "504", "DEADLINE_EXCEEDED")
    )


def extract_usage_metadata(response: Any) -> dict[str, int]:
    """Safely extract token counts from a google-genai response."""
    meta = getattr(response, "usage_metadata", None)
    if not meta:
        return {
            "prompt_tokens": 0,
            "output_tokens": 0,
            "thoughts_tokens": 0,
            "total_tokens": 0,
        }

    prompt_tokens = int(getattr(meta, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(meta, "candidates_token_count", 0) or 0)
    thoughts_tokens = int(getattr(meta, "thoughts_token_count", 0) or 0)
    total_tokens = int(getattr(meta, "total_token_count", 0) or 0)
    if total_tokens == 0:
        total_tokens = prompt_tokens + output_tokens + thoughts_tokens

    return {
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "thoughts_tokens": thoughts_tokens,
        "total_tokens": total_tokens,
    }


def estimate_call_cost_usd(model: str, usage: dict[str, int]) -> float:
    """Estimate USD cost for a Gemini API call using per-1M-token rates.

    Thinking tokens are billed at the output token rate.
    """
    normalized = (model or "").strip().lower()
    if normalized.startswith("models/"):
        normalized = normalized[len("models/") :]

    rates = GEMINI_PRICING_PER_MILLION_USD.get(
        normalized, DEFAULT_PRICING_PER_MILLION_USD
    )
    prompt_tokens = max(0, int(usage.get("prompt_tokens", 0) or 0))
    output_tokens = max(0, int(usage.get("output_tokens", 0) or 0))
    thoughts_tokens = max(0, int(usage.get("thoughts_tokens", 0) or 0))

    input_cost = (prompt_tokens / 1_000_000) * rates["input"]
    output_cost = ((output_tokens + thoughts_tokens) / 1_000_000) * rates["output"]
    return input_cost + output_cost


def format_cost_usd(cost_usd: float) -> str:
    """Format a USD cost value cleanly for UI display."""
    if cost_usd <= 0:
        return "$0.0000"
    if cost_usd < 0.0001:
        return "<$0.0001"
    if cost_usd < 0.01:
        return f"${cost_usd:.4f}"
    return f"${cost_usd:.3f}"


def extract_response_text(response: Any) -> str:
    """Extract only text parts from candidates without triggering google-genai's
    non-text part warning (e.g., thought_signature) on response.text.
    """
    candidates = getattr(response, "candidates", None) or []
    if candidates:
        content = getattr(candidates[0], "content", None)
        parts = getattr(content, "parts", None) or []
        text_chunks = [
            part.text
            for part in parts
            if getattr(part, "text", None) and not getattr(part, "thought", False)
        ]
        if text_chunks:
            return "".join(text_chunks).strip()
    fallback = getattr(response, "text", None)
    return fallback.strip() if isinstance(fallback, str) else ""


def _invoke_model_detailed(
    client: genai.Client,
    model: str,
    prompt: str,
    api_instruct: str,
    max_tokens: int,
    temperature: float,
) -> tuple[str, dict[str, int]]:
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=api_instruct,
            max_output_tokens=max_tokens,
            temperature=temperature,
        ),
    )

    if not response:
        raise RuntimeError(
            "Gemini returned an empty response. Please try rephrasing your question."
        )

    candidates = getattr(response, "candidates", None) or []
    if candidates:
        finish_reason = str(getattr(candidates[0], "finish_reason", "")).upper()
        if "MAX_TOKENS" in finish_reason:
            raise RuntimeError(
                f"Response was truncated because MAXTOKEN ({max_tokens}) was too low "
                "(thinking models count reasoning tokens toward max_output_tokens). "
                "Increase MAXTOKEN in .streamlit/secrets.toml (e.g., 2048)."
            )

    text_out = extract_response_text(response)
    if not text_out:
        raise RuntimeError(
            "Gemini returned an empty response. Please try rephrasing your question."
        )

    return text_out, extract_usage_metadata(response)


def _invoke_model(
    client: genai.Client,
    model: str,
    prompt: str,
    api_instruct: str,
    max_tokens: int,
    temperature: float,
) -> str:
    text_out, _ = _invoke_model_detailed(
        client, model, prompt, api_instruct, max_tokens, temperature
    )
    return text_out


def gemini_call_detailed(
    prompt: str,
    api_instruct: str,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    fallback_model: str = FALLBACK_GEMINI_MODEL,
) -> tuple[str, str | None, dict[str, int]]:
    """Call Gemini with automatic fallback on 503/504 and return token usage.

    Returns:
        (response_text, fallback_used_model_or_None, usage_dict)
    """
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
        text_out, usage = _invoke_model_detailed(
            client,
            resolved_model,
            prompt,
            api_instruct,
            resolved_max_tokens,
            resolved_temp,
        )
        return text_out, None, usage
    except Exception as exc:
        if (
            _is_transient_overload(exc)
            and fallback_model
            and resolved_model != fallback_model
        ):
            try:
                text_out, usage = _invoke_model_detailed(
                    client,
                    fallback_model,
                    prompt,
                    api_instruct,
                    resolved_max_tokens,
                    resolved_temp,
                )
                return text_out, fallback_model, usage
            except Exception as fallback_exc:
                raise RuntimeError(
                    f"Model '{resolved_model}' and fallback '{fallback_model}' both failed: {fallback_exc}"
                ) from fallback_exc

        if _is_transient_overload(exc):
            raise RuntimeError(
                f"Model '{resolved_model}' timed out or is temporarily overloaded. "
                "Try again in a moment or switch to 'gemini-2.5-flash' or 'gemini-2.5-flash-lite' "
                "in sidebar ⚙️ Model & Query Settings."
            ) from exc
        raise RuntimeError(f"Gemini API request failed: {exc}") from exc


def gemini_call_with_fallback(
    prompt: str,
    api_instruct: str,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
    fallback_model: str = FALLBACK_GEMINI_MODEL,
) -> tuple[str, str | None]:
    """Backwards-compatible helper returning (response_text, fallback_used)."""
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
        text_out = _invoke_model(
            client,
            resolved_model,
            prompt,
            api_instruct,
            resolved_max_tokens,
            resolved_temp,
        )
        return text_out, None
    except Exception as exc:
        if (
            _is_transient_overload(exc)
            and fallback_model
            and resolved_model != fallback_model
        ):
            text_out = _invoke_model(
                client,
                fallback_model,
                prompt,
                api_instruct,
                resolved_max_tokens,
                resolved_temp,
            )
            return text_out, fallback_model
        raise RuntimeError(f"Gemini API request failed: {exc}") from exc


def geminiCall(
    prompt: str,
    api_instruct: str,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> str:
    """Backwards-compatible wrapper returning only the generated text."""
    text_out, _, _ = gemini_call_detailed(
        prompt,
        api_instruct,
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return text_out

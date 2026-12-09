supported_databases = ["PostgreSQL", "MySQL", "SQLite"]

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
FALLBACK_GEMINI_MODEL = "gemini-2.5-flash-lite"
AVAILABLE_GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-flash-latest",
    "gemini-3.5-flash",
    "gemini-3.8-flash",
]
DEFAULT_MAX_TOKENS = 2048
DEFAULT_TEMPERATURE = 0.2

DEFAULT_MAX_ROWS = 500
SUMMARY_SAMPLE_ROWS = 30
DEFAULT_QUERY_TIMEOUT_SECONDS = 15

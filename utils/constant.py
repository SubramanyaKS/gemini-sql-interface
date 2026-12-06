title = "Text-to-SQL Explorer"
subtitle = "🔌 Connect to Your Relational Database"
caption = "Query PostgreSQL, MySQL, or SQLite using natural language powered by Gemini."
view_schema = "📊 Schema Explorer"
ask_question = "### 🧠 Ask a Question in Natural Language"
enter_question = "Enter your question in natural language:"


def connect_success(db_type: str) -> str:
    return f"Connected to {db_type}"


def connect_failure(db_type: str) -> str:
    return f"Connection to {db_type} encountered an error."

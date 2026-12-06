title = "Text-to-SQL Explorer"
subtitle = "🔌 Connect to Your Relational Database"
caption = "Securely enter your database URL to begin querying with natural language."
view_schema = "📊 View Database Schema"
ask_question = "### 🧠 Ask a Question in Natural Language"
enter_question = "Enter your question in natural language:"


def connect_success(db_type: str) -> str:
    return f"Connection to {db_type} established successfully."


def connect_failure(db_type: str) -> str:
    return f"Connection to {db_type} encountered an error."

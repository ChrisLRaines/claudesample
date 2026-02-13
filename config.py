import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Flask
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-in-prod")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB upload limit
    SESSION_TYPE = "filesystem"
    SESSION_FILE_DIR = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "flask_session"
    )
    SESSION_PERMANENT = False

    # Claude API
    ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
    CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-20250514")
    AI_BATCH_SIZE = int(os.getenv("AI_BATCH_SIZE", "25"))
    AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "4096"))

    # Google Service Account
    GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv(
        "GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json"
    )
    GOOGLE_DRIVE_FOLDER_ID = os.getenv("GOOGLE_DRIVE_FOLDER_ID")

    # Default rule thresholds (overridable in UI)
    DEFAULT_MIN_CLICKS = int(os.getenv("DEFAULT_MIN_CLICKS", "5"))
    DEFAULT_MIN_IMPRESSIONS = int(os.getenv("DEFAULT_MIN_IMPRESSIONS", "10"))
    DEFAULT_MAX_COST_ZERO_CONV = float(
        os.getenv("DEFAULT_MAX_COST_ZERO_CONV", "10.0")
    )
    DEFAULT_MIN_CTR = float(os.getenv("DEFAULT_MIN_CTR", "0.02"))
    DEFAULT_MAX_CPC = float(os.getenv("DEFAULT_MAX_CPC", "5.0"))
    DEFAULT_MIN_CONV_RATE = float(os.getenv("DEFAULT_MIN_CONV_RATE", "0.01"))

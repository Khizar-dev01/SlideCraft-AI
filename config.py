"""SlideCraft AI - application configuration.

All settings are read from environment variables (optionally loaded from a
local ".env" file). API keys are NEVER hardcoded in this project.
"""

import os
from pathlib import Path

# Project root: the folder that contains app.py
BASE_DIR = Path(__file__).resolve().parent


def _load_dotenv(path: Path | None = None) -> None:
    """Tiny .env loader (no external dependency).

    Only sets variables that are not already present in the environment, so
    real environment variables always win over the .env file.
    """
    env_path = path or BASE_DIR / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except OSError:
        # A broken .env file should never crash the app.
        pass


_load_dotenv()


class Config:
    """Central configuration object consumed by app.py and services."""

    # --- Flask ---
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    # Maximum accepted request body (protects the JSON endpoints).
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024  # 2 MB
    JSON_SORT_KEYS = False

    # --- AI provider selection ---
    # "auto" | "gemini" | "openai" | "mock"
    AI_PROVIDER = os.environ.get("AI_PROVIDER", "auto").strip().lower()

    # Google Gemini
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash").strip()

    # OpenAI-compatible APIs (OpenAI, DeepSeek, GLM, local LLM gateways, ...)
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
    OPENAI_BASE_URL = os.environ.get(
        "OPENAI_BASE_URL", "https://api.openai.com/v1"
    ).strip().rstrip("/")
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip()

    # --- AI request behaviour ---
    AI_TIMEOUT = int(os.environ.get("AI_TIMEOUT", "60"))
    AI_MAX_RETRIES = int(os.environ.get("AI_MAX_RETRIES", "2"))

    # --- Presentation generation limits ---
    MIN_SLIDES = 5          # user-facing lower bound
    MAX_SLIDES = 20         # user-facing upper bound
    MAX_EXPORT_SLIDES = 30  # hard cap after manual editing

    # --- Presentation choices offered in the UI ---
    AUDIENCES = [
        "Students", "Professionals", "Executives",
        "Educators", "Technical Team", "General Audience",
    ]
    TONES = [
        "Professional", "Educational", "Creative",
        "Persuasive", "Formal", "Casual",
    ]
    LANGUAGES = [
        "English", "Urdu", "Arabic", "Chinese", "Japanese",
        "Spanish", "French", "German", "Portuguese",
        "Turkish", "Russian", "Hindi",
    ]
    DEFAULT_LANGUAGE = "English"
    DEFAULT_AUDIENCE = "General Audience"
    DEFAULT_TONE = "Professional"

    # --- Paths ---
    OUTPUT_DIR = BASE_DIR / "outputs"
    TEMP_DIR = OUTPUT_DIR / "tmp"

    # --- Product identity ---
    APP_NAME = "SlideCraft AI"
    TAGLINE = "From Ideas to Presentations in Seconds."
    VERSION = "1.0.0"

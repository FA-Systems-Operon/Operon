# AI contribution: 50% or more
"""Application configuration."""

import os


class Settings:
    """Application settings from environment variables."""

    def __init__(self):
        self.DEBUG = os.getenv("DEBUG", "true").lower() == "true"
        # DEBUG, INFO, WARNING, ERROR or CRITICAL. Checked at startup.
        self.LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        self.DATABASE_URL = os.getenv("DATABASE_URL")
        # Create missing tables at startup. compose.prod.yaml turns this off: there
        # the app's database role can't create tables, so run
        # python -m src.create_schema as operon_migrator instead.
        self.AUTO_CREATE_TABLES = (
            os.getenv("AUTO_CREATE_TABLES", "true").lower() == "true"
        )
        self.AI_PROVIDER = os.getenv("AI_PROVIDER", "ollama")
        self.OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        self.OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "").strip()
        # How long to wait for one model reply. Local models can be slow.
        self.OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
        # Managed model for the hosting spike (#221), used when AI_PROVIDER=gemini.
        self.GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
        self.GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
        self.GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "120"))
        # Usage limits (#222). 0 turns a limit off. A draft uses about 2,000 to
        # 7,000 tokens (1 or 2 model calls), so the defaults only stop runaways.
        # Most tokens one model reply may produce.
        self.AI_MAX_OUTPUT_TOKENS = _limit("AI_MAX_OUTPUT_TOKENS", "8000")
        # Most tokens (prompt + reply, every call) one run may use.
        self.AI_RUN_MAX_TOKENS = _limit("AI_RUN_MAX_TOKENS", "20000")
        # Monthly limits, counted from the run records since the 1st (UTC).
        self.AI_MONTHLY_MAX_TOKENS = _limit("AI_MONTHLY_MAX_TOKENS", "0")
        self.AI_MONTHLY_BUDGET_USD = _amount("AI_MONTHLY_BUDGET_USD", "0")
        # Price of the configured model, for the dollar budget (0 for local models).
        self.AI_PRICE_INPUT_PER_MTOK_USD = _amount("AI_PRICE_INPUT_PER_MTOK_USD", "0")
        self.AI_PRICE_OUTPUT_PER_MTOK_USD = _amount("AI_PRICE_OUTPUT_PER_MTOK_USD", "0")
        # With a price missing, runs look free or too cheap and the budget never
        # (or far too late) triggers, so refuse to start instead.
        if self.AI_MONTHLY_BUDGET_USD and not (
            self.AI_PRICE_INPUT_PER_MTOK_USD and self.AI_PRICE_OUTPUT_PER_MTOK_USD
        ):
            raise ValueError(
                "AI_MONTHLY_BUDGET_USD needs the model's prices: set both "
                "AI_PRICE_INPUT_PER_MTOK_USD and AI_PRICE_OUTPUT_PER_MTOK_USD, or set "
                "the budget to 0 and use AI_MONTHLY_MAX_TOKENS instead"
            )
        # Folder where uploaded documents are saved. Relative paths are resolved
        # from the working directory (/code in Docker, so the default is /code/storage).
        self.STORAGE_DIR = os.getenv("STORAGE_DIR", "storage")
        # Uploads larger than this are rejected with 413. Default: 20 MB.
        self.MAX_UPLOAD_BYTES = int(
            os.getenv("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024))
        )
        # Onboarding jobs (#37). The worker polls for pending jobs and recovers
        # jobs whose runner stopped (crash, restart) once their lease runs out.
        self.BACKGROUND_WORKER_ENABLED = (
            os.getenv("BACKGROUND_WORKER_ENABLED", "true").lower() == "true"
        )
        self.JOB_POLL_SECONDS = float(os.getenv("JOB_POLL_SECONDS", "5"))
        # How long one run may take before it counts as abandoned. Keep this
        # longer than OLLAMA_TIMEOUT_SECONDS.
        self.JOB_TIMEOUT_SECONDS = float(os.getenv("JOB_TIMEOUT_SECONDS", "600"))
        # Retries after the first attempt, for temporary failures only.
        self.JOB_RETRY_ATTEMPTS = int(os.getenv("JOB_RETRY_ATTEMPTS", "3"))
        # Wait before retry N is N times this (30s, 60s, 90s, ...).
        self.JOB_RETRY_DELAY_SECONDS = float(os.getenv("JOB_RETRY_DELAY_SECONDS", "30"))


def _limit(name: str, default: str) -> int:
    """A whole, non-negative limit from the environment; 0 means no limit."""
    value = int(os.getenv(name, default))
    if value < 0:
        raise ValueError(f"{name} must be 0 (no limit) or more, not {value}")
    return value


def _amount(name: str, default: str) -> float:
    """A non-negative dollar amount from the environment."""
    value = float(os.getenv(name, default))
    if value < 0:
        raise ValueError(f"{name} must be 0 or more, not {value}")
    return value


settings = Settings()

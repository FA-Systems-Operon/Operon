# AI contribution: 50% or more
"""Application configuration."""

import os

MIN_PEPPER_LENGTH = 32


class Settings:
    """Application settings from environment variables."""

    def __init__(self):
        self.DEBUG = os.getenv("DEBUG", "true").lower() == "true"
        # DEBUG, INFO, WARNING, ERROR or CRITICAL. Checked at startup.
        self.LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").strip().upper()
        self.DATABASE_URL = os.getenv("DATABASE_URL")
        self.ENV = os.getenv("ENV", "development").strip().lower()
        # Secret mixed into every password hash, so a copied database alone cannot be
        # used to guess passwords. Optional in development, required in production.
        # Losing it locks everyone out
        self.PASSWORD_PEPPER = os.getenv("PASSWORD_PEPPER", "").strip()
        if self.ENV == "production" and len(self.PASSWORD_PEPPER) < MIN_PEPPER_LENGTH:
            raise RuntimeError(
                f"PASSWORD_PEPPER must be set to at least {MIN_PEPPER_LENGTH} "
                "characters in production"
            )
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


settings = Settings()

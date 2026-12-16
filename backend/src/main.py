import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

import src.models  # noqa: F401  (importing registers the tables on Base.metadata)
from src.ai import (
    ProviderConfigError,
    ProviderError,
    get_provider,
)
from src.ai.ollama import OllamaProvider
from src.auth import AdminUser
from src.config import settings
from src.db import Base, engine
from src.logging_config import configure_logging
from src.onboarding_jobs import start_worker
from src.routers import (
    artifacts,
    audit_events,
    auth,
    client_access,
    client_profiles,
    clients,
    documents,
    onboarding_jobs,
    playbooks,
    reviews,
)

# Before anything logs. Raises on an unknown LOG_LEVEL so a typo fails loudly.
configure_logging(settings.LOG_LEVEL)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Runs once at startup: create any tables that don't exist yet.

    create_all never alters existing tables, so schema changes need a DB reset
    until Alembic is added back (see backend/README.md). Production skips this
    (AUTO_CREATE_TABLES=false) because the app's role can't create tables.
    """
    if settings.AUTO_CREATE_TABLES:
        Base.metadata.create_all(bind=engine)
    # Picks up pending onboarding jobs, including ones a crash left behind (#37).
    stop_worker = start_worker() if settings.BACKGROUND_WORKER_ENABLED else None
    yield
    if stop_worker is not None:
        stop_worker()


app = FastAPI(
    title="Operon API",
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
    lifespan=lifespan,
)
log.info(
    "Ollama URL: %s | model: %s | log level: %s",
    settings.OLLAMA_BASE_URL,
    settings.OLLAMA_MODEL or "(OLLAMA_MODEL not set)",
    settings.LOG_LEVEL,
)
app.include_router(auth.router)
app.include_router(client_access.router)
app.include_router(artifacts.router)
app.include_router(clients.router)
app.include_router(documents.router)
app.include_router(onboarding_jobs.router)
app.include_router(client_profiles.router)
app.include_router(playbooks.router)
app.include_router(reviews.router)
app.include_router(audit_events.router)


@app.get("/health")
def health():
    return {"status": "ok"}


def check_db():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "ok"
    except SQLAlchemyError as error:
        log.warning("Status check: database unavailable (%s)", type(error).__name__)
        return f"error: {type(error).__name__}"


def check_ollama():
    info = {
        "url": settings.OLLAMA_BASE_URL,
        "configured_model": settings.OLLAMA_MODEL or None,
        "models": [],
        "model_installed": False,
    }
    # Built directly instead of via get_provider(), so the status page still
    # works when OLLAMA_MODEL isn't set yet.
    provider = OllamaProvider(
        base_url=settings.OLLAMA_BASE_URL, model=settings.OLLAMA_MODEL
    )
    try:
        models = provider.list_models(timeout=3)
    except ProviderError as error:
        log.warning("Status check: %s", error)
        info["status"] = f"error: {type(error).__name__}"
        return info
    info.update(
        {
            "status": "ok",
            "models": models,
            "model_installed": bool(settings.OLLAMA_MODEL)
            and settings.OLLAMA_MODEL in models,
        }
    )
    return info


@app.get("/api/v1/status")
def status(admin: AdminUser):
    """Shows whether the database and Ollama can be reached from this container."""
    return {"api": "ok", "db": check_db(), "ollama": check_ollama()}


# Fixed, so this route can't be used to send arbitrary text to the model (#247).
MODEL_TEST_PROMPT = "Say hello."


@app.get("/api/v1/ollama/test")
def ollama_test(admin: AdminUser):
    """Sends one fixed prompt to the model to prove it answers. Off in production."""
    if settings.ENV == "production":
        raise HTTPException(
            status_code=404, detail="The model test is turned off in production"
        )
    try:
        reply = get_provider().generate(MODEL_TEST_PROMPT)
    except ProviderConfigError as error:
        raise HTTPException(status_code=503, detail=str(error))
    except ProviderError as error:
        # The URL, model and raw reply stay in the server log, not the response.
        log.warning(
            "Model test failed: %s | model: %s | reply: %s",
            error,
            settings.OLLAMA_MODEL,
            (getattr(error, "body", None) or "")[:500],
        )
        raise HTTPException(
            status_code=503,
            detail="The AI model is unavailable. Details are in the server log.",
        )
    return {"model": reply.model, "response": reply.text}

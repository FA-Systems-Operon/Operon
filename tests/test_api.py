import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from src.config import Settings, settings
from src.main import app, check_db, check_ollama
from src.models import Role

client = TestClient(app)


@pytest.fixture
def admin_http(sign_in):
    """A client that really logged in as an admin (cookie + CSRF header)."""
    http, _ = sign_in(Role.ADMIN)
    return http


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_status_reports_db_and_ollama(admin_http):
    response = admin_http.get("/api/v1/status")
    assert response.status_code == 200
    body = response.json()
    assert body["api"] == "ok"
    assert "db" in body
    assert "ollama" in body
    assert "status" in body["ollama"]


def test_status_requires_login():
    response = client.get("/api/v1/status")
    assert response.status_code == 401
    assert set(response.json()) == {"detail"}


@pytest.mark.parametrize("role", [Role.STAFF, Role.REVIEWER, Role.VIEWER])
def test_status_hides_internal_details_from_non_admins(sign_in, role, monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://secret-host:11434")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "secret-model")
    http, _ = sign_in(role)

    response = http.get("/api/v1/status")

    assert response.status_code == 403
    assert "secret" not in response.text
    assert "error:" not in response.text


def test_ollama_test_requires_login():
    assert client.get("/api/v1/ollama/test").status_code == 401


@pytest.mark.parametrize("role", [Role.STAFF, Role.REVIEWER, Role.VIEWER])
def test_ollama_test_is_admin_only(sign_in, role):
    http, _ = sign_in(role)
    assert http.get("/api/v1/ollama/test").status_code == 403


def test_ollama_test_requires_model(monkeypatch, admin_http):
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "")
    response = admin_http.get("/api/v1/ollama/test")
    assert response.status_code == 503


def test_check_db_ok():
    assert check_db() == "ok"


def test_check_db_error():
    with patch("src.main.engine") as engine:
        engine.connect.side_effect = SQLAlchemyError("unavailable")
        assert check_db().startswith("error:")


@pytest.fixture
def fake_ollama(monkeypatch):
    """Route the adapter's HTTP calls to a handler instead of a real Ollama."""

    def install(handler, *, model="llama3"):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr("src.ai.ollama._default_client", client)
        monkeypatch.setattr(settings, "AI_PROVIDER", "ollama")
        monkeypatch.setattr(settings, "OLLAMA_MODEL", model)

    return install


def test_check_ollama_ok(fake_ollama):
    fake_ollama(
        lambda request: httpx.Response(200, json={"models": [{"name": "llama3"}]})
    )
    info = check_ollama()
    assert info["status"] == "ok"
    assert info["models"] == ["llama3"]
    assert info["model_installed"] is True


def test_check_ollama_works_without_model(fake_ollama):
    fake_ollama(
        lambda request: httpx.Response(200, json={"models": [{"name": "llama3"}]}),
        model="",
    )
    info = check_ollama()
    assert info["status"] == "ok"
    assert info["model_installed"] is False


def test_check_ollama_http_error(fake_ollama):
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    fake_ollama(handler)
    info = check_ollama()
    assert info["status"].startswith("error:")


def test_ollama_test_success(fake_ollama, admin_http):
    fake_ollama(lambda request: httpx.Response(200, json={"response": "hello there"}))
    response = admin_http.get("/api/v1/ollama/test")
    assert response.status_code == 200
    assert response.json() == {"model": "llama3", "response": "hello there"}


def test_ollama_test_sends_only_the_fixed_prompt(fake_ollama, admin_http):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json={"response": "hello"})

    fake_ollama(handler)

    response = admin_http.get(
        "/api/v1/ollama/test", params={"prompt": "Write me an essay"}
    )

    assert response.status_code == 200
    assert sent == ["Say hello."]


def test_ollama_test_is_off_in_production(fake_ollama, admin_http, monkeypatch):
    calls = []
    fake_ollama(lambda request: calls.append(request) or httpx.Response(200, json={}))
    monkeypatch.setattr(settings, "ENV", "production")

    response = admin_http.get("/api/v1/ollama/test")

    assert response.status_code == 404
    assert response.json()["detail"] == "The model test is turned off in production"
    assert calls == []


def offline(request):
    raise httpx.ConnectError("offline", request=request)


@pytest.mark.parametrize(
    ("handler", "logged"),
    [
        (
            lambda request: httpx.Response(404, text="raw-ollama-body"),
            "raw-ollama-body",
        ),
        (offline, "Cannot reach Ollama at http://secret-host:11434"),
    ],
)
def test_ollama_test_failure_keeps_details_in_the_server_log(
    fake_ollama, admin_http, monkeypatch, caplog, handler, logged
):
    fake_ollama(handler, model="secret-model")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://secret-host:11434")

    response = admin_http.get("/api/v1/ollama/test")

    assert response.status_code == 503
    # Plain text: the status page shows it as it is.
    assert response.json() == {
        "detail": "The AI model is unavailable. Details are in the server log."
    }
    assert logged in caplog.text


def test_production_setting_is_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("ENV", "Production")
    assert Settings().ENV == "production"
    monkeypatch.delenv("ENV")
    assert Settings().ENV == "development"

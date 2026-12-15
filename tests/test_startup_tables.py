# AI contribution: 50% or more
"""Startup creates missing tables only when AUTO_CREATE_TABLES is on."""

import pytest
from fastapi.testclient import TestClient

from src.config import settings
from src.db import Base
from src.main import app


@pytest.fixture
def create_all_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(Base.metadata, "create_all", lambda **kw: calls.append(kw))
    return calls


def test_startup_creates_tables_by_default(monkeypatch, create_all_calls):
    monkeypatch.setattr(settings, "AUTO_CREATE_TABLES", True)
    with TestClient(app):  # "with" runs the app's startup
        pass
    assert len(create_all_calls) == 1


def test_startup_leaves_tables_alone_in_production(monkeypatch, create_all_calls):
    # In production the app's role can't create tables, so startup must not try.
    monkeypatch.setattr(settings, "AUTO_CREATE_TABLES", False)
    with TestClient(app):
        pass
    assert create_all_calls == []

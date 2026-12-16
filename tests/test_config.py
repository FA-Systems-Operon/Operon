# AI contribution: 50% or more
import pytest

from src.config import Settings


def test_settings_read_database_url_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("DEBUG", "false")
    settings = Settings()
    assert settings.DATABASE_URL == "sqlite+pysqlite:///:memory:"
    assert settings.DEBUG is False


def test_tables_are_created_at_startup_by_default(monkeypatch):
    monkeypatch.delenv("AUTO_CREATE_TABLES", raising=False)
    assert Settings().AUTO_CREATE_TABLES is True


def test_production_can_turn_off_creating_tables_at_startup(monkeypatch):
    # compose.prod.yaml sets this: the app's role there can't create tables.
    monkeypatch.setenv("AUTO_CREATE_TABLES", "false")
    assert Settings().AUTO_CREATE_TABLES is False


def test_development_does_not_need_a_pepper(monkeypatch):
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("PASSWORD_PEPPER", raising=False)
    assert Settings().PASSWORD_PEPPER == ""


def test_production_refuses_to_start_without_a_pepper(monkeypatch):
    # compose.prod.yaml sets ENV=production.
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("PASSWORD_PEPPER", raising=False)
    with pytest.raises(RuntimeError, match="PASSWORD_PEPPER"):
        Settings()


def test_production_refuses_a_short_pepper(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("PASSWORD_PEPPER", "too-short")
    with pytest.raises(RuntimeError, match="PASSWORD_PEPPER"):
        Settings()


def test_production_starts_with_a_long_pepper(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("PASSWORD_PEPPER", "x" * 32)
    assert Settings().PASSWORD_PEPPER == "x" * 32

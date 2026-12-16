# AI contribution: 50% or more
"""compose.prod.yaml keeps the backend off the superuser."""

from pathlib import Path

COMPOSE_PROD = Path(__file__).resolve().parents[1] / "compose.prod.yaml"
CADDYFILE = COMPOSE_PROD.with_name("Caddyfile")


def _backend_database_url() -> str:
    lines = [
        line.strip()
        for line in COMPOSE_PROD.read_text().splitlines()
        if line.strip().startswith("DATABASE_URL:")
    ]
    assert len(lines) == 1, "expected one DATABASE_URL, for the backend"
    return lines[0]


def test_backend_connects_as_the_app_role():
    url = _backend_database_url()
    assert "postgresql://operon_app:${OPERON_APP_PASSWORD" in url


def test_backend_does_not_use_the_superuser():
    url = _backend_database_url()
    assert "operon_user" not in url
    assert "POSTGRES_PASSWORD" not in url


def test_backend_does_not_create_tables_at_startup():
    assert 'AUTO_CREATE_TABLES: "false"' in COMPOSE_PROD.read_text()


def test_backend_requires_a_password_pepper():
    # The ":?" makes compose refuse to start when PASSWORD_PEPPER is not set.
    assert "PASSWORD_PEPPER: ${PASSWORD_PEPPER:?" in COMPOSE_PROD.read_text()


def test_session_cookies_are_secure_in_production():
    assert 'COOKIE_SECURE: "true"' in COMPOSE_PROD.read_text()


def test_caddy_publishes_http_and_https_ports():
    text = COMPOSE_PROD.read_text()
    # 80 serves the redirect and certificate challenge, 443 serves TLS.
    for port in ('"80:80"', '"443:443"', '"443:443/udp"'):
        assert port in text


def test_only_the_proxy_publishes_ports():
    assert COMPOSE_PROD.read_text().count("ports:") == 1


def test_caddy_gets_the_domain():
    assert "DOMAIN: ${DOMAIN:?" in COMPOSE_PROD.read_text()


def test_caddy_serves_https_with_hsts():
    text = CADDYFILE.read_text()
    assert "auto_https off" not in text
    assert "http://" not in text
    assert "Strict-Transport-Security" in text

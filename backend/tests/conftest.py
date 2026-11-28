"""Configuração dos testes de integração com MySQL."""

import os

import pytest

os.environ.setdefault("APP_ENV", "testing")
os.environ.setdefault("DB_NAME", "wepay_test")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-at-least-32-bytes")
os.environ.setdefault("ALLOW_EMAIL_TEST", "false")

if os.environ["APP_ENV"].strip().lower() != "testing":
    raise RuntimeError(
        "Os testes do backend só podem ser executados com APP_ENV=testing."
    )

if os.environ["DB_NAME"].strip() != "wepay_test":
    raise RuntimeError(
        "Os testes do backend só podem usar o banco isolado DB_NAME=wepay_test."
    )

from app import create_app
from database.connection import (
    _connect_mysql,
    cursor_for,
    get_connection_context,
    initialize_database,
)
from database.test_safety import (
    TEST_DATA_TABLES,
    locked_test_database,
    reset_test_database,
)
from services.email_service import EmailService
from utils.rate_limiter import limiter

flask_app = create_app()


@pytest.fixture(scope="session", autouse=True)
def initialize_test_database():
    """Serialize backend test sessions that share the disposable MySQL schema."""
    with locked_test_database(_connect_mysql, initialize_database):
        yield


@pytest.fixture(autouse=True)
def database_reset():
    """Remove dados do banco de testes sem apagar seu schema MySQL."""
    flask_app.config.update(TESTING=True)
    limiter.reset()
    reset_test_database(
        get_connection_context,
        cursor_for,
        TEST_DATA_TABLES,
    )


@pytest.fixture(autouse=True)
def prevent_external_services(monkeypatch):
    def reject_external_request(service, args, kwargs):
        pytest.fail(
            f"{service} requests must be mocked in tests "
            f"({len(args)} positional and {len(kwargs)} keyword arguments)."
        )

    def prevent_email_delivery(*args, **kwargs):
        del args, kwargs
        return False

    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(prevent_email_delivery),
    )
    monkeypatch.setattr(
        "services.notificacao_service.HTTPSConnection",
        lambda *args, **kwargs: reject_external_request("Push", args, kwargs),
    )
    monkeypatch.setattr(
        "services.gemini_service.genai.Client",
        lambda *args, **kwargs: reject_external_request("Gemini", args, kwargs),
    )

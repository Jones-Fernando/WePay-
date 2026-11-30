import pytest

from config import (
    _validate_database_name_for_environment,
    _validate_email_provider,
    _validate_password_reset_url,
    _validate_production_database_credentials,
    _validate_production_database_tls,
    _parse_cors_origins,
)


def test_email_provider_accepts_existing_providers_case_insensitively():
    assert _validate_email_provider(" SMTP ", "") == "smtp"
    assert _validate_email_provider(" Resend ", "configured-key") == "resend"


def test_gmail_provider_requires_oauth_credentials_and_official_sender():
    assert _validate_email_provider(
        " Gmail ",
        "",
        "client-id",
        "client-secret",
        "refresh-token",
        "WePay <wepayfinanceapp@gmail.com>",
    ) == "gmail"

    with pytest.raises(RuntimeError, match="GMAIL_CLIENT_ID"):
        _validate_email_provider(
            "gmail",
            "",
            email_from="WePay <wepayfinanceapp@gmail.com>",
        )

    with pytest.raises(RuntimeError, match="EMAIL_FROM"):
        _validate_email_provider(
            "gmail",
            "",
            "client-id",
            "client-secret",
            "refresh-token",
            "WePay <other@example.com>",
        )


def test_email_provider_rejects_unknown_provider():
    with pytest.raises(RuntimeError, match="EMAIL_PROVIDER"):
        _validate_email_provider("unknown", "")


def test_resend_provider_requires_api_key():
    with pytest.raises(RuntimeError, match="RESEND_API_KEY"):
        _validate_email_provider("resend", "")


def test_default_cors_origins_allow_expo_web_on_localhost():
    assert _parse_cors_origins(None, "development") == [
        "http://localhost:8081",
        "http://127.0.0.1:8081",
    ]


def test_development_cors_keeps_configured_origins_and_adds_expo_defaults():
    assert _parse_cors_origins(
        "http://localhost:3000",
        "development",
    ) == [
        "http://localhost:3000",
        "http://localhost:8081",
        "http://127.0.0.1:8081",
    ]


def test_other_environments_use_only_configured_cors_origins():
    assert _parse_cors_origins(
        "https://wepay.example.com",
        "production",
    ) == ["https://wepay.example.com"]


@pytest.mark.parametrize("environment", ["development", "production", "migration"])
def test_non_test_environment_rejects_the_backend_test_database(environment):
    with pytest.raises(RuntimeError, match="reservado aos testes"):
        _validate_database_name_for_environment(environment, "wepay_test")


def test_testing_environment_can_use_the_backend_test_database():
    _validate_database_name_for_environment("testing", "wepay_test")


@pytest.mark.parametrize(
    "reset_url",
    [
        "http://wepay.example.com/redefinir-senha",
        "exp://192.168.1.10:8081/--/redefinir-senha",
        "ftp://wepay.example.com/redefinir-senha",
        "https://",
        "https://user:password@wepay.example.com/redefinir-senha",
    ],
)
def test_production_rejects_insecure_password_reset_urls(reset_url):
    with pytest.raises(RuntimeError, match="PASSWORD_RESET_URL"):
        _validate_password_reset_url("production", reset_url)


@pytest.mark.parametrize(
    "reset_url",
    [
        "https://wepay.example.com/redefinir-senha",
        "wepay://redefinir-senha",
    ],
)
def test_production_accepts_secure_password_reset_urls(reset_url):
    _validate_password_reset_url("production", reset_url)


def test_non_production_allows_expo_go_password_reset_url():
    _validate_password_reset_url(
        "development",
        "exp://192.168.1.10:8081/--/redefinir-senha",
    )


@pytest.mark.parametrize("user", ["", " ", "root", "ROOT"])
def test_production_database_rejects_empty_or_root_users(user):
    with pytest.raises(RuntimeError, match="DB_USER deve ser uma conta dedicada"):
        _validate_production_database_credentials(user, "configured-password")


@pytest.mark.parametrize("password", ["", " ", "\t"])
def test_production_database_rejects_empty_passwords(password):
    with pytest.raises(RuntimeError, match="DB_PASSWORD deve ser configurada"):
        _validate_production_database_credentials("wepay_app", password)


def test_production_database_accepts_dedicated_account_with_password():
    _validate_production_database_credentials("wepay_app", "configured-password")


@pytest.mark.parametrize("ca_path", ["", " "])
def test_production_database_rejects_missing_tls_ca(ca_path):
    with pytest.raises(RuntimeError, match="DB_SSL_CA deve apontar"):
        _validate_production_database_tls(ca_path)


def test_production_database_rejects_missing_tls_ca_file(tmp_path):
    with pytest.raises(RuntimeError, match="arquivo CA existente"):
        _validate_production_database_tls(str(tmp_path / "missing-ca.pem"))


def test_production_database_accepts_existing_tls_ca_file(tmp_path):
    ca_file = tmp_path / "mysql-ca.pem"
    ca_file.write_text("test CA", encoding="utf-8")

    assert _validate_production_database_tls(str(ca_file)) == str(ca_file)

import ssl

import httpx
import pytest
from email import message_from_string

import services.email_service as email_service
from services.email_service import EmailService
from services.gmail_email_provider import (
    PermanentEmailError,
    RetryableEmailError,
)

_enviar_email = EmailService._enviar_email


@pytest.fixture(autouse=True)
def smtp_is_default(monkeypatch):
    monkeypatch.setattr("services.email_service.Config.EMAIL_PROVIDER", "smtp")


def test_smtp_is_not_opened_when_credentials_are_missing(monkeypatch):
    monkeypatch.setattr("services.email_service.Config.EMAIL_REMETENTE", "")
    monkeypatch.setattr("services.email_service.Config.EMAIL_SENHA_APP", "secret")
    monkeypatch.setattr(
        "services.email_service.smtplib.SMTP",
        lambda *_args, **_kwargs: pytest.fail("SMTP must not be opened."),
    )
    monkeypatch.setattr(
        "services.email_service.smtplib.SMTP_SSL",
        lambda *_args, **_kwargs: pytest.fail("SMTP must not be opened."),
    )

    assert _enviar_email(
        "pessoa@example.com", "Assunto", "Corpo"
    ) is False


def test_gmail_retryable_failure_reaches_outbox_but_not_direct_callers(
    monkeypatch,
):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER",
        "gmail",
    )

    def fail_temporarily(*_args, **_kwargs):
        raise RetryableEmailError(
            "gmail_server_error",
            http_status=503,
        )

    monkeypatch.setattr(
        "services.email_service.GmailEmailProvider.enviar",
        fail_temporarily,
    )

    assert _enviar_email(
        "pessoa@example.com",
        "Assunto",
        "Corpo",
    ) is False

    with pytest.raises(RetryableEmailError) as error:
        _enviar_email(
            "pessoa@example.com",
            "Assunto",
            "Corpo",
            idempotency_key="password-reset-outbox/42",
        )

    assert error.value.category == "gmail_server_error"
    assert error.value.http_status == 503


def test_smtp_submission_uses_starttls_and_sends_multipart_message(monkeypatch):
    calls = []
    tls_context = object()

    class SMTPDouble:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            calls.append(("ehlo",))

        def starttls(self, context):
            calls.append(("starttls", context))

        def login(self, username, password):
            calls.append(("login", username, password))

        def sendmail(self, sender, recipient, message):
            calls.append(("sendmail", sender, recipient, message))

    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_REMETENTE", "sender@example.com"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SENHA_APP", "app-secret"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SERVER", "smtp.example.com"
    )
    monkeypatch.setattr("services.email_service.Config.EMAIL_PORT", 587)
    monkeypatch.setattr(
        "services.email_service.ssl.create_default_context",
        lambda: tls_context,
    )
    monkeypatch.setattr(
        "services.email_service.smtplib.SMTP",
        lambda *args, **kwargs: calls.append(("connect", args, kwargs))
        or SMTPDouble(),
    )

    assert _enviar_email(
        "recipient@example.com",
        "WePay Test",
        "Plain body",
        "<p>HTML body</p>",
    ) is True

    assert calls[0] == (
        "connect",
        ("smtp.example.com", 587),
        {"timeout": 15},
    )
    assert [call[0] for call in calls] == [
        "connect",
        "ehlo",
        "starttls",
        "ehlo",
        "login",
        "sendmail",
    ]
    assert calls[2] == ("starttls", tls_context)
    assert calls[4] == ("login", "sender@example.com", "app-secret")
    _, sender, recipient, message = calls[5]
    assert sender == "sender@example.com"
    assert recipient == "recipient@example.com"
    parsed_message = message_from_string(message)
    assert parsed_message["Subject"] == "WePay Test"
    parts = [
        part.get_payload(decode=True).decode("utf-8")
        for part in parsed_message.walk()
        if part.get_content_maintype() == "text"
    ]
    assert parts == ["Plain body", "<p>HTML body</p>"]


def test_smtp_ssl_submission_uses_secure_connection(monkeypatch):
    calls = []
    tls_context = object()

    class SMTPDouble:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def login(self, username, password):
            calls.append(("login", username, password))

        def sendmail(self, sender, recipient, _message):
            calls.append(("sendmail", sender, recipient))

    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_REMETENTE", "sender@example.com"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SENHA_APP", "app-secret"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SERVER", "smtp.example.com"
    )
    monkeypatch.setattr("services.email_service.Config.EMAIL_PORT", 465)
    monkeypatch.setattr(
        "services.email_service.ssl.create_default_context",
        lambda: tls_context,
    )
    monkeypatch.setattr(
        "services.email_service.smtplib.SMTP_SSL",
        lambda *args, **kwargs: calls.append(("connect", args, kwargs))
        or SMTPDouble(),
    )
    monkeypatch.setattr(
        "services.email_service.smtplib.SMTP",
        lambda *_args, **_kwargs: pytest.fail("Port 465 must use SMTP_SSL."),
    )

    assert _enviar_email(
        "recipient@example.com", "Assunto", "Corpo"
    ) is True
    assert calls == [
        (
            "connect",
            ("smtp.example.com", 465),
            {"timeout": 15, "context": tls_context},
        ),
        ("login", "sender@example.com", "app-secret"),
        ("sendmail", "sender@example.com", "recipient@example.com"),
    ]


@pytest.mark.parametrize("port", [465, 587])
def test_smtp_tls_failures_are_logged_and_reported_as_failure(
    monkeypatch, caplog, port
):
    class SMTPDouble:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def ehlo(self):
            return None

        def starttls(self, context):
            raise ssl.SSLError("certificate verification failed")

    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_REMETENTE", "sender@example.com"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SENHA_APP", "app-secret"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SERVER", "smtp.example.com"
    )
    monkeypatch.setattr("services.email_service.Config.EMAIL_PORT", port)
    monkeypatch.setattr(
        "services.email_service.ssl.create_default_context",
        ssl.create_default_context,
    )
    if port == 465:
        def fail_implicit_tls(*_args, **_kwargs):
            raise ssl.SSLError("certificate verification failed")

        monkeypatch.setattr(
            "services.email_service.smtplib.SMTP_SSL",
            fail_implicit_tls,
        )
        monkeypatch.setattr(
            "services.email_service.smtplib.SMTP",
            lambda *_args, **_kwargs: pytest.fail(
                "Port 465 must use implicit TLS."
            ),
        )
    else:
        monkeypatch.setattr(
            "services.email_service.smtplib.SMTP",
            lambda *_args, **_kwargs: SMTPDouble(),
        )
        monkeypatch.setattr(
            "services.email_service.smtplib.SMTP_SSL",
            lambda *_args, **_kwargs: pytest.fail(
                "STARTTLS test must not use implicit TLS."
            ),
        )

    assert _enviar_email(
        "recipient@example.com", "Assunto", "Corpo"
    ) is False
    assert "Falha ao enviar e-mail SMTP" in caplog.text


def test_smtp_errors_are_logged_and_reported_as_failure(monkeypatch, caplog):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_REMETENTE", "sender@example.com"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SENHA_APP", "app-secret"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_SERVER", "smtp.example.com"
    )
    monkeypatch.setattr("services.email_service.Config.EMAIL_PORT", 587)

    def fail_connect(*_args, **_kwargs):
        raise OSError("SMTP unavailable")

    monkeypatch.setattr("services.email_service.smtplib.SMTP", fail_connect)

    assert _enviar_email(
        "recipient@example.com", "Assunto", "Corpo"
    ) is False
    assert "Falha ao enviar e-mail SMTP" in caplog.text


def test_resend_submission_uses_http_api_and_idempotency_key(monkeypatch):
    calls = []
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", "test-api-key"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_FROM",
        "onboarding@resend.dev",
    )

    def fake_post(url, *, headers, json, timeout):
        calls.append((url, headers, json, timeout))
        return httpx.Response(
            200,
            json={"id": "resend-email-id"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(email_service.httpx, "post", fake_post)

    assert _enviar_email(
        "recipient@example.com",
        "WePay recovery",
        "Plain body",
        "<p>HTML body</p>",
        idempotency_key="password-reset-outbox/42",
    )

    url, headers, payload, timeout = calls[0]
    assert url == "https://api.resend.com/emails"
    assert headers == {
        "Authorization": "Bearer test-api-key",
        "Content-Type": "application/json",
        "Idempotency-Key": "password-reset-outbox/42",
    }
    assert payload == {
        "from": "onboarding@resend.dev",
        "to": ["recipient@example.com"],
        "subject": "WePay recovery",
        "text": "Plain body",
        "html": "<p>HTML body</p>",
    }
    assert timeout == 15.0


@pytest.mark.parametrize("status_code", [400, 401, 429, 500])
def test_resend_http_errors_are_reported_without_exposing_api_key(
    monkeypatch, caplog, status_code
):
    api_key = "private-test-api-key"
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", api_key
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_FROM",
        "onboarding@resend.dev",
    )

    def fake_post(url, **_kwargs):
        return httpx.Response(
            status_code,
            json={"message": "request rejected"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(email_service.httpx, "post", fake_post)

    assert _enviar_email(
        "recipient@example.com", "Subject", "Body"
    ) is False
    assert f"HTTP {status_code}" in caplog.text
    assert api_key not in caplog.text


def test_resend_timeout_is_reported_as_failure(monkeypatch, caplog):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", "test-api-key"
    )
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_FROM",
        "onboarding@resend.dev",
    )

    def timeout(*_args, **_kwargs):
        raise httpx.TimeoutException("request timed out")

    monkeypatch.setattr(email_service.httpx, "post", timeout)

    assert _enviar_email(
        "recipient@example.com", "Subject", "Body"
    ) is False
    assert "Tempo limite excedido" in caplog.text
    assert "test-api-key" not in caplog.text


def test_resend_network_error_is_reported_as_failure(monkeypatch, caplog):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", "test-api-key"
    )

    def fail_connect(url, **_kwargs):
        raise httpx.ConnectError(
            "connection refused",
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(email_service.httpx, "post", fail_connect)

    assert _enviar_email(
        "recipient@example.com", "Subject", "Body"
    ) is False
    assert "ConnectError" in caplog.text
    assert "test-api-key" not in caplog.text


def test_resend_rejects_success_response_without_message_id(monkeypatch):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", "test-api-key"
    )
    monkeypatch.setattr(
        "services.email_service.httpx.post",
        lambda url, **_kwargs: httpx.Response(
            200,
            json={"unexpected": "response"},
            request=httpx.Request("POST", url),
        ),
    )

    assert _enviar_email(
        "recipient@example.com", "Subject", "Body"
    ) is False


def test_resend_missing_api_key_does_not_make_request(monkeypatch):
    monkeypatch.setattr(
        "services.email_service.Config.EMAIL_PROVIDER", "resend"
    )
    monkeypatch.setattr(
        "services.email_service.Config.RESEND_API_KEY", ""
    )
    monkeypatch.setattr(
        "services.email_service.httpx.post",
        lambda *_args, **_kwargs: pytest.fail(
            "Resend must not be called without an API key."
        ),
    )

    assert _enviar_email(
        "recipient@example.com", "Subject", "Body"
    ) is False


def test_email_test_message_uses_expected_subject_and_body(monkeypatch):
    sent = []
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: sent.append(args) or True),
    )

    assert EmailService.enviar_email_teste("recipient@example.com") is True
    assert sent == [
        (
            "recipient@example.com",
            "WePay - Teste de Email",
            "Este é um email de teste do WePay.",
        )
    ]


def test_group_invitation_email_contains_deep_link_and_escapes_group_name(monkeypatch):
    emails = []
    monkeypatch.setattr(
        "services.email_service.Config.FRONTEND_URL",
        "https://wepay.example.com/",
    )
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: emails.append(args) or True),
    )

    enviado = EmailService.enviar_convite(
        "pessoa@example.com", "Grupo <Teste>", "token-de-convite"
    )

    assert enviado is True
    destino, assunto, texto, html = emails[0]
    assert destino == "pessoa@example.com"
    assert assunto == "WePay - Convite para Grupo <Teste>"
    assert "https://wepay.example.com/convite?token=token-de-convite" in texto
    assert "Grupo &lt;Teste&gt;" in html
    assert "href='https://wepay.example.com/convite?token=token-de-convite'" in html


def test_group_invitation_reports_permanent_provider_failure(monkeypatch):
    def reject_permanently(*_args, **_kwargs):
        raise PermanentEmailError("Gmail OAuth authorization was rejected.")

    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(reject_permanently),
    )

    assert not EmailService.enviar_convite(
        "pessoa@example.com",
        "Grupo",
        "token-de-convite",
    )


def test_password_recovery_email_contains_clickable_web_link(monkeypatch):
    emails = []
    monkeypatch.setattr(
        "services.email_service.Config.PASSWORD_RESET_URL", ""
    )
    monkeypatch.setattr(
        "services.email_service.Config.FRONTEND_URL",
        "https://wepay.example.com/",
    )
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: emails.append(args) or True),
    )

    enviado = EmailService.enviar_recuperacao_senha(
        "pessoa@example.com", "recovery-token"
    )

    assert enviado is True
    destino, assunto, texto, html = emails[0]
    link = (
        "https://wepay.example.com/redefinir-senha"
        "?token=recovery-token"
    )
    assert destino == "pessoa@example.com"
    assert assunto == "WePay - Recuperação de senha"
    assert link in texto
    assert f"href='{link}'" in html
    assert "30 minutos" in texto


def test_password_recovery_uses_configured_github_pages_reset_url(monkeypatch):
    emails = []
    monkeypatch.setattr(
        "services.email_service.Config.PASSWORD_RESET_URL",
        "https://jones-fernando.github.io/WePay-/redefinir-senha",
    )
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: emails.append(args) or True),
    )

    assert EmailService.enviar_recuperacao_senha(
        "pessoa@example.com", "recovery-token"
    )

    expected_link = (
        "https://jones-fernando.github.io/WePay-/redefinir-senha"
        "?token=recovery-token"
    )
    assert expected_link in emails[0][2]
    assert f"href='{expected_link}'" in emails[0][3]


def test_password_recovery_passes_outbox_idempotency_key(monkeypatch):
    calls = []
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(
            lambda *args, **kwargs: calls.append((args, kwargs)) or True
        ),
    )

    assert EmailService.enviar_recuperacao_senha(
        "pessoa@example.com",
        "recovery-token",
        idempotency_key="password-reset-outbox/42",
    )
    assert calls[0][1] == {
        "idempotency_key": "password-reset-outbox/42"
    }


def test_password_recovery_email_uses_app_deep_link_when_configured(monkeypatch):
    emails = []
    monkeypatch.setattr(
        "services.email_service.Config.PASSWORD_RESET_URL",
        "exp://192.168.0.105:8081/--/redefinir-senha",
    )
    monkeypatch.setattr(
        "services.email_service.Config.FRONTEND_URL",
        "https://wepay.example.com",
    )
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: emails.append(args) or True),
    )

    assert EmailService.enviar_recuperacao_senha(
        "pessoa@example.com", "recovery-token"
    )

    link = "exp://192.168.0.105:8081/--/redefinir-senha?token=recovery-token"
    web_link = "https://wepay.example.com/redefinir-senha?token=recovery-token"
    assert link in emails[0][2]
    assert web_link in emails[0][2]
    assert "Abra no app" in emails[0][2]
    assert "Versão web" in emails[0][3]
    assert f"href='{link}'" in emails[0][3]
    assert f"href='{web_link}'" in emails[0][3]


def test_password_recovery_web_reset_url_does_not_add_app_link(monkeypatch):
    emails = []
    monkeypatch.setattr(
        "services.email_service.Config.PASSWORD_RESET_URL",
        "http://192.168.0.105:8081/redefinir-senha",
    )
    monkeypatch.setattr(
        EmailService,
        "_enviar_email",
        staticmethod(lambda *args: emails.append(args) or True),
    )

    assert EmailService.enviar_recuperacao_senha(
        "pessoa@example.com", "recovery-token"
    )

    link = "http://192.168.0.105:8081/redefinir-senha?token=recovery-token"
    assert link in emails[0][2]
    assert "exp://" not in emails[0][2]
    assert "wepay://" not in emails[0][2]


def test_recovery_email_scheduling_uses_persistent_outbox(monkeypatch):
    enfileirados = []
    connection = object()
    monkeypatch.setattr(
        email_service.EmailOutboxModel,
        "enfileirar",
        lambda *args: enfileirados.append(args),
    )

    assert EmailService.agendar_recuperacao_senha(
        7, 11, "pessoa@example.com", "recovery-token", connection
    )
    assert enfileirados == [
        (7, 11, "pessoa@example.com", "recovery-token", connection)
    ]

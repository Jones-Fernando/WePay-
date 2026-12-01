import base64
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from google.auth.exceptions import RefreshError, TransportError

from services import gmail_email_provider
from services.email_service import EmailService
from services.gmail_email_provider import (
    GmailEmailProvider,
    PermanentEmailError,
    RetryableEmailError,
)

_enviar_email = EmailService._enviar_email


class FakeCredentials:
    issued_tokens = ["fake-access-token", "fake-refreshed-access-token"]
    instances = []
    refresh_error: Exception | None = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.token = None
        self.refresh_calls = 0
        self.__class__.instances.append(self)

    @property
    def valid(self):
        return self.token is not None

    def refresh(self, _request):
        del _request
        self.refresh_calls += 1
        if self.__class__.refresh_error:
            raise self.__class__.refresh_error
        self.token = self.__class__.issued_tokens.pop(0)


@pytest.fixture(autouse=True)
def gmail_configuration(monkeypatch):
    FakeCredentials.issued_tokens = [
        "fake-access-token",
        "fake-refreshed-access-token",
    ]
    FakeCredentials.instances = []
    FakeCredentials.refresh_error = None
    monkeypatch.setattr(gmail_email_provider, "Credentials", FakeCredentials)
    monkeypatch.setattr(gmail_email_provider, "_credentials", None)
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.EMAIL_PROVIDER",
        "gmail",
    )
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.GMAIL_CLIENT_ID",
        "fake-client-id",
    )
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.GMAIL_CLIENT_SECRET",
        "fake-client-secret",
    )
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.GMAIL_REFRESH_TOKEN",
        "fake-refresh-token",
    )
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.EMAIL_FROM",
        "WePay <wepayfinanceapp@gmail.com>",
    )


def _response(status_code, body=None):
    return httpx.Response(
        status_code,
        json=body or {"id": "fake-message-id"},
        request=httpx.Request("POST", gmail_email_provider._GMAIL_API_URL),
    )


def _api_response(status_code, body=None):
    def fake_post(url, *, headers, json, timeout):
        assert url == gmail_email_provider._GMAIL_API_URL
        assert headers["Authorization"].startswith("Bearer ")
        assert "raw" in json
        assert timeout == 15.0
        return _response(status_code, body)

    return fake_post


def _unexpected_api_request(*args, **kwargs):
    raise AssertionError(
        "Unexpected Gmail API request "
        f"({len(args)} positional and {len(kwargs)} keyword arguments)."
    )


def test_gmail_provider_sends_mime_message_with_oauth_access_token(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return _response(200)

    monkeypatch.setattr(gmail_email_provider.httpx, "post", fake_post)

    assert _enviar_email(
        "recipient@example.com",
        "Assunto",
        "Corpo em texto",
        "<p>Corpo HTML</p>",
        idempotency_key="password-reset-outbox/42",
    )

    url, options = calls[0]
    assert url == gmail_email_provider._GMAIL_API_URL
    assert options["headers"]["Authorization"] == "Bearer fake-access-token"
    assert options["timeout"] == 15.0
    encoded = options["json"]["raw"]
    message = BytesParser(policy=policy.default).parsebytes(
        base64.urlsafe_b64decode(encoded)
    )
    assert message["From"] == "WePay <wepayfinanceapp@gmail.com>"
    assert message["To"] == "recipient@example.com"
    assert message["Subject"] == "Assunto"
    plain_body = message.get_body(preferencelist=("plain",))
    html_body = message.get_body(preferencelist=("html",))
    assert plain_body is not None
    assert html_body is not None
    assert plain_body.get_content() == "Corpo em texto\n"
    assert html_body.get_content() == "<p>Corpo HTML</p>\n"
    assert FakeCredentials.instances[0].kwargs["scopes"] == [
        "https://www.googleapis.com/auth/gmail.send"
    ]
    assert FakeCredentials.instances[0].refresh_calls == 1


def test_gmail_provider_refreshes_expired_access_token_once(monkeypatch):
    responses = [_response(401, {"error": {"message": "expired"}}), _response(200)]
    auth_headers = []

    def fake_post(url, *, headers, json, timeout):
        assert url == gmail_email_provider._GMAIL_API_URL
        assert "raw" in json
        assert timeout == 15.0
        auth_headers.append(headers["Authorization"])
        return responses.pop(0)

    monkeypatch.setattr(gmail_email_provider.httpx, "post", fake_post)

    assert GmailEmailProvider.enviar(
        "recipient@example.com",
        "Assunto",
        "Corpo",
    )

    assert auth_headers == [
        "Bearer fake-access-token",
        "Bearer fake-refreshed-access-token",
    ]
    assert FakeCredentials.instances[0].refresh_calls == 2


def test_google_oauth_refresh_request_uses_email_timeout(monkeypatch):
    calls = []
    monkeypatch.setattr(
        gmail_email_provider,
        "_google_request",
        lambda url, **kwargs: calls.append((url, kwargs)) or object(),
    )

    gmail_email_provider._oauth_request(
        "https://oauth2.googleapis.com/token",
        method="POST",
    )

    assert calls == [
        (
            "https://oauth2.googleapis.com/token",
            {
                "method": "POST",
                "body": None,
                "headers": None,
                "timeout": 15.0,
            },
        )
    ]


def test_gmail_rejected_oauth_refresh_is_permanent_and_redacted(
    monkeypatch, caplog
):
    FakeCredentials.refresh_error = RefreshError(
        "fake-client-secret fake-refresh-token"
    )
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _unexpected_api_request,
    )

    with pytest.raises(PermanentEmailError) as error:
        GmailEmailProvider.enviar("recipient@example.com", "Assunto", "Corpo")

    assert "fake-client-secret" not in str(error.value)
    assert "fake-refresh-token" not in str(error.value)
    assert "fake-client-secret" not in caplog.text
    assert "fake-refresh-token" not in caplog.text


def test_gmail_oauth_transport_failure_is_retryable(monkeypatch, caplog):
    FakeCredentials.refresh_error = TransportError("network unavailable")
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _unexpected_api_request,
    )

    with pytest.raises(RetryableEmailError) as error:
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )
    assert error.value.category == "gmail_oauth_network_error"
    assert "network error" in caplog.text


def test_gmail_temporary_oauth_rejection_is_retryable(monkeypatch, caplog):
    FakeCredentials.refresh_error = RefreshError(
        "temporarily unavailable",
        retryable=True,
    )
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _unexpected_api_request,
    )

    with pytest.raises(RetryableEmailError) as error:
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )

    assert error.value.category == "gmail_oauth_temporary_error"
    assert "temporarily" in caplog.text


@pytest.mark.parametrize(
    ("status_code", "body"),
    [
        (429, {"error": {"message": "limited"}}),
        (503, {"error": {"message": "unavailable"}}),
        (
            403,
            {
                "error": {
                    "errors": [{"reason": "userRateLimitExceeded"}],
                }
            },
        ),
    ],
)
def test_gmail_transient_api_limits_and_server_errors_are_retryable(
    monkeypatch, status_code, body
):
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _api_response(status_code, body),
    )

    with pytest.raises(RetryableEmailError) as error:
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )
    assert error.value.http_status == status_code


@pytest.mark.parametrize(
    ("status_code", "body"),
    [
        (400, {"error": {"message": "invalid message"}}),
        (403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}}),
    ],
)
def test_gmail_permanent_api_errors_are_redacted(
    monkeypatch, caplog, status_code, body
):
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _api_response(status_code, body),
    )

    with pytest.raises(PermanentEmailError):
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )

    assert "fake-client-secret" not in caplog.text
    assert "fake-refresh-token" not in caplog.text


def test_gmail_daily_send_limit_requires_operator_action(monkeypatch):
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _api_response(
            403,
            {
                "error": {
                    "errors": [{"reason": "dailyLimitExceeded"}],
                }
            },
        ),
    )

    with pytest.raises(PermanentEmailError, match="quota"):
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )


def test_gmail_auth_failure_after_refresh_is_permanent(monkeypatch):
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _api_response(
            401,
            {"error": {"message": "unauthorized"}},
        ),
    )

    with pytest.raises(PermanentEmailError):
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )

    assert FakeCredentials.instances[0].refresh_calls == 2


@pytest.mark.parametrize(
    "error",
    [
        httpx.TimeoutException("timeout"),
        httpx.ConnectError(
            "connection failed",
            request=httpx.Request("POST", gmail_email_provider._GMAIL_API_URL),
        ),
    ],
)
def test_gmail_network_failures_are_retryable_and_do_not_log_tokens(
    monkeypatch, caplog, error
):
    def fail_with_network_error(url, *, headers, json, timeout):
        assert url == gmail_email_provider._GMAIL_API_URL
        assert headers["Authorization"].startswith("Bearer ")
        assert "raw" in json
        assert timeout == 15.0
        raise error

    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        fail_with_network_error,
    )

    with pytest.raises(RetryableEmailError) as failure:
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )
    expected = (
        "gmail_http_timeout" if isinstance(error, httpx.TimeoutException)
        else "gmail_http_network_error"
    )
    assert failure.value.category == expected
    assert "fake-access-token" not in caplog.text
    assert "fake-refresh-token" not in caplog.text
    assert "fake-client-secret" not in caplog.text


def test_gmail_requires_the_official_sender_address(monkeypatch):
    monkeypatch.setattr(
        "services.gmail_email_provider.Config.EMAIL_FROM",
        "WePay <other@example.com>",
    )
    monkeypatch.setattr(
        gmail_email_provider.httpx,
        "post",
        _unexpected_api_request,
    )

    with pytest.raises(PermanentEmailError, match="EMAIL_FROM"):
        GmailEmailProvider.enviar(
            "recipient@example.com",
            "Assunto",
            "Corpo",
        )

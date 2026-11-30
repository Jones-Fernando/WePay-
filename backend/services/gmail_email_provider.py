import base64
import logging
import threading
from email.message import EmailMessage
from email.utils import parseaddr

import httpx
from google.auth import exceptions as google_auth_exceptions
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from config import Config


_LOGGER = logging.getLogger(__name__)
_GMAIL_API_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
_GMAIL_SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
_GMAIL_ACCOUNT = "wepayfinanceapp@gmail.com"
_GMAIL_TIMEOUT_SECONDS = 15.0
_TRANSIENT_API_REASONS = {
    "backendError",
    "rateLimitExceeded",
    "userRateLimitExceeded",
}
_google_request = Request()
_credentials: Credentials | None = None
_credentials_lock = threading.Lock()


class PermanentEmailError(RuntimeError):
    """An email failure that should not be retried automatically."""


def _oauth_request(url, method="GET", body=None, headers=None, **kwargs):
    kwargs.setdefault("timeout", _GMAIL_TIMEOUT_SECONDS)
    return _google_request(
        url,
        method=method,
        body=body,
        headers=headers,
        **kwargs,
    )


def _get_access_token(force_refresh=False):
    global _credentials

    client_id = Config.GMAIL_CLIENT_ID
    client_secret = Config.GMAIL_CLIENT_SECRET
    refresh_token = Config.GMAIL_REFRESH_TOKEN
    if not client_id or not client_secret or not refresh_token:
        raise PermanentEmailError("Gmail OAuth credentials are not configured.")

    with _credentials_lock:
        if _credentials is None:
            _credentials = Credentials(
                token=None,
                refresh_token=refresh_token,
                token_uri=_GOOGLE_TOKEN_URI,
                client_id=client_id,
                client_secret=client_secret,
                scopes=[_GMAIL_SEND_SCOPE],
            )

        if force_refresh:
            _credentials.token = None
            _credentials.expiry = None

        if not _credentials.valid:
            try:
                _credentials.refresh(_oauth_request)
            except google_auth_exceptions.TransportError:
                _LOGGER.warning("Gmail OAuth token refresh failed due to a network error.")
                return None
            except google_auth_exceptions.RefreshError:
                _LOGGER.error("Gmail OAuth refresh was rejected; check authorization.")
                raise PermanentEmailError(
                    "Gmail OAuth refresh token was rejected or revoked."
                ) from None
            except google_auth_exceptions.GoogleAuthError:
                _LOGGER.error("Gmail OAuth credentials could not be refreshed.")
                raise PermanentEmailError(
                    "Gmail OAuth configuration is invalid."
                ) from None
            except (TypeError, ValueError):
                _LOGGER.error("Gmail OAuth configuration is invalid.")
                raise PermanentEmailError(
                    "Gmail OAuth configuration is invalid."
                ) from None

        if not _credentials.token:
            _LOGGER.error("Gmail OAuth refresh returned no access token.")
            raise PermanentEmailError(
                "Gmail OAuth refresh returned no access token."
            )
        return _credentials.token


def _gmail_error_reason(response):
    try:
        body = response.json()
    except ValueError:
        return ""

    if not isinstance(body, dict):
        return ""
    error = body.get("error")
    if not isinstance(error, dict):
        return ""
    errors = error.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict) and isinstance(item.get("reason"), str):
                return item["reason"]
    return error.get("status", "") if isinstance(error.get("status"), str) else ""


def _encode_message(
    email_destino: str,
    assunto: str,
    corpo_texto: str,
    corpo_html: str | None,
) -> str:
    sender = parseaddr(Config.EMAIL_FROM)[1]
    if sender.lower() != _GMAIL_ACCOUNT:
        _LOGGER.error("Gmail sender configuration does not match the official account.")
        raise PermanentEmailError(
            "EMAIL_FROM must use the configured Gmail sender account."
        )

    try:
        message = EmailMessage()
        message["From"] = Config.EMAIL_FROM
        message["To"] = email_destino
        message["Subject"] = assunto
        message.set_content(corpo_texto)
        if corpo_html:
            message.add_alternative(corpo_html, subtype="html")
        return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    except (TypeError, ValueError):
        _LOGGER.error("Gmail message composition failed.")
        raise PermanentEmailError("Email headers or content are invalid.") from None


class GmailEmailProvider:
    @staticmethod
    def enviar(
        email_destino: str,
        assunto: str,
        corpo_texto: str,
        corpo_html: str | None = None,
    ) -> bool:
        raw_message = _encode_message(
            email_destino,
            assunto,
            corpo_texto,
            corpo_html,
        )

        for attempt in range(2):
            access_token = _get_access_token(force_refresh=attempt > 0)
            if access_token is None:
                return False

            try:
                response = httpx.post(
                    _GMAIL_API_URL,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json={"raw": raw_message},
                    timeout=_GMAIL_TIMEOUT_SECONDS,
                )
            except httpx.TimeoutException:
                _LOGGER.warning("Gmail API send request timed out.")
                return False
            except httpx.RequestError as error:
                _LOGGER.warning(
                    "Gmail API network failure (%s).",
                    type(error).__name__,
                )
                return False

            if response.status_code == 401 and attempt == 0:
                continue
            if response.status_code == 401:
                _LOGGER.error("Gmail API rejected OAuth credentials (HTTP 401).")
                raise PermanentEmailError(
                    "Gmail API rejected OAuth authorization."
                )

            reason = _gmail_error_reason(response)
            if response.status_code == 429 or response.status_code >= 500:
                _LOGGER.warning(
                    "Gmail API returned a temporary failure (HTTP %s).",
                    response.status_code,
                )
                return False
            if response.status_code == 403 and reason in _TRANSIENT_API_REASONS:
                _LOGGER.warning(
                    "Gmail API rate limit is temporarily exceeded (%s).",
                    reason,
                )
                return False
            if response.status_code == 403 and reason == "dailyLimitExceeded":
                _LOGGER.error("Gmail account daily sending quota is exhausted.")
                raise PermanentEmailError(
                    "Gmail daily sending quota is exhausted."
                )
            if response.status_code == 403:
                _LOGGER.error("Gmail API denied sending (HTTP 403).")
                raise PermanentEmailError(
                    "Gmail API authorization or sending quota was rejected."
                )
            if not response.is_success:
                _LOGGER.error(
                    "Gmail API rejected the message (HTTP %s).",
                    response.status_code,
                )
                raise PermanentEmailError(
                    f"Gmail API rejected the message (HTTP {response.status_code})."
                )
            return True

        return False

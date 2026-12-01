import json
import sys
from types import SimpleNamespace

from contextlib import contextmanager

import pytest

from services import email_outbox_worker
from services.gmail_email_provider import (
    PermanentEmailError,
    RetryableEmailError,
)


@contextmanager
def _token_lock(token):
    yield token


_SNAPSHOT = {
    "pending": 0,
    "processing": 0,
    "failed": 0,
    "sent": 0,
    "cancelled": 0,
    "oldest_pending_age_seconds": 0,
    "stale_processing": 0,
}


def _args(**overrides):
    values = {
        "max_pending_count": 100,
        "max_pending_age_seconds": 300,
        "max_failed_count": 0,
        "heartbeat_max_age_seconds": 15,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_health_check_uses_heartbeat_and_reports_queue_status(
    monkeypatch, tmp_path, capsys
):
    heartbeat = tmp_path / "worker" / "heartbeat"
    monkeypatch.setenv("EMAIL_OUTBOX_HEARTBEAT_FILE", str(heartbeat))
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "health_snapshot",
        staticmethod(lambda _timeout: _SNAPSHOT),
    )
    email_outbox_worker._write_heartbeat()

    assert email_outbox_worker._health_check(_args()) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "ok"
    assert result["checks"]["heartbeat"] is True


def test_health_check_fails_when_heartbeat_is_missing(
    monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv(
        "EMAIL_OUTBOX_HEARTBEAT_FILE",
        str(tmp_path / "missing-heartbeat"),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "health_snapshot",
        staticmethod(lambda _timeout: _SNAPSHOT),
    )

    assert email_outbox_worker._health_check(_args()) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["checks"]["heartbeat"] is False


def test_process_returns_false_when_outbox_is_empty(monkeypatch):
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(lambda *_args: None),
    )

    result = email_outbox_worker.processar_proxima()
    assert not result
    assert result.outcome == "empty"


def test_process_marks_used_token_as_cancelled_without_sending(
    monkeypatch,
):
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(
            lambda *_args: {
                "id": 3,
                "recuperacao_token_id": 8,
                "email_destino": "user@example.com",
                "token_cifrado": "encrypted",
                "tentativas": 1,
            }
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "bloquear_token_para_envio",
        staticmethod(
            lambda _token_id: _token_lock(
                {
                    "usado_em": "2026-01-01 00:00:00",
                    "nao_expirado": 1,
                }
            )
        ),
    )
    cancelled = []
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "marcar_token_indisponivel",
        staticmethod(lambda outbox_id, expired: cancelled.append((outbox_id, expired)) or True),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailService,
        "enviar_recuperacao_senha",
        staticmethod(lambda *_args: pytest.fail("Used token must not be sent.")),
    )

    assert email_outbox_worker.processar_proxima()
    assert cancelled == [(3, False)]


@pytest.mark.parametrize("confirmation_fails_once", [False, True])
def test_worker_sends_once_and_uses_outbox_id_as_resend_key(
    monkeypatch, confirmation_fails_once
):
    sent = []
    confirmations = []

    def confirm(outbox_id):
        confirmations.append(outbox_id)
        if confirmation_fails_once and len(confirmations) == 1:
            raise OSError("database unavailable")
        return True
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(
            lambda *_args: {
                "id": 42,
                "recuperacao_token_id": 8,
                "email_destino": "user@example.com",
                "token_cifrado": "encrypted",
                "tentativas": 1,
            }
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "bloquear_token_para_envio",
        staticmethod(
            lambda _token_id: _token_lock(
                {"usado_em": None, "nao_expirado": 1}
            )
        ),
    )
    monkeypatch.setattr(
        "services.email_outbox_worker.decrypt_recovery_token",
        lambda _ciphertext: "decrypted-token",
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailService,
        "enviar_recuperacao_senha",
        staticmethod(
            lambda email, token, idempotency_key: (
                sent.append((email, token, idempotency_key)) or True
            )
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "marcar_enviado",
        staticmethod(confirm),
    )

    assert email_outbox_worker.processar_proxima()
    assert confirmations == [42] * (2 if confirmation_fails_once else 1)
    assert sent == [
        (
            "user@example.com",
            "decrypted-token",
            "password-reset-outbox/42",
        )
    ]


def test_worker_marks_permanent_gmail_failure_without_retrying(
    monkeypatch, caplog
):
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(
            lambda *_args: {
                "id": 42,
                "recuperacao_token_id": 8,
                "email_destino": "user@example.com",
                "token_cifrado": "encrypted",
                "tentativas": 1,
            }
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "bloquear_token_para_envio",
        staticmethod(
            lambda _token_id: _token_lock(
                {"usado_em": None, "nao_expirado": 1}
            )
        ),
    )
    monkeypatch.setattr(
        "services.email_outbox_worker.decrypt_recovery_token",
        lambda _ciphertext: "decrypted-token",
    )

    def fail_permanently(*_args, **_kwargs):
        raise PermanentEmailError(
            "Gmail OAuth authorization was rejected.",
            category="gmail_oauth_refresh_rejected",
        )

    monkeypatch.setattr(
        email_outbox_worker.EmailService,
        "enviar_recuperacao_senha",
        staticmethod(fail_permanently),
    )
    failures = []
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "registrar_falha",
        staticmethod(lambda *args: failures.append(args) or True),
    )

    assert email_outbox_worker.processar_proxima()
    assert len(failures) == 1
    assert failures[0][0:2] == (42, 1)
    assert failures[0][2] == "gmail_oauth_refresh_rejected"
    assert failures[0][3] == 1
    assert '"category": "gmail_oauth_refresh_rejected"' in caplog.text
    assert '"state": "failed"' in caplog.text


def test_worker_logs_retryable_gmail_failure_and_schedules_backoff(
    monkeypatch, caplog
):
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(
            lambda *_args: {
                "id": 42,
                "recuperacao_token_id": 8,
                "email_destino": "user@example.com",
                "token_cifrado": "encrypted",
                "tentativas": 2,
                "ultimo_erro": None,
            }
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "bloquear_token_para_envio",
        staticmethod(
            lambda _token_id: _token_lock(
                {"usado_em": None, "nao_expirado": 1}
            )
        ),
    )
    monkeypatch.setattr(
        "services.email_outbox_worker.decrypt_recovery_token",
        lambda _ciphertext: "decrypted-token",
    )

    def fail_temporarily(*_args, **_kwargs):
        raise RetryableEmailError(
            "gmail_server_error",
            http_status=503,
        )

    monkeypatch.setattr(
        email_outbox_worker.EmailService,
        "enviar_recuperacao_senha",
        staticmethod(fail_temporarily),
    )
    failures = []
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "registrar_falha",
        staticmethod(lambda *args: failures.append(args) or True),
    )

    result = email_outbox_worker.processar_proxima()

    assert result.outcome == "retry_scheduled"
    assert failures[0][2] == "gmail_server_error"
    assert failures[0][3] == email_outbox_worker._MAX_ATTEMPTS
    assert '"http_status": 503' in caplog.text
    assert '"retry_in_seconds": 60' in caplog.text
    assert "decrypted-token" not in caplog.text


@pytest.mark.parametrize(
    ("token", "max_attempts", "expected_level"),
    [
        (None, 1, "permanent"),
        ({"usado_em": None, "nao_expirado": 1}, 2, "permanent"),
    ],
)
def test_process_records_invalid_outbox_payload(
    monkeypatch, caplog, token, max_attempts, expected_level
):
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reivindicar_proxima",
        staticmethod(
            lambda *_args: {
                "id": 4,
                "recuperacao_token_id": 9,
                "email_destino": "user@example.com",
                "token_cifrado": None if token else "encrypted",
                "tentativas": (
                    max_attempts if expected_level == "permanent" else 1
                ),
            }
        ),
    )
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "bloquear_token_para_envio",
        staticmethod(lambda _token_id: _token_lock(token)),
    )
    failures = []
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "registrar_falha",
        staticmethod(lambda *args: failures.append(args) or True),
    )

    assert email_outbox_worker.processar_proxima(max_attempts)
    assert len(failures) == 1
    if expected_level == "permanent":
        assert '"state": "failed"' in caplog.text


@pytest.mark.parametrize(
    ("arguments", "retry_result", "expected"),
    [
        (["--retry-failed", "42"], 1, 0),
        (["--retry-failed", "42"], 0, 1),
        (["--retry-all-failed"], 3, 0),
    ],
)
def test_cli_reprocessing_commands(monkeypatch, capsys, arguments, retry_result, expected):
    monkeypatch.setattr(sys, "argv", ["email_outbox_worker", *arguments])
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "reprocessar_falhos",
        staticmethod(lambda *_args: retry_result),
    )

    assert email_outbox_worker.main() == expected
    captured = capsys.readouterr()
    assert json.loads(captured.out)["reprocessados"] == retry_result


def test_cli_health_check_and_once_modes(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["email_outbox_worker", "--health-check"])
    monkeypatch.setattr(
        email_outbox_worker,
        "_health_check",
        lambda _args: 7,
    )
    assert email_outbox_worker.main() == 7

    monkeypatch.setattr(sys, "argv", ["email_outbox_worker", "--once"])
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "health_snapshot",
        staticmethod(lambda _timeout: _SNAPSHOT),
    )
    monkeypatch.setattr(
        email_outbox_worker,
        "processar_proxima",
        lambda: email_outbox_worker.ProcessResult(False, "empty"),
    )
    assert email_outbox_worker.main() == 0


def test_cli_once_returns_zero_when_delivery_is_retried(monkeypatch, caplog):
    monkeypatch.setattr(sys, "argv", ["email_outbox_worker", "--once"])

    def snapshot(_timeout):
        return {
            **_SNAPSHOT,
            "session_time_zone": "+00:00",
            "global_time_zone": "+00:00",
            "server_utc_offset_seconds": 0,
        }

    caplog.set_level("INFO", logger="services.email_outbox_worker")
    monkeypatch.setattr(
        email_outbox_worker.EmailOutboxModel,
        "health_snapshot",
        staticmethod(snapshot),
    )
    monkeypatch.setattr(
        email_outbox_worker,
        "processar_proxima",
        lambda: email_outbox_worker.ProcessResult(True, "retry_scheduled"),
    )

    assert email_outbox_worker.main() == 0
    assert '"jobs_claimed": 10' in caplog.text
    assert '"database_session_time_zone": "+00:00"' in caplog.text
    assert '"database_utc_offset_seconds": 0' in caplog.text


def test_confirmation_retries_only_database_update(monkeypatch):
    attempts = iter([OSError(), True])

    def confirm(_outbox_id):
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    model = email_outbox_worker.EmailOutboxModel
    monkeypatch.setattr(model, "marcar_enviado", confirm)
    email_outbox_worker._confirm_send(1)
    assert list(attempts) == []


def test_confirmation_failure_isolates_item(monkeypatch):
    model = email_outbox_worker.EmailOutboxModel
    isolated = []
    monkeypatch.setattr(model, "marcar_enviado", lambda _: False)
    monkeypatch.setattr(model, "isolar_envio_incerto", isolated.append)
    with pytest.raises(email_outbox_worker.SendConfirmationError):
        email_outbox_worker._confirm_send(1)
    assert isolated == [1]


@pytest.mark.parametrize(
    "arguments",
    [
        ["--poll-seconds", "0"],
        ["--max-failed-count", "-1"],
        ["--retry-failed", "0"],
    ],
)
def test_cli_rejects_invalid_values(monkeypatch, arguments):
    monkeypatch.setattr(sys, "argv", ["email_outbox_worker", *arguments])

    with pytest.raises(SystemExit):
        email_outbox_worker.main()

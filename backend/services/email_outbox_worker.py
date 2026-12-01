import argparse
import json
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import InvalidToken

from config import Config
from models.email_outbox_model import EmailOutboxModel
from services.email_service import EmailService
from services.gmail_email_provider import (
    PermanentEmailError,
    RetryableEmailError,
)
from utils.email_token_cipher import decrypt_recovery_token


_LOGGER = logging.getLogger(__name__)
_MAX_ATTEMPTS = 8
_RESERVATION_TIMEOUT_SECONDS = 300
_CRON_MAX_ITEMS = 10
_CRON_BUDGET_SECONDS = 120


class SendConfirmationError(RuntimeError):
    """The provider accepted the message but the database did not confirm it."""


def _confirm_send(outbox_id):
    for _ in range(3):
        try:
            if EmailOutboxModel.marcar_enviado(outbox_id):
                return
        except Exception:
            continue
        break
    try:
        EmailOutboxModel.isolar_envio_incerto(outbox_id)
    finally:
        raise SendConfirmationError("Could not confirm an accepted send.") from None


@dataclass(frozen=True)
class ProcessResult:
    claimed: bool
    outcome: str

    def __bool__(self) -> bool:
        return self.claimed


def _emit_event(level, event, **fields):
    record = {"event": event, **fields}
    _LOGGER.log(
        level,
        json.dumps(record, ensure_ascii=True, sort_keys=True),
    )


def _queue_counts(snapshot):
    return {
        key: int(snapshot[key])
        for key in ("pending", "processing", "failed", "sent", "cancelled")
    }


def _database_clock(snapshot):
    fields = {}
    if "session_time_zone" in snapshot:
        fields["database_session_time_zone"] = str(snapshot["session_time_zone"])
    if "global_time_zone" in snapshot:
        fields["database_global_time_zone"] = str(snapshot["global_time_zone"])
    if "server_utc_offset_seconds" in snapshot:
        fields["database_utc_offset_seconds"] = int(
            snapshot["server_utc_offset_seconds"]
        )
    return fields


def _heartbeat_path():
    value = os.getenv("EMAIL_OUTBOX_HEARTBEAT_FILE", "").strip()
    return Path(value) if value else None


def _write_heartbeat():
    path = _heartbeat_path()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def _health_check(args):
    snapshot = EmailOutboxModel.health_snapshot(
        _RESERVATION_TIMEOUT_SECONDS
    )
    heartbeat = _heartbeat_path()
    heartbeat_age_seconds = None
    heartbeat_ok = True
    if heartbeat is not None:
        try:
            heartbeat_age_seconds = max(
                0, int(time.time() - heartbeat.stat().st_mtime)
            )
        except FileNotFoundError:
            heartbeat_ok = False
        else:
            heartbeat_ok = (
                heartbeat_age_seconds <= args.heartbeat_max_age_seconds
            )

    checks = {
        "heartbeat": heartbeat_ok,
        "pending_count": int(snapshot["pending"]) <= args.max_pending_count,
        "pending_age": (
            int(snapshot["oldest_pending_age_seconds"])
            <= args.max_pending_age_seconds
        ),
        "failed_events": int(snapshot["failed"]) <= args.max_failed_count,
        "stale_processing": int(snapshot["stale_processing"]) == 0,
    }
    resultado = {
        "status": "ok" if all(checks.values()) else "degraded",
        "checks": checks,
        "heartbeat_age_seconds": heartbeat_age_seconds,
        "queue": {
            key: int(snapshot[key])
            for key in (
                "pending",
                "processing",
                "failed",
                "sent",
                "cancelled",
                "oldest_pending_age_seconds",
                "stale_processing",
            )
        },
    }
    print(json.dumps(resultado, ensure_ascii=True, sort_keys=True))
    return 0 if all(checks.values()) else 1


def _registrar_falha(job, error, retryable, max_tentativas):
    attempt = int(job["tentativas"])
    category = getattr(error, "category", None)
    if category is None:
        category = f"worker_exception:{type(error).__name__.lower()}"
    http_status = getattr(error, "http_status", None)
    limite_tentativas = max_tentativas if retryable else attempt
    updated = EmailOutboxModel.registrar_falha(
        job["id"],
        attempt,
        category,
        limite_tentativas,
    )
    if not updated:
        raise RuntimeError("Could not persist outbox failure.")
    retry_scheduled = retryable and attempt < max_tentativas
    fields = {
        "outbox_id": int(job["id"]),
        "attempt": attempt,
        "provider": Config.EMAIL_PROVIDER,
        "category": category,
        "error_type": type(error).__name__,
        "http_status": http_status,
        "state": "pending" if retry_scheduled else "failed",
        "database_updated": updated,
    }
    if retry_scheduled:
        fields["retry_in_seconds"] = (
            EmailOutboxModel.atraso_falha_segundos(attempt)
        )
    _emit_event(
        logging.WARNING if retry_scheduled else logging.ERROR,
        "email_outbox_item_failed",
        **fields,
    )
    return ProcessResult(
        True,
        "retry_scheduled" if retry_scheduled else "failed",
    )


def processar_proxima(max_tentativas=_MAX_ATTEMPTS) -> ProcessResult:
    _write_heartbeat()
    job = EmailOutboxModel.reivindicar_proxima(
        max_tentativas,
        _RESERVATION_TIMEOUT_SECONDS,
    )
    if job is None:
        _emit_event(
            logging.INFO,
            "email_outbox_queue_empty",
            provider=Config.EMAIL_PROVIDER,
        )
        return ProcessResult(False, "empty")

    attempt = int(job["tentativas"])
    prior_failure_recorded = bool(job.get("ultimo_erro"))
    _emit_event(
        logging.INFO,
        "email_outbox_item_claimed",
        outbox_id=int(job["id"]),
        attempt=attempt,
        provider=Config.EMAIL_PROVIDER,
    )

    try:
        with EmailOutboxModel.bloquear_token_para_envio(
            job["recuperacao_token_id"]
        ) as token:
            if token is None:
                raise PermanentEmailError(
                    "Recovery token was not found.",
                    category="recovery_token_not_found",
                )
            if token["usado_em"] is not None or not token["nao_expirado"]:
                expirado = (
                    token["usado_em"] is None and not token["nao_expirado"]
                )
                atualizado = EmailOutboxModel.marcar_token_indisponivel(
                    job["id"], expirado
                )
                if not atualizado:
                    raise RuntimeError("Could not persist unavailable recovery token.")
                _emit_event(
                    logging.ERROR if expirado else logging.INFO,
                    "email_outbox_item_expired" if expirado else "email_outbox_item_cancelled",
                    outbox_id=int(job["id"]),
                    attempt=attempt,
                    provider=Config.EMAIL_PROVIDER,
                    category=(
                        "recovery_token_expired_before_send"
                        if expirado
                        else "recovery_token_used_or_replaced"
                    ),
                    prior_failure_recorded=prior_failure_recorded,
                    database_updated=atualizado,
                )
                return ProcessResult(
                    True,
                    "expired" if expirado else "cancelled",
                )

            if not job["token_cifrado"]:
                raise PermanentEmailError(
                    "Encrypted recovery token is missing.",
                    category="outbox_ciphertext_missing",
                )
            try:
                token_em_claro = decrypt_recovery_token(job["token_cifrado"])
            except (InvalidToken, UnicodeDecodeError):
                raise PermanentEmailError(
                    "Recovery token could not be decrypted.",
                    category="outbox_token_decryption_failed",
                ) from None
            if not EmailService.enviar_recuperacao_senha(
                job["email_destino"],
                token_em_claro,
                idempotency_key=f"password-reset-outbox/{job['id']}",
            ):
                raise RetryableEmailError("email_provider_no_confirmation")

            _confirm_send(job["id"])
        _emit_event(
            logging.INFO,
            "email_outbox_item_sent",
            outbox_id=int(job["id"]),
            attempt=attempt,
            provider=Config.EMAIL_PROVIDER,
            provider_accepted=True,
        )
        return ProcessResult(True, "sent")
    except SendConfirmationError:
        _emit_event(
            logging.ERROR, "email_outbox_confirmation_failed",
            outbox_id=int(job["id"]), provider_accepted=True,
        )
        raise
    except PermanentEmailError as error:
        return _registrar_falha(
            job,
            error,
            retryable=False,
            max_tentativas=max_tentativas,
        )
    except RetryableEmailError as error:
        return _registrar_falha(
            job,
            error,
            retryable=True,
            max_tentativas=max_tentativas,
        )
    except Exception as error:
        return _registrar_falha(
            job,
            error,
            retryable=True,
            max_tentativas=max_tentativas,
        )


def _run_once(max_items=_CRON_MAX_ITEMS, budget_seconds=_CRON_BUDGET_SECONDS):
    started_at = time.monotonic()
    provider = Config.EMAIL_PROVIDER
    _emit_event(logging.INFO, "email_outbox_run_started", provider=provider)
    try:
        before = EmailOutboxModel.health_snapshot(
            _RESERVATION_TIMEOUT_SECONDS
        )
        _emit_event(
            logging.INFO,
            "email_outbox_queue_snapshot",
            phase="before",
            provider=provider,
            **_queue_counts(before),
            **_database_clock(before),
        )
        counts = {}
        claimed = 0
        for index in range(max_items):
            if index and time.monotonic() - started_at >= budget_seconds:
                break
            result = processar_proxima()
            counts[result.outcome] = counts.get(result.outcome, 0) + 1
            if not result.claimed:
                break
            claimed += 1
        after = EmailOutboxModel.health_snapshot(
            _RESERVATION_TIMEOUT_SECONDS
        )
        _emit_event(
            logging.INFO,
            "email_outbox_run_finished",
            provider=provider,
            outcomes=counts,
            jobs_claimed=claimed,
            duration_ms=round((time.monotonic() - started_at) * 1000),
            **_queue_counts(after),
            **_database_clock(after),
        )
    except Exception as error:
        _emit_event(
            logging.ERROR,
            "email_outbox_run_failed",
            provider=provider,
            error_type=type(error).__name__,
            duration_ms=round((time.monotonic() - started_at) * 1000),
        )
        raise

    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Processa a outbox persistente de recuperação por e-mail."
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--health-check",
        action="store_true",
        help="Emite um snapshot JSON e retorna falha quando a fila degrada.",
    )
    actions.add_argument(
        "--retry-failed",
        type=int,
        metavar="OUTBOX_ID",
        help="Reabre um e-mail failed cujo token ainda seja válido.",
    )
    actions.add_argument(
        "--retry-all-failed",
        action="store_true",
        help="Reabre todos os e-mails failed com tokens ainda válidos.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Processa um lote limitado de e-mails e encerra.",
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=2.0,
        help="Intervalo de espera quando a fila estiver vazia (padrão: 2).",
    )
    parser.add_argument("--max-pending-count", type=int, default=100)
    parser.add_argument("--max-pending-age-seconds", type=int, default=300)
    parser.add_argument("--max-failed-count", type=int, default=0)
    parser.add_argument("--heartbeat-max-age-seconds", type=int, default=15)
    args = parser.parse_args()
    if args.poll_seconds <= 0:
        parser.error("--poll-seconds deve ser maior que zero.")
    if min(
        args.max_pending_count,
        args.max_pending_age_seconds,
        args.max_failed_count,
        args.heartbeat_max_age_seconds,
    ) < 0:
        parser.error("Os limites do health check não podem ser negativos.")
    if args.health_check:
        return _health_check(args)
    if args.retry_failed is not None:
        if args.retry_failed <= 0:
            parser.error("OUTBOX_ID deve ser maior que zero.")
        reprocessados = EmailOutboxModel.reprocessar_falhos(args.retry_failed)
        print(json.dumps({"reprocessados": reprocessados}))
        _emit_event(
            logging.INFO,
            "email_outbox_failed_items_reopened",
            provider=Config.EMAIL_PROVIDER,
            reopened_count=reprocessados,
            outbox_id=args.retry_failed,
        )
        if reprocessados == 0:
            print(
                "Nenhum e-mail failed com token válido encontrado para esse ID.",
                file=sys.stderr,
            )
            return 1
        return 0
    if args.retry_all_failed:
        reprocessados = EmailOutboxModel.reprocessar_falhos()
        print(json.dumps({"reprocessados": reprocessados}))
        _emit_event(
            logging.INFO,
            "email_outbox_failed_items_reopened",
            provider=Config.EMAIL_PROVIDER,
            reopened_count=reprocessados,
        )
        return 0
    if args.once:
        return _run_once()

    _emit_event(logging.INFO, "email_outbox_worker_started", provider=Config.EMAIL_PROVIDER)
    while True:
        result = processar_proxima()
        if not result.claimed:
            time.sleep(args.poll_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())

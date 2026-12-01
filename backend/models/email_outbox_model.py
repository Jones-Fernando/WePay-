from contextlib import contextmanager
import re

from database.connection import cursor_for, fetch_one, get_connection_context
from utils.email_token_cipher import encrypt_recovery_token


class EmailOutboxModel:
    @staticmethod
    def enfileirar(
        usuario_id: int,
        recuperacao_token_id: int,
        email_destino: str,
        token: str,
        connection,
    ) -> None:
        token_cifrado = encrypt_recovery_token(token)
        cursor = cursor_for(connection)
        try:
            cursor.execute(
                """
                UPDATE password_reset_email_outbox o
                JOIN recuperacao_tokens r
                  ON r.id = o.recuperacao_token_id
                SET o.status = 'cancelled',
                    o.token_cifrado = NULL,
                    o.reservado_em = NULL,
                    o.falhou_em = NULL,
                    o.ultimo_erro = 'Solicitação substituída por um token mais recente.'
                WHERE r.usuario_id = ?
                  AND r.id <> ?
                  AND o.status IN ('pending', 'processing', 'failed')
                """,
                (usuario_id, recuperacao_token_id),
            )
            cursor.execute(
                """
                INSERT INTO password_reset_email_outbox
                    (
                        recuperacao_token_id,
                        email_destino,
                        token_cifrado,
                        disponivel_em,
                        criado_em
                    )
                VALUES (?, ?, ?, UTC_TIMESTAMP(), UTC_TIMESTAMP())
                """,
                (recuperacao_token_id, email_destino, token_cifrado),
            )
        finally:
            cursor.close()

    @staticmethod
    def health_snapshot(timeout_reserva_segundos=300):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    SELECT
                        @@session.time_zone AS session_time_zone,
                        @@global.time_zone AS global_time_zone,
                        TIME_TO_SEC(
                            TIMEDIFF(CURRENT_TIMESTAMP, UTC_TIMESTAMP())
                        ) AS server_utc_offset_seconds,
                        COALESCE(SUM(status = 'pending'), 0) AS pending,
                        COALESCE(SUM(status = 'processing'), 0) AS processing,
                        COALESCE(SUM(status = 'failed'), 0) AS failed,
                        COALESCE(SUM(status = 'sent'), 0) AS sent,
                        COALESCE(SUM(status = 'cancelled'), 0) AS cancelled,
                        COALESCE(
                            TIMESTAMPDIFF(
                                SECOND,
                                MIN(CASE WHEN status = 'pending' THEN criado_em END),
                                UTC_TIMESTAMP()
                            ),
                            0
                        ) AS oldest_pending_age_seconds,
                        COALESCE(
                            SUM(
                                status = 'processing'
                                AND reservado_em < DATE_SUB(
                                    UTC_TIMESTAMP(), INTERVAL ? SECOND
                                )
                            ),
                            0
                        ) AS stale_processing
                    FROM password_reset_email_outbox
                    """,
                    (timeout_reserva_segundos,),
                )
                return cursor.fetchone()
            finally:
                cursor.close()

    @staticmethod
    def reivindicar_proxima(max_tentativas=8, timeout_reserva_segundos=300):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = CASE
                            WHEN tentativas >= ? THEN 'failed'
                            ELSE 'pending'
                        END,
                        falhou_em = CASE
                            WHEN tentativas >= ? THEN UTC_TIMESTAMP()
                            ELSE NULL
                        END,
                        disponivel_em = UTC_TIMESTAMP(),
                        reservado_em = NULL,
                        ultimo_erro = COALESCE(
                            ultimo_erro,
                            'Worker encerrou antes de confirmar o envio.'
                        )
                    WHERE status = 'processing'
                      AND reservado_em < DATE_SUB(
                          UTC_TIMESTAMP(), INTERVAL ? SECOND
                      )
                    """,
                    (
                        max_tentativas,
                        max_tentativas,
                        timeout_reserva_segundos,
                    ),
                )
                cursor.execute(
                    """
                    SELECT id, recuperacao_token_id, email_destino, token_cifrado,
                           tentativas, ultimo_erro
                    FROM password_reset_email_outbox
                    WHERE status = 'pending'
                      AND tentativas < ?
                      AND disponivel_em <= UTC_TIMESTAMP()
                    ORDER BY id
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                    """,
                    (max_tentativas,),
                )
                job = fetch_one(cursor)
                if job is None:
                    conn.commit()
                    return None

                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = 'processing',
                        tentativas = tentativas + 1,
                        reservado_em = UTC_TIMESTAMP()
                    WHERE id = ? AND status = 'pending'
                    """,
                    (job["id"],),
                )
                job["tentativas"] = int(job["tentativas"]) + 1
                conn.commit()
                return job
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

    @staticmethod
    def token_recuperacao_ativo(recuperacao_token_id):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    SELECT usado_em,
                           expires_at > UTC_TIMESTAMP() AS nao_expirado
                    FROM recuperacao_tokens
                    WHERE id = ?
                    """,
                    (recuperacao_token_id,),
                )
                return fetch_one(cursor)
            finally:
                cursor.close()

    @staticmethod
    @contextmanager
    def bloquear_token_para_envio(recuperacao_token_id):
        """Serializa o envio com novas solicitações de recuperação do usuário."""
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    "SELECT usuario_id FROM recuperacao_tokens WHERE id = ?",
                    (recuperacao_token_id,),
                )
                referencia = fetch_one(cursor)
                token = None
                if referencia:
                    cursor.execute(
                        "SELECT id FROM usuarios WHERE id = ? FOR UPDATE",
                        (referencia["usuario_id"],),
                    )
                    if fetch_one(cursor):
                        cursor.execute(
                            """
                            SELECT usado_em,
                                   expires_at > UTC_TIMESTAMP() AS nao_expirado
                            FROM recuperacao_tokens
                            WHERE id = ? FOR UPDATE
                            """,
                            (recuperacao_token_id,),
                        )
                        token = fetch_one(cursor)
            finally:
                cursor.close()

            try:
                yield token
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    @staticmethod
    def marcar_token_indisponivel(outbox_id, expirado):
        status = "failed" if expirado else "cancelled"
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = ?,
                        falhou_em = IF(? = 'failed', UTC_TIMESTAMP(), NULL),
                        reservado_em = NULL,
                        token_cifrado = NULL,
                        ultimo_erro = CASE
                            WHEN ? = 'failed'
                                THEN COALESCE(ultimo_erro, ?)
                            ELSE ?
                        END
                    WHERE id = ? AND status = 'processing'
                    """,
                    (
                        status,
                        status,
                        status,
                        "recovery_token_expired_before_send",
                        "recovery_token_unavailable",
                        outbox_id,
                    ),
                )
                conn.commit()
                return cursor.rowcount == 1
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

    @staticmethod
    def marcar_enviado(outbox_id):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = 'sent',
                        enviado_em = UTC_TIMESTAMP(),
                        reservado_em = NULL,
                        token_cifrado = NULL,
                        ultimo_erro = NULL
                    WHERE id = ? AND status = 'processing'
                    """,
                    (outbox_id,),
                )
                conn.commit()
                return cursor.rowcount == 1
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

    @staticmethod
    def isolar_envio_incerto(outbox_id):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = 'failed', falhou_em = UTC_TIMESTAMP(),
                        reservado_em = NULL, token_cifrado = NULL,
                        ultimo_erro = 'provider_accepted_confirmation_failed'
                    WHERE id = ? AND status = 'processing'
                    """,
                    (outbox_id,),
                )
                conn.commit()
            finally:
                cursor.close()

    @staticmethod
    def atraso_falha_segundos(tentativas):
        return min(30 * (2 ** max(0, tentativas - 1)), 300)

    @staticmethod
    def registrar_falha(
        outbox_id,
        tentativas,
        codigo_erro,
        max_tentativas=8,
    ):
        if not isinstance(codigo_erro, str) or not re.fullmatch(
            r"[a-z0-9_:-]{1,100}", codigo_erro
        ):
            raise ValueError("Código de falha da outbox inválido.")

        status = "failed" if tentativas >= max_tentativas else "pending"
        delay_segundos = EmailOutboxModel.atraso_falha_segundos(tentativas)
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                cursor.execute(
                    """
                    UPDATE password_reset_email_outbox
                    SET status = ?,
                        disponivel_em = DATE_ADD(
                            UTC_TIMESTAMP(), INTERVAL ? SECOND
                        ),
                        reservado_em = NULL,
                        falhou_em = IF(? = 'failed', UTC_TIMESTAMP(), NULL),
                        ultimo_erro = ?
                    WHERE id = ? AND status = 'processing'
                    """,
                    (
                        status,
                        delay_segundos,
                        status,
                        codigo_erro,
                        outbox_id,
                    ),
                )
                conn.commit()
                return cursor.rowcount == 1
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

    @staticmethod
    def reprocessar_falhos(outbox_id=None):
        with get_connection_context() as conn:
            cursor = cursor_for(conn)
            try:
                query = """
                    UPDATE password_reset_email_outbox o
                    JOIN recuperacao_tokens r
                      ON r.id = o.recuperacao_token_id
                    SET o.status = 'pending',
                        o.tentativas = 0,
                        o.disponivel_em = UTC_TIMESTAMP(),
                        o.reservado_em = NULL,
                        o.falhou_em = NULL
                    WHERE o.status = 'failed'
                      AND o.token_cifrado IS NOT NULL
                      AND r.usado_em IS NULL
                      AND r.expires_at > UTC_TIMESTAMP()
                """
                params = ()
                if outbox_id is not None:
                    query += " AND o.id = ?"
                    params = (outbox_id,)
                cursor.execute(query, params)
                reprocessados = cursor.rowcount
                conn.commit()
                return reprocessados
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()

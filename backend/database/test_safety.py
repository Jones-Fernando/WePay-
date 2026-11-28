"""Safety guards for destructive operations against the isolated test database."""

import re
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from typing import Any

from config import (
    Config,
    TEST_DATABASE_NAME,
    _validate_testing_database_settings,
)

TEST_DATA_TABLES = (
    "gemini_usage_diaria",
    "push_outbox_destinatarios",
    "push_outbox",
    "expo_push_tokens",
    "notificacoes",
    "convites_grupo",
    "password_reset_email_outbox",
    "recuperacao_tokens",
    "revoked_tokens",
    "refresh_tokens",
    "categorias_icones_usuario",
    "despesas_pessoais",
    "despesa_divisoes",
    "despesas",
    "categorias",
    "saldos",
    "pagamentos",
    "participantes",
    "grupos",
    "usuarios",
)
TEST_DATABASE_LOCK_NAME = "wepay:backend-tests:wepay_test"


def validate_test_database_configuration() -> None:
    _validate_testing_database_settings(
        environment=Config.ENVIRONMENT,
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database_name=Config.DB_NAME,
        secret_key=Config.SECRET_KEY,
    )


def _mysql_principal(principal: Any) -> tuple[str, str]:
    if not isinstance(principal, str) or "@" not in principal:
        return "", ""
    username, host = principal.rsplit("@", 1)
    return username.strip(" '`").lower(), host.strip(" '`").lower()


def _validate_test_database_grants(grants: Iterable[Any]) -> None:
    normalized_grants = [
        str(grant[0] if isinstance(grant, (tuple, list)) else grant).strip()
        for grant in grants
    ]
    if not normalized_grants:
        raise RuntimeError("Não foi possível verificar os grants do usuário de testes.")

    for grant in normalized_grants:
        upper_grant = grant.upper()
        if re.match(r"^GRANT\s+USAGE\s+ON\s+\*\.\*\s+TO\s+", upper_grant):
            if "WITH GRANT OPTION" in upper_grant:
                raise RuntimeError(
                    "A conta de testes possui grant option global não permitido."
                )
            continue

        match = re.match(
            r"^GRANT\s+.+?\s+ON\s+(.+?)\s+TO\s+",
            grant,
            flags=re.IGNORECASE,
        )
        if not match:
            raise RuntimeError(
                "A conta de testes possui roles ou grants não permitidos."
            )

        scope = match.group(1).replace("`", "").replace("'", "").upper()
        if scope == "*.*" or not (
            scope == TEST_DATABASE_NAME.upper()
            or scope.startswith(f"{TEST_DATABASE_NAME.upper()}.")
        ):
            raise RuntimeError(
                "A conta de testes possui privilégios fora de wepay_test."
            )
        if "WITH GRANT OPTION" in upper_grant:
            raise RuntimeError(
                "A conta de testes não pode conceder privilégios a outros usuários."
            )


def validate_test_database_connection(connection: Any) -> None:
    validate_test_database_configuration()
    cursor = connection.cursor()
    try:
        cursor.execute(
            "SELECT DATABASE(), CURRENT_USER(), USER(), @@hostname, @@port, "
            "CURRENT_ROLE()"
        )
        identity = cursor.fetchone()
        if not identity or len(identity) != 6:
            raise RuntimeError(
                "Não foi possível validar a identidade da conexão de testes."
            )

        database, current_user, login_user, server_hostname, server_port, role = (
            identity
        )
        current_username, current_host = _mysql_principal(current_user)
        login_username, login_host = _mysql_principal(login_user)
        allowed_account_hosts = {"127.0.0.1", "localhost", "::1"}
        if database != TEST_DATABASE_NAME:
            raise RuntimeError(
                "Conexão de testes rejeitada: o banco selecionado não é wepay_test."
            )
        configured_user = Config.DB_USER.strip().lower()
        if (
            current_username != configured_user
            or login_username != configured_user
            or current_host not in allowed_account_hosts
            or login_host not in allowed_account_hosts
        ):
            raise RuntimeError(
                "Conexão de testes rejeitada: a conta autenticada não corresponde "
                "ao usuário dedicado de loopback."
            )
        if not server_hostname or int(server_port) != Config.DB_PORT:
            raise RuntimeError(
                "Conexão de testes rejeitada: servidor ou porta inesperados."
            )
        if not isinstance(role, str) or role.strip().upper() != "NONE":
            raise RuntimeError(
                "Conexão de testes rejeitada: roles MySQL não são permitidas."
            )

        cursor.execute("SHOW GRANTS FOR CURRENT_USER()")
        _validate_test_database_grants(cursor.fetchall())
    finally:
        cursor.close()


@contextmanager
def locked_test_database(
    connection_factory: Callable[[str], Any],
    initialize_database: Callable[[], None],
) -> Generator[None, None, None]:
    validate_test_database_configuration()
    connection = connection_factory(TEST_DATABASE_NAME)
    cursor = None
    lock_acquired = False
    try:
        validate_test_database_connection(connection)
        cursor = connection.cursor()
        cursor.execute(
            "SELECT GET_LOCK(%s, %s)",
            (TEST_DATABASE_LOCK_NAME, 600),
        )
        lock_result = cursor.fetchone()
        if not lock_result or lock_result[0] != 1:
            raise RuntimeError("Não foi possível adquirir o lock da base de testes.")
        lock_acquired = True
        initialize_database()
        yield
    finally:
        try:
            if lock_acquired and cursor is not None:
                cursor.execute(
                    "SELECT RELEASE_LOCK(%s)",
                    (TEST_DATABASE_LOCK_NAME,),
                )
                cursor.fetchone()
        finally:
            try:
                if cursor is not None:
                    cursor.close()
            finally:
                connection.close()


def reset_test_database(
    connection_context: Callable[[], Any],
    cursor_factory: Callable[[Any], Any],
    tables: Iterable[str] = TEST_DATA_TABLES,
) -> None:
    validate_test_database_configuration()
    table_names = tuple(tables)
    if any(not re.fullmatch(r"[A-Za-z0-9_]+", table) for table in table_names):
        raise RuntimeError("Nome de tabela inválido na limpeza do banco de testes.")
    with connection_context() as connection:
        validate_test_database_connection(connection)
        cursor = cursor_factory(connection)
        try:
            for table in table_names:
                cursor.execute(f"DELETE FROM {table}")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            cursor.close()

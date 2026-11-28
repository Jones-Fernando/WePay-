"""Cria o banco e o usuário locais usados exclusivamente pela suíte pytest."""

import os
import re
import sys
from pathlib import Path
from collections.abc import Mapping
from typing import Any

import mysql.connector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Config
from database.test_safety import _validate_test_database_grants

TEST_DATABASE = "wepay_test"


def _validate_setup_target(
    config: Any,
    process_environment: Mapping[str, str],
) -> tuple[str, int, str, str]:
    if (
        process_environment.get("APP_ENV", "").strip().lower() != "testing"
        or config.ENVIRONMENT != "testing"
    ):
        raise RuntimeError(
            "Provisionamento bloqueado: defina APP_ENV=testing e carregue "
            "a configuração isolada de testes."
        )
    if process_environment.get("TEST_DATABASE_CONFIRMATION") != TEST_DATABASE:
        raise RuntimeError(
            "Provisionamento bloqueado: confirme o alvo definindo "
            "TEST_DATABASE_CONFIRMATION=wepay_test."
        )
    if config.DB_NAME != TEST_DATABASE:
        raise RuntimeError(
            "Provisionamento bloqueado: DB_NAME deve ser wepay_test."
        )

    admin_host = process_environment.get("DB_ADMIN_HOST", "").strip().lower()
    admin_port_value = process_environment.get("DB_ADMIN_PORT", "").strip()
    expected_host = config.DB_HOST.strip().lower().strip("[]")
    if admin_host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(
            "Provisionamento bloqueado: DB_ADMIN_HOST deve apontar para localhost."
        )
    if admin_host.strip("[]") != expected_host:
        raise RuntimeError(
            "DB_ADMIN_HOST deve corresponder ao DB_HOST configurado para testes."
        )
    try:
        admin_port = int(admin_port_value)
    except ValueError as exc:
        raise RuntimeError(
            "DB_ADMIN_PORT deve corresponder à porta configurada para testes."
        ) from exc
    if admin_port != config.DB_PORT:
        raise RuntimeError(
            "DB_ADMIN_PORT deve corresponder à porta configurada para testes."
        )

    admin_user = process_environment.get("DB_ADMIN_USER", "").strip()
    admin_password = process_environment.get("DB_ADMIN_PASSWORD", "")
    if not admin_user or not admin_password.strip():
        raise RuntimeError(
            "Defina DB_ADMIN_USER e DB_ADMIN_PASSWORD no ambiente "
            "somente durante a configuração do banco de testes."
        )
    if admin_user.strip().lower() == config.DB_USER.strip().lower():
        raise RuntimeError(
            "DB_ADMIN_USER deve ser diferente da conta de execução dos testes."
        )
    if not re.fullmatch(r"[A-Za-z0-9_]+", config.DB_USER):
        raise RuntimeError("DB_USER de testes inválido.")
    if not config.DB_PASSWORD.strip():
        raise RuntimeError("DB_PASSWORD de testes é obrigatória.")
    return admin_host, admin_port, admin_user, admin_password


def main() -> None:
    admin_host, admin_port, admin_user, admin_password = _validate_setup_target(
        Config,
        os.environ,
    )

    connection = mysql.connector.connect(
        host=admin_host,
        port=admin_port,
        user=admin_user,
        password=admin_password,
    )
    cursor = connection.cursor()
    try:
        for host in ("localhost", "127.0.0.1", "::1"):
            account = f"'{Config.DB_USER}'@'{host}'"
            cursor.execute(
                f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY %s",
                (Config.DB_PASSWORD,),
            )
            cursor.execute(f"SHOW GRANTS FOR {account}")
            _validate_test_database_grants(cursor.fetchall())

        cursor.execute(
            f"CREATE DATABASE IF NOT EXISTS `{TEST_DATABASE}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        for host in ("localhost", "127.0.0.1", "::1"):
            account = f"'{Config.DB_USER}'@'{host}'"
            cursor.execute(
                f"GRANT ALL PRIVILEGES ON `{TEST_DATABASE}`.* "
                f"TO {account}"
            )
            cursor.execute(f"SHOW GRANTS FOR {account}")
            _validate_test_database_grants(cursor.fetchall())
        connection.commit()
    finally:
        cursor.close()
        connection.close()

    print("Banco e usuário de teste configurados.")


if __name__ == "__main__":
    main()

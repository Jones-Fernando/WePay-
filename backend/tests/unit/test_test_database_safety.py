from contextlib import contextmanager
from types import SimpleNamespace

import pytest

import database.connection as database_connection
import database.test_safety as test_safety
import scripts.setup_test_database as setup_script
from config import (
    Config,
    _load_environment_values,
    _validate_test_rate_limit_storage,
    _validate_testing_database_settings,
)
from scripts.setup_test_database import _validate_setup_target


def _valid_settings(**overrides):
    settings = {
        "environment": "testing",
        "host": "127.0.0.1",
        "port": 3306,
        "user": "wepay_test_runner_local",
        "password": "test-db-password",
        "database_name": "wepay_test",
        "secret_key": "test-only-signing-key",
        "development_values": {
            "DB_USER": "wepay_runtime",
            "DB_PASSWORD": "development-db-password",
            "SECRET_KEY": "development-signing-key",
        },
        "migration_values": {
            "DB_USER": "wepay_migrator_local",
            "DB_PASSWORD": "migration-db-password",
        },
    }
    settings.update(overrides)
    return settings


def _configure_test_database(monkeypatch):
    monkeypatch.setattr(Config, "ENVIRONMENT", "testing")
    monkeypatch.setattr(Config, "DB_HOST", "127.0.0.1")
    monkeypatch.setattr(Config, "DB_PORT", 3306)
    monkeypatch.setattr(Config, "DB_USER", "wepay_test_runner_local")
    monkeypatch.setattr(Config, "DB_PASSWORD", "test-db-password")
    monkeypatch.setattr(Config, "DB_NAME", "wepay_test")
    monkeypatch.setattr(Config, "SECRET_KEY", "test-only-signing-key")


def test_testing_config_does_not_fall_back_to_development_env_file(tmp_path):
    (tmp_path / ".env").write_text(
        "DB_HOST=127.0.0.1\nDB_PORT=3306\nDB_USER=wepay_runtime\n",
        encoding="utf-8",
    )
    process_environment = {"APP_ENV": "testing"}

    with pytest.raises(RuntimeError, match="Configuração de testes incompleta"):
        _load_environment_values("testing", tmp_path, process_environment)

    assert process_environment == {"APP_ENV": "testing"}


def test_process_environment_overrides_test_env_file(tmp_path):
    (tmp_path / ".env.test").write_text(
        "DB_HOST=127.0.0.1\n"
        "DB_PORT=3306\n"
        "DB_USER=wepay_test_runner_local\n"
        "DB_PASSWORD=file-password\n"
        "DB_NAME=wepay_test\n"
        "SECRET_KEY=file-secret\n",
        encoding="utf-8",
    )
    process_environment = {"DB_PASSWORD": "process-password"}

    _load_environment_values("testing", tmp_path, process_environment)

    assert process_environment["DB_PASSWORD"] == "process-password"
    assert process_environment["DB_USER"] == "wepay_test_runner_local"


def test_testing_config_accepts_dedicated_loopback_user():
    _validate_testing_database_settings(**_valid_settings())


def test_testing_config_rejects_shared_rate_limit_storage():
    with pytest.raises(RuntimeError, match="memory://"):
        _validate_test_rate_limit_storage(
            "testing",
            "redis://localhost:6379/0",
        )


def test_testing_config_allows_process_local_rate_limit_storage():
    _validate_test_rate_limit_storage("testing", "memory://")


@pytest.mark.parametrize(
    "overrides",
    [
        {"database_name": "wepay_db"},
        {"database_name": " WEPAY_TEST "},
        {"host": "192.168.0.101"},
        {"port": 0},
        {"port": 65536},
        {"user": "root"},
        {"user": "wepay_runtime"},
        {"user": "wepay_test_admin"},
        {"user": "wepay@test"},
        {"password": ""},
        {"secret_key": ""},
        {"secret_key": "development-only-change-this-secret"},
        {"environment": "development"},
    ],
)
def test_testing_config_rejects_unsafe_database_settings(overrides):
    with pytest.raises(RuntimeError):
        _validate_testing_database_settings(**_valid_settings(**overrides))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("password", "development-db-password"),
        ("secret_key", "development-signing-key"),
    ],
)
def test_testing_config_rejects_reused_development_credentials(field, value):
    with pytest.raises(RuntimeError, match="não pode reutilizar"):
        _validate_testing_database_settings(**_valid_settings(**{field: value}))


def test_testing_connection_checks_identity_role_and_schema_scoped_grants(
    monkeypatch,
):
    _configure_test_database(monkeypatch)

    class Cursor:
        def __init__(self):
            self.closed = False
            self.query = ""
            self.params = None

        def execute(self, query, params=None):
            self.query = query
            self.params = params

        def fetchone(self):
            return (
                "wepay_test",
                "wepay_test_runner_local@127.0.0.1",
                "wepay_test_runner_local@localhost",
                "mysql-local",
                "3306",
                "NONE",
            )

        def fetchall(self):
            return [
                ("GRANT USAGE ON *.* TO 'wepay_test_runner_local'@'127.0.0.1'",),
                (
                    "GRANT ALL PRIVILEGES ON `wepay_test`.* "
                    "TO 'wepay_test_runner_local'@'127.0.0.1'",
                ),
            ]

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()

        def cursor(self):
            return self.cursor_instance

    connection = Connection()

    test_safety.validate_test_database_connection(connection)

    assert connection.cursor_instance.closed


@pytest.mark.parametrize("account_host", ["%", "remote.example"])
def test_testing_connection_rejects_non_loopback_mysql_accounts(
    monkeypatch,
    account_host,
):
    _configure_test_database(monkeypatch)

    class Cursor:
        def __init__(self):
            self.last_query = ""
            self.last_params = None

        def execute(self, query, params=None):
            self.last_query = query
            self.last_params = params

        def fetchone(self):
            return (
                "wepay_test",
                f"wepay_test_runner_local@{account_host}",
                f"wepay_test_runner_local@{account_host}",
                "mysql-local",
                "3306",
                "NONE",
            )

        def fetchall(self):
            return []

        def close(self):
            pass

    class Connection:
        def cursor(self):
            return Cursor()

    with pytest.raises(RuntimeError, match="loopback"):
        test_safety.validate_test_database_connection(Connection())


@pytest.mark.parametrize(
    "grant",
    [
        "GRANT SELECT ON *.* TO 'wepay_test_runner_local'@'localhost'",
        "GRANT SELECT ON `wepay_db`.* TO 'wepay_test_runner_local'@'localhost'",
        "GRANT 'admin_role'@'%' TO 'wepay_test_runner_local'@'localhost'",
    ],
)
def test_testing_connection_rejects_global_other_schema_or_role_grants(grant):
    with pytest.raises(RuntimeError):
        test_safety._validate_test_database_grants([(grant,)])


def test_test_lock_is_released_when_database_initialization_fails(
    monkeypatch,
):
    monkeypatch.setattr(test_safety, "validate_test_database_configuration", lambda: None)
    monkeypatch.setattr(test_safety, "validate_test_database_connection", lambda _: None)

    class Cursor:
        def __init__(self):
            self.queries = []
            self.closed = False
            self.current_query = ""
            self.params = None

        def execute(self, query, params=None):
            self.queries.append(query)
            self.current_query = query
            self.params = params

        def fetchone(self):
            return (1,)

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()
            self.closed = False

        def cursor(self):
            return self.cursor_instance

        def close(self):
            self.closed = True

    connection = Connection()

    def connection_factory(database):
        assert database == test_safety.TEST_DATABASE_NAME
        return connection

    with pytest.raises(ValueError, match="initialization failed"):
        with test_safety.locked_test_database(
            connection_factory,
            lambda: (_ for _ in ()).throw(ValueError("initialization failed")),
        ):
            pytest.fail("The fixture body must not run after initialization fails.")

    assert any("RELEASE_LOCK" in query for query in connection.cursor_instance.queries)
    assert connection.cursor_instance.closed
    assert connection.closed


def test_database_reset_rolls_back_and_closes_cursor_on_failure(monkeypatch):
    monkeypatch.setattr(test_safety, "validate_test_database_configuration", lambda: None)
    monkeypatch.setattr(test_safety, "validate_test_database_connection", lambda _: None)

    class Cursor:
        def __init__(self):
            self.statements = []
            self.closed = False

        def execute(self, statement):
            self.statements.append(statement)
            if statement == "DELETE FROM second":
                raise ValueError("delete failed")

        def close(self):
            self.closed = True

    class Connection:
        def __init__(self):
            self.committed = False
            self.rolled_back = False

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

    connection = Connection()
    cursor = Cursor()

    @contextmanager
    def connection_context():
        yield connection

    with pytest.raises(ValueError, match="delete failed"):
        test_safety.reset_test_database(
            connection_context,
            lambda _: cursor,
            ("first", "second"),
        )

    assert not connection.committed
    assert connection.rolled_back
    assert cursor.closed


def test_database_reset_rejects_invalid_table_names_before_connecting(monkeypatch):
    monkeypatch.setattr(test_safety, "validate_test_database_configuration", lambda: None)
    connections = []

    def connection_context():
        connections.append(True)
        raise AssertionError("Must not connect for an invalid table name.")

    with pytest.raises(RuntimeError, match="Nome de tabela inválido"):
        test_safety.reset_test_database(
            connection_context,
            lambda _: None,
            ("usuarios; DROP DATABASE wepay_db",),
        )

    assert not connections


def test_database_reset_validates_connection_before_creating_cursor(monkeypatch):
    monkeypatch.setattr(test_safety, "validate_test_database_configuration", lambda: None)
    monkeypatch.setattr(
        test_safety,
        "validate_test_database_connection",
        lambda _: (_ for _ in ()).throw(RuntimeError("connection rejected")),
    )
    cursor_created = False

    @contextmanager
    def connection_context():
        yield object()

    def cursor_factory(_):
        nonlocal cursor_created
        cursor_created = True
        raise AssertionError("Must not create a cursor after validation fails.")

    with pytest.raises(RuntimeError, match="connection rejected"):
        test_safety.reset_test_database(
            connection_context,
            cursor_factory,
            ("usuarios",),
        )

    assert not cursor_created


def test_test_connection_rejects_unscoped_connection_before_connecting(
    monkeypatch,
):
    _configure_test_database(monkeypatch)

    def unexpected_connection(*args, **kwargs):
        pytest.fail(
            "Must reject before connecting "
            f"({len(args)} positional and {len(kwargs)} keyword arguments)."
        )

    monkeypatch.setattr(
        database_connection,
        "mysql_connector",
        SimpleNamespace(
            pooling=SimpleNamespace(
                MySQLConnectionPool=unexpected_connection
            ),
            connect=unexpected_connection,
        ),
    )

    with pytest.raises(RuntimeError, match="explicitamente selecionado"):
        database_connection._connect_mysql()


def test_setup_database_requires_explicit_loopback_confirmation():
    config = SimpleNamespace(
        ENVIRONMENT="testing",
        DB_NAME="wepay_test",
        DB_HOST="127.0.0.1",
        DB_PORT=3306,
        DB_USER="wepay_test_runner_local",
        DB_PASSWORD="test-db-password",
    )
    process_environment = {
        "APP_ENV": "testing",
        "TEST_DATABASE_CONFIRMATION": "wepay_test",
        "DB_ADMIN_HOST": "127.0.0.1",
        "DB_ADMIN_PORT": "3306",
        "DB_ADMIN_USER": "local_admin",
        "DB_ADMIN_PASSWORD": "admin-password",
    }

    assert _validate_setup_target(config, process_environment) == (
        "127.0.0.1",
        3306,
        "local_admin",
        "admin-password",
    )


def test_setup_script_never_overwrites_password_and_validates_grants(monkeypatch):
    config = SimpleNamespace(
        ENVIRONMENT="testing",
        DB_NAME="wepay_test",
        DB_HOST="127.0.0.1",
        DB_PORT=3306,
        DB_USER="wepay_test_runner_local",
        DB_PASSWORD="test-db-password",
    )
    monkeypatch.setattr(setup_script, "Config", config)
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("TEST_DATABASE_CONFIRMATION", "wepay_test")
    monkeypatch.setenv("DB_ADMIN_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_ADMIN_PORT", "3306")
    monkeypatch.setenv("DB_ADMIN_USER", "local_admin")
    monkeypatch.setenv("DB_ADMIN_PASSWORD", "admin-password")

    class Cursor:
        def __init__(self):
            self.statements = []
            self.schema_grant_added = False

        def execute(self, query, params=None):
            self.statements.append((query, params))
            if query.startswith("GRANT ALL PRIVILEGES ON `wepay_test`"):
                self.schema_grant_added = True

        def fetchall(self):
            grants = [
                ("GRANT USAGE ON *.* TO 'wepay_test_runner_local'@'localhost'",)
            ]
            if self.schema_grant_added:
                grants.append(
                    (
                        "GRANT ALL PRIVILEGES ON `wepay_test`.* "
                        "TO 'wepay_test_runner_local'@'localhost'",
                    )
                )
            return grants

        def close(self):
            pass

    class Connection:
        def __init__(self):
            self.cursor_instance = Cursor()
            self.committed = False
            self.closed = False

        def cursor(self):
            return self.cursor_instance

        def commit(self):
            self.committed = True

        def close(self):
            self.closed = True

    connection = Connection()

    def fake_admin_connection(**kwargs):
        assert set(kwargs) == {"host", "port", "user", "password"}
        return connection

    monkeypatch.setattr(
        setup_script.mysql.connector,
        "connect",
        fake_admin_connection,
    )

    setup_script.main()

    statements = [statement for statement, _ in connection.cursor_instance.statements]
    assert not any(statement.startswith("ALTER USER") for statement in statements)
    assert sum(statement.startswith("SHOW GRANTS FOR") for statement in statements) == 6
    assert connection.committed
    assert connection.closed


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("APP_ENV", "development"),
        ("TEST_DATABASE_CONFIRMATION", ""),
        ("DB_ADMIN_HOST", "192.168.0.101"),
        ("DB_ADMIN_PORT", "3307"),
        ("DB_ADMIN_USER", ""),
        ("DB_ADMIN_PASSWORD", ""),
    ],
)
def test_setup_database_refuses_unsafe_or_incomplete_target(key, value):
    config = SimpleNamespace(
        ENVIRONMENT="testing",
        DB_NAME="wepay_test",
        DB_HOST="127.0.0.1",
        DB_PORT=3306,
        DB_USER="wepay_test_runner_local",
        DB_PASSWORD="test-db-password",
    )
    process_environment = {
        "APP_ENV": "testing",
        "TEST_DATABASE_CONFIRMATION": "wepay_test",
        "DB_ADMIN_HOST": "127.0.0.1",
        "DB_ADMIN_PORT": "3306",
        "DB_ADMIN_USER": "local_admin",
        "DB_ADMIN_PASSWORD": "admin-password",
    }
    process_environment[key] = value

    with pytest.raises(RuntimeError):
        _validate_setup_target(config, process_environment)

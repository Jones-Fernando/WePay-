import base64
import hashlib
import hmac
import os
import re
from collections.abc import MutableMapping
from email.utils import parseaddr
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent
TEST_DATABASE_NAME = "wepay_test"
TEST_REQUIRED_ENVIRONMENT = (
    "DB_HOST",
    "DB_PORT",
    "DB_USER",
    "DB_PASSWORD",
    "DB_NAME",
    "SECRET_KEY",
)

# A variável do processo sempre tem precedência. Sem ela, o ambiente é lido
# do arquivo apropriado antes que as demais configurações sejam carregadas.
_process_environment = os.getenv("APP_ENV")
_default_values = dotenv_values(BASE_DIR / ".env")
APP_ENV = (
    _process_environment
    or _default_values.get("APP_ENV")
    or "development"
).strip().lower()
if APP_ENV not in {"development", "testing", "production", "migration"}:
    raise RuntimeError(
        "APP_ENV deve ser development, testing, production ou migration."
    )


def _environment_file_for(environment: str, base_dir: Path) -> Path:
    filename = {
        "testing": ".env.test",
        "migration": ".env.migrate",
    }.get(environment, ".env")
    return base_dir / filename


def _load_environment_values(
    environment: str,
    base_dir: Path,
    process_environment: MutableMapping[str, str],
) -> Path:
    env_file = _environment_file_for(environment, base_dir)
    values = dotenv_values(env_file) if env_file.is_file() else {}
    for key, value in values.items():
        if value is not None:
            process_environment.setdefault(key, value)

    if environment == "testing":
        missing = [
            key
            for key in TEST_REQUIRED_ENVIRONMENT
            if not process_environment.get(key, "").strip()
        ]
        if missing:
            missing_variables = ", ".join(sorted(missing))
            raise RuntimeError(
                "Configuração de testes incompleta; defina as variáveis "
                f"obrigatórias no .env.test ou no ambiente do processo: "
                f"{missing_variables}."
            )
    return env_file


ENV_FILE = _load_environment_values(APP_ENV, BASE_DIR, os.environ)


def _validate_production_database_credentials(user: str, password: str) -> None:
    if not user.strip() or user.strip().lower() == "root":
        raise RuntimeError(
            "DB_USER deve ser uma conta dedicada e com privilégios mínimos em produção."
        )
    if not password.strip():
        raise RuntimeError(
            "DB_PASSWORD deve ser configurada para o banco em produção."
        )


def _validate_production_database_tls(ca_path: str) -> str:
    if not ca_path.strip():
        raise RuntimeError(
            "DB_SSL_CA deve apontar para o certificado CA do MySQL em produção."
        )
    if not Path(ca_path).is_file():
        raise RuntimeError(
            "DB_SSL_CA deve apontar para um arquivo CA existente em produção."
        )
    return ca_path


def _validate_database_name_for_environment(
    environment: str,
    database_name: str,
) -> None:
    if environment == "testing" and database_name != TEST_DATABASE_NAME:
        raise RuntimeError(
            f"APP_ENV=testing exige DB_NAME={TEST_DATABASE_NAME}."
        )
    if environment != "testing" and database_name.strip().lower() == TEST_DATABASE_NAME:
        raise RuntimeError(
            "DB_NAME=wepay_test é reservado aos testes do backend."
        )
    if environment == "testing" and database_name != database_name.strip():
        raise RuntimeError("DB_NAME inválido para o ambiente de testes.")


def _validate_testing_database_settings(
    *,
    environment: str,
    host: str,
    port: int,
    user: str,
    password: str,
    database_name: str,
    secret_key: str,
    development_values: dict[str, str | None] | None = None,
    migration_values: dict[str, str | None] | None = None,
) -> None:
    if environment != "testing":
        raise RuntimeError("A configuração de banco de testes exige APP_ENV=testing.")

    _validate_database_name_for_environment(environment, database_name)

    normalized_host = host.strip().lower().strip("[]")
    if normalized_host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError(
            "DB_HOST de testes deve apontar para uma instância local autorizada."
        )
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise RuntimeError("DB_PORT de testes deve estar entre 1 e 65535.")

    normalized_user = user.strip().lower()
    if not re.fullmatch(r"[a-z0-9_]+", normalized_user):
        raise RuntimeError(
            "DB_USER de testes deve conter somente letras, números e underscore."
        )
    if not password.strip():
        raise RuntimeError("DB_PASSWORD de testes é obrigatória.")
    if not secret_key.strip():
        raise RuntimeError("SECRET_KEY de testes é obrigatória.")
    if secret_key.strip() in {
        "development-only-change-this-secret",
        "troque-por-uma-chave-segura-e-unica",
    }:
        raise RuntimeError("SECRET_KEY de testes não pode usar uma chave padrão.")

    reserved_users = {
        "root",
        "admin",
        "administrator",
        "wepay_runtime",
        "wepay_migrator",
        "wepay_migrator_local",
    }
    for values in (development_values or {}, migration_values or {}):
        configured_user = (values.get("DB_USER") or "").strip().lower()
        if configured_user:
            reserved_users.add(configured_user)
        configured_password = values.get("DB_PASSWORD")
        if configured_password and password == configured_password:
            raise RuntimeError(
                "DB_PASSWORD de testes não pode reutilizar credenciais "
                "de desenvolvimento ou migração."
            )
        configured_secret = values.get("SECRET_KEY")
        if configured_secret and secret_key == configured_secret:
            raise RuntimeError(
                "SECRET_KEY de testes não pode reutilizar a chave de "
                "desenvolvimento ou migração."
            )

    user_parts = set(re.split(r"[^a-z0-9]+", normalized_user))
    if (
        normalized_user in reserved_users
        or user_parts.intersection(
            {"root", "admin", "administrator", "runtime", "migrator", "migration"}
        )
    ):
        raise RuntimeError(
            "DB_USER de testes deve ser uma conta dedicada, não administrativa "
            "nem destinada ao runtime ou às migrações."
        )


def _validate_password_reset_url(environment: str, reset_url: str) -> None:
    if not reset_url or environment != "production":
        return

    try:
        parsed_url = urlsplit(reset_url)
        has_no_embedded_credentials = (
            not parsed_url.username and not parsed_url.password
        )
        is_secure_web_url = (
            parsed_url.scheme == "https"
            and bool(parsed_url.hostname)
            and has_no_embedded_credentials
            and not parsed_url.query
            and not parsed_url.fragment
        )
        is_app_deep_link = (
            parsed_url.scheme == "wepay"
            and parsed_url.netloc == "redefinir-senha"
            and not parsed_url.path
            and not parsed_url.query
            and not parsed_url.fragment
        )
    except ValueError:
        is_secure_web_url = False
        is_app_deep_link = False

    if not is_secure_web_url and not is_app_deep_link:
        raise RuntimeError(
            "PASSWORD_RESET_URL em produção deve usar HTTPS ou "
            "wepay://redefinir-senha."
        )


def _parse_cors_origins(value: str | None, environment: str) -> list[str]:
    configured_origins = [
        origin.strip()
        for origin in (value or "").split(",")
        if origin.strip()
    ]
    if environment == "development":
        configured_origins.extend(
            ["http://localhost:8081", "http://127.0.0.1:8081"]
        )
    if not configured_origins:
        configured_origins = [
            "http://localhost:8081",
            "http://127.0.0.1:8081",
        ]
    return list(dict.fromkeys(configured_origins))


def _validate_test_rate_limit_storage(
    environment: str,
    storage_uri: str,
) -> None:
    if environment == "testing" and storage_uri != "memory://":
        raise RuntimeError(
            "RATE_LIMIT_STORAGE_URI em testes deve usar memory:// para "
            "não compartilhar storage externo."
        )


def _validate_email_provider(
    provider: str,
    resend_api_key: str,
    gmail_client_id: str = "",
    gmail_client_secret: str = "",
    gmail_refresh_token: str = "",
    email_from: str = "",
) -> str:
    normalized_provider = provider.strip().lower()
    if normalized_provider not in {"smtp", "resend", "gmail"}:
        raise RuntimeError("EMAIL_PROVIDER deve ser smtp, resend ou gmail.")
    if normalized_provider == "resend" and not resend_api_key.strip():
        raise RuntimeError(
            "RESEND_API_KEY deve ser configurada quando EMAIL_PROVIDER=resend."
        )
    if normalized_provider == "gmail":
        if not all(
            (
                gmail_client_id.strip(),
                gmail_client_secret.strip(),
                gmail_refresh_token.strip(),
            )
        ):
            raise RuntimeError(
                "GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET e GMAIL_REFRESH_TOKEN "
                "devem ser configuradas quando EMAIL_PROVIDER=gmail."
            )
        if parseaddr(email_from)[1].lower() != "wepayfinanceapp@gmail.com":
            raise RuntimeError(
                "EMAIL_FROM deve usar wepayfinanceapp@gmail.com quando "
                "EMAIL_PROVIDER=gmail."
            )
    return normalized_provider


class Config:
    """Configuração única do backend WEPAY."""

    ENVIRONMENT = APP_ENV
    ENV_FILE = ENV_FILE

    DB_HOST = os.getenv("DB_HOST", "localhost")
    try:
        DB_PORT = int(os.getenv("DB_PORT", "3306"))
    except ValueError as exc:
        raise RuntimeError("DB_PORT deve ser um inteiro.") from exc
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "wepay_db")
    _validate_database_name_for_environment(ENVIRONMENT, DB_NAME)
    DB_SSL_CA = os.getenv("DB_SSL_CA", "").strip()
    DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))
    if not 1 <= DB_POOL_SIZE <= 32:
        raise RuntimeError("DB_POOL_SIZE deve estar entre 1 e 32.")

    SECRET_KEY: str = os.getenv("SECRET_KEY", "")
    if ENVIRONMENT == "production" and (
        len(SECRET_KEY) < 32
        or SECRET_KEY in {
            "troque-por-uma-chave-segura-e-unica",
            "development-only-change-this-secret",
        }
    ):
        raise RuntimeError(
            "SECRET_KEY deve ter ao menos 32 caracteres aleatórios em produção."
        )
    if not SECRET_KEY:
        SECRET_KEY = "development-only-change-this-secret"
    if ENVIRONMENT == "testing":
        _migration_env_file = BASE_DIR / ".env.migrate"
        _migration_values = dotenv_values(
            _migration_env_file
            if _migration_env_file.is_file()
            else BASE_DIR / ".env.migrate.example"
        )
        _validate_testing_database_settings(
            environment=ENVIRONMENT,
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database_name=DB_NAME,
            secret_key=SECRET_KEY,
            development_values=_default_values,
            migration_values=_migration_values,
        )
    if ENVIRONMENT in {"production", "migration"}:
        _validate_production_database_credentials(DB_USER, DB_PASSWORD)
        DB_SSL_CA = _validate_production_database_tls(DB_SSL_CA)

    EMAIL_OUTBOX_ENCRYPTION_KEY = os.getenv(
        "EMAIL_OUTBOX_ENCRYPTION_KEY", ""
    ).strip()
    if ENVIRONMENT == "production" and not EMAIL_OUTBOX_ENCRYPTION_KEY:
        raise RuntimeError(
            "EMAIL_OUTBOX_ENCRYPTION_KEY deve ser configurada em produção."
        )
    if not EMAIL_OUTBOX_ENCRYPTION_KEY:
        EMAIL_OUTBOX_ENCRYPTION_KEY = base64.urlsafe_b64encode(
            hmac.new(
                SECRET_KEY.encode("utf-8"),
                b"wepay-password-reset-outbox-v1",
                hashlib.sha256,
            ).digest()
        ).decode("ascii")

    JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_ACCESS_TOKEN_EXPIRES_MINUTES = int(
        os.getenv("JWT_ACCESS_TOKEN_EXPIRES_MINUTES", "60")
    )
    JWT_REFRESH_TOKEN_EXPIRES_DAYS = int(
        os.getenv("JWT_REFRESH_TOKEN_EXPIRES_DAYS", "30")
    )

    _rate_limit_storage_uri = os.getenv("RATE_LIMIT_STORAGE_URI", "").strip()
    if ENVIRONMENT == "production" and not _rate_limit_storage_uri:
        raise RuntimeError(
            "RATE_LIMIT_STORAGE_URI deve ser configurado com storage compartilhado em produção."
        )
    RATE_LIMIT_STORAGE_URI = _rate_limit_storage_uri or "memory://"
    _validate_test_rate_limit_storage(ENVIRONMENT, RATE_LIMIT_STORAGE_URI)
    RATE_LIMIT_LOGIN = os.getenv("RATE_LIMIT_LOGIN", "5 per minute")
    RATE_LIMIT_REGISTER = os.getenv("RATE_LIMIT_REGISTER", "10 per hour")
    RATE_LIMIT_PASSWORD_RESET_REQUEST = os.getenv(
        "RATE_LIMIT_PASSWORD_RESET_REQUEST", "5 per hour"
    )
    RATE_LIMIT_PASSWORD_RESET_CONFIRM = os.getenv(
        "RATE_LIMIT_PASSWORD_RESET_CONFIRM", "10 per hour"
    )
    RATE_LIMIT_REFRESH = os.getenv("RATE_LIMIT_REFRESH", "10 per minute")
    RATE_LIMIT_RECEIPT_HOURLY = os.getenv(
        "RATE_LIMIT_RECEIPT_HOURLY", "5 per hour"
    )
    RATE_LIMIT_RECEIPT_DAILY = os.getenv(
        "RATE_LIMIT_RECEIPT_DAILY", "20 per day"
    )
    try:
        TRUSTED_PROXY_HOPS = int(os.getenv("TRUSTED_PROXY_HOPS", "0"))
    except ValueError as exc:
        raise RuntimeError("TRUSTED_PROXY_HOPS deve ser um inteiro.") from exc
    if not 0 <= TRUSTED_PROXY_HOPS <= 10:
        raise RuntimeError("TRUSTED_PROXY_HOPS deve estar entre 0 e 10.")
    TRUSTED_PROXY_CIDRS = tuple(
        cidr.strip()
        for cidr in os.getenv("TRUSTED_PROXY_CIDRS", "").split(",")
        if cidr.strip()
    )
    if TRUSTED_PROXY_HOPS and not TRUSTED_PROXY_CIDRS:
        raise RuntimeError(
            "TRUSTED_PROXY_CIDRS deve identificar o proxy reverso confiável "
            "quando TRUSTED_PROXY_HOPS for maior que zero."
        )
    GEMINI_DAILY_ALERT_REQUESTS = int(
        os.getenv("GEMINI_DAILY_ALERT_REQUESTS", "500")
    )
    if GEMINI_DAILY_ALERT_REQUESTS < 1:
        raise RuntimeError("GEMINI_DAILY_ALERT_REQUESTS deve ser maior que zero.")
    CORS_ORIGINS = _parse_cors_origins(
        os.getenv("CORS_ORIGINS"),
        ENVIRONMENT,
    )
    AUTH_REFRESH_COOKIE_NAME = os.getenv(
        "AUTH_REFRESH_COOKIE_NAME", "wepay_refresh"
    )
    AUTH_REFRESH_COOKIE_SAMESITE = os.getenv(
        "AUTH_REFRESH_COOKIE_SAMESITE", "Lax"
    ).capitalize()
    if AUTH_REFRESH_COOKIE_SAMESITE not in {"Lax", "Strict", "None"}:
        raise RuntimeError(
            "AUTH_REFRESH_COOKIE_SAMESITE deve ser Lax, Strict ou None."
        )
    AUTH_REFRESH_COOKIE_SECURE = (
        os.getenv("AUTH_REFRESH_COOKIE_SECURE", "").lower() == "true"
        or ENVIRONMENT == "production"
    )
    if AUTH_REFRESH_COOKIE_SAMESITE == "None" and not AUTH_REFRESH_COOKIE_SECURE:
        raise RuntimeError(
            "Cookies SameSite=None exigem AUTH_REFRESH_COOKIE_SECURE=true."
        )
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
    GMAIL_CLIENT_ID = os.getenv("GMAIL_CLIENT_ID", "").strip()
    GMAIL_CLIENT_SECRET = os.getenv("GMAIL_CLIENT_SECRET", "").strip()
    GMAIL_REFRESH_TOKEN = os.getenv("GMAIL_REFRESH_TOKEN", "").strip()
    EMAIL_FROM = os.getenv("EMAIL_FROM", "").strip()
    EMAIL_PROVIDER = _validate_email_provider(
        os.getenv("EMAIL_PROVIDER", "smtp"),
        RESEND_API_KEY,
        GMAIL_CLIENT_ID,
        GMAIL_CLIENT_SECRET,
        GMAIL_REFRESH_TOKEN,
        EMAIL_FROM,
    )
    if EMAIL_PROVIDER == "resend" and not EMAIL_FROM:
        EMAIL_FROM = "onboarding@resend.dev"
    EMAIL_REMETENTE = os.getenv("EMAIL_REMETENTE", "")
    EMAIL_SENHA_APP = os.getenv("EMAIL_SENHA_APP", "")
    EMAIL_SERVER = os.getenv("EMAIL_SERVER", "smtp.gmail.com")
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "465"))
    PASSWORD_RESET_URL = os.getenv("PASSWORD_RESET_URL", "").strip()
    _validate_password_reset_url(ENVIRONMENT, PASSWORD_RESET_URL)
    FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:8081")
    ALLOW_EMAIL_TEST = os.getenv("ALLOW_EMAIL_TEST", "false").lower() == "true"

    if ENVIRONMENT == "production" and (
        not FRONTEND_URL.startswith("https://")
        or not CORS_ORIGINS
        or any(not origin.startswith("https://") for origin in CORS_ORIGINS)
    ):
        raise RuntimeError(
            "FRONTEND_URL e todas as origens CORS devem usar HTTPS em produção."
        )

    if ENVIRONMENT == "production" and RATE_LIMIT_STORAGE_URI.lower().startswith("memory://"):
        raise RuntimeError(
            "RATE_LIMIT_STORAGE_URI deve usar storage compartilhado em produção."
        )

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    GEMINI_FALLBACK_MODEL = os.getenv(
        "GEMINI_FALLBACK_MODEL",
        "gemini-3.6-flash",
    )
    EXPO_ACCESS_TOKEN = os.getenv("EXPO_ACCESS_TOKEN", "")

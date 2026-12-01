import logging
import smtplib
import ssl
from html import escape
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urlencode

import httpx

from config import Config
from services.gmail_email_provider import (
    GmailEmailProvider,
    PermanentEmailError,
    RetryableEmailError,
)
from models.email_outbox_model import EmailOutboxModel

logger = logging.getLogger(__name__)
_RESEND_API_URL = "https://api.resend.com/emails"
_RESEND_TIMEOUT_SECONDS = 15.0


class EmailService:
    @staticmethod
    def agendar_recuperacao_senha(
        usuario_id: int,
        recuperacao_token_id: int,
        email_destino: str,
        token: str,
        connection,
    ) -> bool:
        EmailOutboxModel.enfileirar(
            usuario_id,
            recuperacao_token_id,
            email_destino,
            token,
            connection,
        )
        return True

    @staticmethod
    def _frontend_link(route: str, params: dict[str, str]) -> str:
        base_url = Config.FRONTEND_URL.rstrip("/")
        return f"{base_url}/{route.lstrip('/')}?{urlencode(params)}"

    @staticmethod
    def _enviar_email(
        email_destino: str,
        assunto: str,
        corpo_texto: str,
        corpo_html: str | None = None,
        idempotency_key: str | None = None,
    ) -> bool:
        if Config.EMAIL_PROVIDER == "resend":
            return EmailService._enviar_email_resend(
                email_destino,
                assunto,
                corpo_texto,
                corpo_html,
                idempotency_key,
            )
        if Config.EMAIL_PROVIDER == "gmail":
            # Gmail has no provider idempotency; outbox delivery stays at-least-once.
            try:
                return GmailEmailProvider.enviar(
                    email_destino,
                    assunto,
                    corpo_texto,
                    corpo_html,
                )
            except RetryableEmailError:
                if idempotency_key:
                    raise
                logger.warning("Gmail temporarily rejected an email request.")
                return False

        if not Config.EMAIL_REMETENTE or not Config.EMAIL_SENHA_APP:
            logger.error("SMTP nao configurado; e-mail para %s nao enviado.", email_destino)
            return False

        mensagem = MIMEMultipart("alternative")
        mensagem["Subject"] = assunto
        mensagem["From"] = (
            Config.EMAIL_FROM or f"WePay <{Config.EMAIL_REMETENTE}>"
        )
        mensagem["To"] = email_destino
        mensagem.attach(MIMEText(corpo_texto, "plain", "utf-8"))
        if corpo_html:
            mensagem.attach(MIMEText(corpo_html, "html", "utf-8"))

        try:
            tls_context = ssl.create_default_context()
            if Config.EMAIL_PORT == 465:
                with smtplib.SMTP_SSL(
                    Config.EMAIL_SERVER,
                    Config.EMAIL_PORT,
                    timeout=15,
                    context=tls_context,
                ) as servidor:
                    servidor.login(Config.EMAIL_REMETENTE, Config.EMAIL_SENHA_APP)
                    servidor.sendmail(Config.EMAIL_REMETENTE, email_destino, mensagem.as_string())
            else:
                with smtplib.SMTP(Config.EMAIL_SERVER, Config.EMAIL_PORT, timeout=15) as servidor:
                    servidor.ehlo()
                    servidor.starttls(context=tls_context)
                    servidor.ehlo()
                    servidor.login(Config.EMAIL_REMETENTE, Config.EMAIL_SENHA_APP)
                    servidor.sendmail(Config.EMAIL_REMETENTE, email_destino, mensagem.as_string())
            return True
        except Exception:
            logger.exception("Falha ao enviar e-mail SMTP para %s.", email_destino)
            return False

    @staticmethod
    def _enviar_email_resend(
        email_destino: str,
        assunto: str,
        corpo_texto: str,
        corpo_html: str | None,
        idempotency_key: str | None,
    ) -> bool:
        if not Config.RESEND_API_KEY:
            logger.error("RESEND_API_KEY nao configurada; e-mail nao enviado.")
            return False

        headers = {
            "Authorization": f"Bearer {Config.RESEND_API_KEY}",
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        payload = {
            "from": Config.EMAIL_FROM,
            "to": [email_destino],
            "subject": assunto,
            "text": corpo_texto,
        }
        if corpo_html:
            payload["html"] = corpo_html

        try:
            response = httpx.post(
                _RESEND_API_URL,
                headers=headers,
                json=payload,
                timeout=_RESEND_TIMEOUT_SECONDS,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            logger.error(
                "Resend rejeitou o envio de e-mail (HTTP %s).",
                error.response.status_code,
            )
            return False
        except httpx.TimeoutException:
            logger.warning("Tempo limite excedido ao chamar a API do Resend.")
            return False
        except httpx.RequestError as error:
            logger.warning(
                "Falha de rede ao chamar a API do Resend (%s).",
                type(error).__name__,
            )
            return False

        try:
            response_body = response.json()
        except ValueError:
            logger.error("Resposta do Resend nao contem JSON valido.")
            return False
        if not isinstance(response_body, dict) or not isinstance(
            response_body.get("id"), str
        ):
            logger.error("Resposta do Resend nao confirmou o ID do e-mail.")
            return False
        return True

    @staticmethod
    def enviar_recuperacao_senha(
        email_destino: str,
        token: str,
        idempotency_key: str | None = None,
    ) -> bool:
        if Config.PASSWORD_RESET_URL:
            reset_config = Config.PASSWORD_RESET_URL.rstrip("/")
            from urllib.parse import urlparse

            scheme = urlparse(reset_config).scheme.lower()
            if scheme in {"exp", "wepay"}:
                app_link = f"{reset_config}?{urlencode({'token': token})}"
                web_link = EmailService._frontend_link(
                    "redefinir-senha", {"token": token}
                )
                link = app_link
            else:
                app_link = None
                web_link = f"{reset_config}?{urlencode({'token': token})}"
                link = web_link
        else:
            app_link = None
            web_link = EmailService._frontend_link(
                "redefinir-senha", {"token": token}
            )
            link = web_link

        link_html = escape(link, quote=True)
        web_html = escape(web_link, quote=True)
        if app_link:
            app_html = escape(app_link, quote=True)
            texto = (
                "Olá!\n\n"
                "Recebemos uma solicitação de recuperação da sua conta WePay.\n\n"
                f"Abra no app (Expo Go ou app instalado):\n{app_link}\n\n"
                f"Ou abra a versão web:\n{web_link}\n\n"
                "Os links expiram em 30 minutos e podem ser usados uma única vez.\n"
                "Links personalizados de aplicativo nem sempre são suportados por "
                "todos os aplicativos de e-mail.\n\n"
                "Caso você não tenha solicitado a recuperação, ignore este e-mail.\n\n"
                "Equipe WePay"
            )
            html = f"""
            <html><body style='font-family:Arial,sans-serif;background:#F5FBF7;padding:20px'>
              <div style='max-width:480px;margin:auto;background:#FFFFFF;border-radius:16px;padding:28px'>
                <h2 style='color:#0B3B33'>WePay</h2>
                <p>Recebemos uma solicitação de recuperação de senha.</p>
                <p><strong>Abrir no app:</strong> &nbsp;<a href='{app_html}' style='color:#087A63'>Abrir no Expo Go ou app WePay</a></p>
                <p><strong>Versão web:</strong> &nbsp;<a href='{web_html}' style='display:inline-block;background:#00C896;color:#0B3B33;padding:12px 18px;border-radius:12px;text-decoration:none;font-weight:bold'>Abrir no navegador</a></p>
                <p style='font-size:13px'>Nem todos os aplicativos de e-mail suportam links personalizados de aplicativo. Use a versão web se o link do app não abrir.</p>
                <p style='color:#6B8F86;font-size:13px'>O link expira em 30 minutos e pode ser usado uma única vez.</p>
              </div>
            </body></html>
            """
        else:
            texto = (
                "Olá!\n\n"
                "Recebemos uma solicitação de recuperação da sua conta WePay.\n\n"
                f"Use este link para criar uma nova senha:\n{link}\n\n"
                "O link expira em 30 minutos e pode ser usado uma única vez.\n\n"
                "Caso você não tenha solicitado a recuperação, ignore este e-mail.\n\n"
                "Equipe WePay"
            )
            html = f"""
            <html><body style='font-family:Arial,sans-serif;background:#F5FBF7;padding:20px'>
              <div style='max-width:480px;margin:auto;background:#FFFFFF;border-radius:16px;padding:28px'>
                <h2 style='color:#0B3B33'>WePay</h2>
                <p>Recebemos uma solicitação de recuperação de senha.</p>
                <p><a href='{link_html}' style='display:inline-block;background:#00C896;color:#0B3B33;padding:12px 18px;border-radius:12px;text-decoration:none;font-weight:bold'>Redefinir senha</a></p>
                <p>Se o botão não funcionar, copie e cole este endereço no navegador:</p>
                <p><a href='{link_html}'>{link_html}</a></p>
                <p style='color:#6B8F86;font-size:13px'>O link expira em 30 minutos e pode ser usado uma única vez.</p>
              </div>
            </body></html>
            """
        if idempotency_key:
            return EmailService._enviar_email(
                email_destino,
                "WePay - Recuperação de senha",
                texto,
                html,
                idempotency_key=idempotency_key,
            )
        return EmailService._enviar_email(
            email_destino,
            "WePay - Recuperação de senha",
            texto,
            html,
        )

    @staticmethod
    def enviar_convite(email_destino: str, grupo_nome: str, token: str) -> bool:
        link = EmailService._frontend_link("convite", {"token": token})
        link_html = escape(link, quote=True)
        grupo_html = escape(grupo_nome)
        texto = (
            "Olá!\n\n"
            f"Você recebeu um convite para participar do grupo '{grupo_nome}' no WePay.\n\n"
            f"Aceite o convite aqui:\n{link}\n\n"
            "O convite expira em 7 dias.\n\n"
            "Equipe WePay"
        )
        html = f"""
        <html><body style='font-family:Arial,sans-serif;background:#F5FBF7;padding:20px'>
          <div style='max-width:480px;margin:auto;background:#FFFFFF;border-radius:16px;padding:28px'>
            <h2 style='color:#0B3B33'>Convite WePay</h2>
            <p>Você foi convidado para o grupo <strong>{grupo_html}</strong>.</p>
            <p><a href='{link_html}' style='display:inline-block;background:#00C896;color:#0B3B33;padding:12px 18px;border-radius:12px;text-decoration:none;font-weight:bold'>Aceitar convite</a></p>
            <p>Se o botão não funcionar, copie e cole este endereço no navegador:</p>
            <p><a href='{link_html}'>{link_html}</a></p>
            <p style='color:#6B8F86;font-size:13px'>O convite expira em 7 dias.</p>
          </div>
        </body></html>
        """
        try:
            return EmailService._enviar_email(
                email_destino,
                f"WePay - Convite para {grupo_nome}",
                texto,
                html,
            )
        except PermanentEmailError:
            return False

    @staticmethod
    def enviar_email_teste(email_destino: str) -> bool:
        try:
            return EmailService._enviar_email(
                email_destino,
                "WePay - Teste de Email",
                "Este é um email de teste do WePay.",
            )
        except PermanentEmailError:
            return False

from contextlib import contextmanager

from flask import Flask

from controllers.auth_controller import AuthController


def test_wrong_account_deletion_password_is_a_validation_error(monkeypatch):
    class Cursor:
        def execute(self, *_args, **_kwargs):
            pass

        def close(self):
            pass

    @contextmanager
    def fake_connection():
        yield object()

    monkeypatch.setattr(
        "controllers.auth_controller.get_connection_context",
        fake_connection,
    )
    monkeypatch.setattr(
        "controllers.auth_controller.cursor_for",
        lambda _connection: Cursor(),
    )
    monkeypatch.setattr(
        "controllers.auth_controller.fetch_one",
        lambda _cursor: {"email": "user@example.com", "senha": "password-hash"},
    )
    monkeypatch.setattr(
        "controllers.auth_controller.check_password",
        lambda _password, _password_hash: False,
    )

    app = Flask(__name__)
    with app.test_request_context(
        "/api/auth/delete",
        method="DELETE",
        json={"senha_atual": "senha-incorreta"},
    ):
        response, status = AuthController.deletar(1)

    assert status == 400
    assert response.get_json()["message"] == "Senha incorreta. Tente novamente."

"""Regression coverage for group deletion and participant removal."""

from datetime import date

import pytest

from app import create_app
from database.connection import cursor_for, get_connection_context
from models.grupo_model import GrupoModel


@pytest.fixture()
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


def _create_user(client, index):
    email = f"group-lifecycle-{index}@example.com"
    response = client.post(
        "/api/auth/cadastro",
        json={"nome": f"Lifecycle User {index}", "email": email, "senha": "SenhaSegura123!"},
    )
    assert response.status_code == 201
    login = client.post(
        "/api/auth/login", json={"email": email, "senha": "SenhaSegura123!"}
    ).get_json()["data"]
    return login["user"]["id"], {"Authorization": f"Bearer {login['token']}"}


def _group(client):
    owner_id, owner_headers = _create_user(client, "owner")
    member_id, member_headers = _create_user(client, "member")
    outsider_id, outsider_headers = _create_user(client, "outsider")
    response = client.post(
        "/api/grupos",
        json={"nome": "Grupo de regressao", "participantes": [member_id]},
        headers=owner_headers,
    )
    assert response.status_code == 201
    group_id = response.get_json()["data"]["id"]
    members = client.get(f"/api/participantes/grupo/{group_id}", headers=owner_headers)
    member = next(item for item in members.get_json()["data"] if item["usuario_id"] == member_id)
    return group_id, owner_id, member_id, owner_headers, member_headers, outsider_headers, member


def _expense(client, group_id, owner_id, member_id, headers):
    response = client.post(
        "/api/despesas",
        json={
            "grupo_id": group_id,
            "pagador_id": owner_id,
            "descricao": "Despesa de regressao",
            "valor": 100,
            "data_despesa": date.today().isoformat(),
            "participantes": [owner_id, member_id],
        },
        headers=headers,
    )
    assert response.status_code == 201


def test_group_deletion_handles_empty_group_and_rejects_non_admin(client):
    group_id, *_rest, member_headers, outsider_headers, _member = _group(client)

    assert client.delete(f"/api/grupos/{group_id}", headers=member_headers).status_code == 403
    assert client.delete(f"/api/grupos/{group_id}", headers=outsider_headers).status_code == 403
    # The owner can remove an empty group after the rejected attempts.
    owner_headers = _rest[2]
    assert client.delete(f"/api/grupos/{group_id}", headers=owner_headers).status_code == 200
    assert client.get(f"/api/grupos/{group_id}", headers=owner_headers).status_code == 404


def test_group_deletion_blocks_pending_and_cascades_settled_financial_history(client):
    group_id, owner_id, member_id, owner_headers, member_headers, _outsider, _member = _group(client)
    _expense(client, group_id, owner_id, member_id, owner_headers)

    pending = client.delete(f"/api/grupos/{group_id}", headers=owner_headers)
    assert pending.status_code == 409
    assert "saldos pendentes" in pending.get_json()["mensagem"].lower()
    with get_connection_context() as conn:
        cursor = cursor_for(conn)
        try:
            cursor.execute("SELECT COUNT(*) AS total FROM grupos WHERE id = ?", (group_id,))
            assert cursor.fetchone()["total"] == 1
            cursor.execute("SELECT COUNT(*) AS total FROM despesas WHERE grupo_id = ?", (group_id,))
            assert cursor.fetchone()["total"] == 1
        finally:
            cursor.close()

    settled_id = client.post("/api/grupos", json={"nome": "Grupo quitado", "participantes": [member_id]}, headers=owner_headers).get_json()["data"]["id"]
    _expense(client, settled_id, owner_id, member_id, owner_headers)
    payment = client.post(
        "/api/pagamentos",
        json={"grupo_id": settled_id, "recebedor_id": owner_id, "valor": 50, "data_pagamento": date.today().isoformat()},
        headers=member_headers,
    )
    assert payment.status_code == 201
    assert client.delete(f"/api/grupos/{settled_id}", headers=owner_headers).status_code == 200


def test_participant_removal_preserves_history_and_enforces_permissions_and_balance(client):
    group_id, owner_id, member_id, owner_headers, member_headers, outsider_headers, member = _group(client)
    assert client.delete(f"/api/participantes/{member['id']}", headers=outsider_headers).status_code == 403
    assert client.delete(f"/api/participantes/{member['id']}", headers=owner_headers).status_code == 200
    details = client.get(f"/api/participantes/{member['id']}", headers=owner_headers)
    assert details.get_json()["data"]["ativo"] == 0

    pending_group = client.post("/api/grupos", json={"nome": "Grupo pendente", "participantes": [member_id]}, headers=owner_headers).get_json()["data"]["id"]
    _expense(client, pending_group, owner_id, member_id, owner_headers)
    pending_participant = next(item for item in client.get(f"/api/participantes/grupo/{pending_group}", headers=owner_headers).get_json()["data"] if item["usuario_id"] == member_id)
    response = client.delete(f"/api/participantes/{pending_participant['id']}", headers=owner_headers)
    assert response.status_code == 409
    assert "saldo pendente" in response.get_json()["mensagem"].lower()

    owner_participant = next(
        item for item in client.get(f"/api/participantes/grupo/{pending_group}", headers=owner_headers).get_json()["data"]
        if item["usuario_id"] == owner_id
    )
    assert client.delete(f"/api/participantes/{owner_participant['id']}", headers=owner_headers).status_code == 400


def test_group_deletion_rolls_back_when_delete_fails(client, monkeypatch):
    group_id, _owner_id, _member_id, owner_headers, *_rest = _group(client)

    def fail_delete(_group_id, conn=None):
        assert conn is not None
        raise RuntimeError("simulated delete failure")

    monkeypatch.setattr(GrupoModel, "deletar", staticmethod(fail_delete))
    with pytest.raises(RuntimeError, match="simulated delete failure"):
        client.delete(f"/api/grupos/{group_id}", headers=owner_headers)

    with get_connection_context() as conn:
        cursor = cursor_for(conn)
        try:
            cursor.execute("SELECT COUNT(*) AS total FROM grupos WHERE id = ?", (group_id,))
            assert cursor.fetchone()["total"] == 1
            cursor.execute("SELECT COUNT(*) AS total FROM participantes WHERE grupo_id = ?", (group_id,))
            assert cursor.fetchone()["total"] == 2
        finally:
            cursor.close()

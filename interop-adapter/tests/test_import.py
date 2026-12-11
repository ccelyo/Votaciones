"""Importación completa: Adapter real + registro SOAP simulado real + Identity falso."""

import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from registry_mock.main import app as registry_app


class FakeIdentity:
    def __init__(self):
        self.users = {"admin1": 1}
        self.inactive = set()
        self.roll: dict[str, dict[int, bool]] = {"7": {}}
        self.calls: list[str] = []
        self.next_id = 100

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.method} {request.url.path}")
        if request.headers.get("authorization") != "Bearer admin-token":
            return httpx.Response(403, json={"error": {"code": "forbidden", "message": "no"}})
        path, method = request.url.path, request.method
        if path == "/users" and method == "GET":
            return httpx.Response(200, json=[{"id": i, "username": u} for u, i in self.users.items() if u not in self.inactive])
        if path == "/users" and method == "POST":
            body = json.loads(request.content)
            if body["username"] in self.users:
                return httpx.Response(409, json={"error": {"code": "user_exists", "message": ""}})
            assert body["role"] == "voter" and body["password"] == "inicial123"
            self.next_id += 1
            self.users[body["username"]] = self.next_id
            return httpx.Response(201, json={"id": self.next_id})
        parts = path.strip("/").split("/")
        if parts[0] == "elections" and parts[2] == "voters":
            roll = self.roll.get(parts[1])
            if roll is None:
                return httpx.Response(404, json={"error": {"code": "election_not_found", "message": "x"}})
            if method == "GET":
                return httpx.Response(200, json=[{"user_id": u, "is_eligible": e} for u, e in roll.items()])
            body = json.loads(request.content)
            if method == "POST":
                roll[body["user_id"]] = body["is_eligible"]
                return httpx.Response(201, json={})
            roll[int(parts[3])] = body["is_eligible"]
            return httpx.Response(200, json={})
        return httpx.Response(500)


def client(identity: FakeIdentity, password="inicial123") -> TestClient:
    settings = Settings(
        tls_required=False,
        registry_url="http://registry/soap",
        identity_url="http://identity",
        initial_password=password,
    )
    app = create_app(
        settings,
        registry_transport=httpx.ASGITransport(app=registry_app),
        identity_transport=httpx.MockTransport(identity.handler),
    )
    return TestClient(app)


ADMIN = {"Authorization": "Bearer admin-token"}
BODY = {"codigo_padron": "PADRON-2026-CONSEJO"}


def test_importa_traduce_e_inscribe():
    identity = FakeIdentity()
    with client(identity) as c:
        response = c.post("/elections/7/census-import", json=BODY, headers=ADMIN)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["recibidos"] == 5
    assert report["cuentas_creadas"] == 4
    assert report["inscritos"] == 4
    assert report["no_habilitados"] == 1
    assert report["rechazados"] == [{"documento": "****C-99", "motivo": "documento inválido: se esperan de 6 a 12 dígitos"}]
    assert identity.roll["7"][identity.users["ciudadano-1012345678"]] is True
    assert identity.roll["7"][identity.users["ciudadano-1045678901"]] is False
    # Ningún dato personal del registro aparece en el reporte.
    assert "Rojas" not in response.text and "1012345678" not in response.text


def test_es_idempotente():
    identity = FakeIdentity()
    with client(identity) as c:
        c.post("/elections/7/census-import", json=BODY, headers=ADMIN)
        second = c.post("/elections/7/census-import", json=BODY, headers=ADMIN).json()
    assert second["cuentas_creadas"] == 0 and second["cuentas_existentes"] == 4
    assert second["inscritos"] == 0 and second["ya_inscritos"] == 4
    assert second["elegibilidad_actualizada"] == 0


def test_actualiza_la_elegibilidad_si_el_registro_cambio():
    identity = FakeIdentity()
    with client(identity) as c:
        c.post("/elections/7/census-import", json=BODY, headers=ADMIN)
        user = identity.users["ciudadano-1045678901"]
        identity.roll["7"][user] = True  # en Espivota quedó habilitado; el registro dice que no
        report = c.post("/elections/7/census-import", json=BODY, headers=ADMIN).json()
    assert report["elegibilidad_actualizada"] == 1
    assert identity.roll["7"][user] is False


def test_cuenta_desactivada_se_reporta_y_no_se_inscribe():
    identity = FakeIdentity()
    identity.users["ciudadano-1012345678"] = 50
    identity.inactive.add("ciudadano-1012345678")
    with client(identity) as c:
        report = c.post("/elections/7/census-import", json=BODY, headers=ADMIN).json()
    assert 50 not in identity.roll["7"]
    assert {"documento": "****5678", "motivo": "la cuenta existe en Espivota pero está desactivada"} in report["rechazados"]


def test_eleccion_inexistente_no_crea_cuentas():
    identity = FakeIdentity()
    with client(identity) as c:
        response = c.post("/elections/99/census-import", json=BODY, headers=ADMIN)
    assert response.status_code == 404
    assert not any(call == "POST /users" for call in identity.calls)


def test_padron_desconocido_en_el_registro():
    with client(FakeIdentity()) as c:
        response = c.post("/elections/7/census-import", json={"codigo_padron": "NO-EXISTE"}, headers=ADMIN)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "roll_not_found"


def test_los_permisos_los_decide_identity_con_el_token_del_admin():
    with client(FakeIdentity()) as c:
        assert c.post("/elections/7/census-import", json=BODY).status_code == 401
        forbidden = c.post("/elections/7/census-import", json=BODY, headers={"Authorization": "Bearer voter-token"})
    assert forbidden.status_code == 403


def test_registro_caido_responde_503():
    def down(request):
        raise httpx.ConnectError("down")

    settings = Settings(tls_required=False, registry_url="http://registry/soap", identity_url="http://identity", initial_password="x" * 8)
    app = create_app(settings, registry_transport=httpx.MockTransport(down), identity_transport=httpx.MockTransport(FakeIdentity().handler))
    with TestClient(app) as c:
        response = c.post("/elections/7/census-import", json=BODY, headers=ADMIN)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "registry_unavailable"


def test_cuerpo_invalido():
    with client(FakeIdentity()) as c:
        assert c.post("/elections/7/census-import", json={"codigo_padron": "x; DROP"}, headers=ADMIN).status_code == 422
        assert c.post("/elections/7/census-import", json={**BODY, "extra": 1}, headers=ADMIN).status_code == 422
        assert c.post("/elections/abc/census-import", json=BODY, headers=ADMIN).status_code == 422

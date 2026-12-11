from fastapi.testclient import TestClient

from registry_mock.main import app

c = TestClient(app)


def test_publica_su_wsdl():
    response = c.get("/soap?wsdl")
    assert response.status_code == 200
    assert "ConsultarPadron" in response.text


def test_rechaza_xxe():
    xxe = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
    response = c.post("/soap", content=xxe)
    assert response.status_code == 400
    assert "root:" not in response.text

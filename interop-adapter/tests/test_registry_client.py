import pytest

from app.registry_client import RegistryError, RollNotFound, build_request, parse_response

OK = b"""<?xml version="1.0"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/" xmlns:reg="urn:registro-externo:padron:v1">
<soap:Body><reg:ConsultarPadronResponse><reg:codigoPadron>P-1</reg:codigoPadron><reg:fechaCorte>2026-12-01</reg:fechaCorte>
<reg:ciudadano><reg:documento>1012345678</reg:documento><reg:nombres>Ana</reg:nombres><reg:apellidos>Rojas</reg:apellidos><reg:habilitado>true</reg:habilitado></reg:ciudadano>
</reg:ConsultarPadronResponse></soap:Body></soap:Envelope>"""


def test_interpreta_la_respuesta():
    roll = parse_response(OK)
    assert roll.codigo_padron == "P-1"
    assert roll.ciudadanos[0].documento == "1012345678"
    assert roll.ciudadanos[0].habilitado == "true"


def test_el_codigo_se_escapa_en_el_sobre():
    assert b"&lt;x&gt;" in build_request("<x>")


def test_fault_de_padron_inexistente():
    fault = b"""<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><soap:Fault>
    <faultcode>soap:Client</faultcode><faultstring>Padr\xc3\xb3n no encontrado: X</faultstring></soap:Fault></soap:Body></soap:Envelope>"""
    with pytest.raises(RollNotFound):
        parse_response(fault)


def test_rechaza_xxe_del_sistema_externo():
    xxe = b"""<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>
    <soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>&x;</soap:Body></soap:Envelope>"""
    with pytest.raises(RegistryError):
        parse_response(xxe)


def test_rechaza_respuestas_fuera_de_contrato():
    with pytest.raises(RegistryError):
        parse_response(b"<html>error</html>")

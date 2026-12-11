from export_openapi import CONTRACT, generate


def test_el_contrato_publicado_coincide_con_el_codigo():
    assert CONTRACT.read_text(encoding="utf-8") == generate(), "regenera con: uv run python export_openapi.py"


def test_es_openapi_3_1():
    assert '"openapi": "3.1' in CONTRACT.read_text(encoding="utf-8")

"""Registro externo de ciudadanos (simulado): servicio SOAP 1.1 heredado.

Representa el sistema con el que Espivota debe interoperar y que no controla: habla
SOAP/XML, publica su WSDL en ``GET /soap?wsdl`` y responde ``ConsultarPadron``.
Solo existe para el Prototipo 4 (escenario de interoperabilidad); el Adapter
(``interop-adapter``) es el único que lo llama.
"""

import os
from pathlib import Path
from xml.sax.saxutils import escape

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from fastapi import FastAPI, Request, Response

from registry_mock.data import FECHA_CORTE, PADRONES

SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"
NS = "urn:registro-externo:padron:v1"
WSDL_PATH = Path(os.environ.get("REGISTRY_WSDL_FILE", Path(__file__).parent.parent / "contracts" / "registro-padron.wsdl"))
MAX_BODY = 64 * 1024

app = FastAPI(title="Registro externo de ciudadanos (simulado)", docs_url=None, redoc_url=None, openapi_url=None)


def _xml(body: str, status: int = 200) -> Response:
    return Response(content=body, status_code=status, media_type="text/xml; charset=utf-8")


def _fault(code: str, message: str, status: int) -> Response:
    return _xml(
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<soap:Envelope xmlns:soap="{SOAP_ENV}"><soap:Body><soap:Fault>'
        f"<faultcode>soap:{code}</faultcode><faultstring>{escape(message)}</faultstring>"
        f"</soap:Fault></soap:Body></soap:Envelope>",
        status,
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/soap")
def wsdl(request: Request) -> Response:
    if "wsdl" not in request.query_params:
        return _fault("Client", "Use POST para las operaciones o GET ?wsdl para el contrato", 400)
    return _xml(WSDL_PATH.read_text(encoding="utf-8"))


@app.post("/soap")
async def soap(request: Request) -> Response:
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return _fault("Client", "Mensaje demasiado grande", 413)
    try:
        # defusedxml: sin entidades externas ni expansión de entidades (XXE, billion laughs).
        envelope = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, DefusedXmlException):
        return _fault("Client", "Mensaje SOAP mal formado", 400)

    request_el = envelope.find(f"{{{SOAP_ENV}}}Body/{{{NS}}}ConsultarPadron")
    code_el = request_el.find(f"{{{NS}}}codigoPadron") if request_el is not None else None
    if code_el is None or not (code_el.text or "").strip():
        return _fault("Client", "Operación no soportada o codigoPadron ausente", 400)

    code = code_el.text.strip()
    ciudadanos = PADRONES.get(code)
    if ciudadanos is None:
        # Como muchos servicios SOAP, los fallos se devuelven con HTTP 500 y un Fault.
        return _fault("Client", f"Padrón no encontrado: {code}", 500)

    items = "".join(
        f"<reg:ciudadano><reg:documento>{escape(c.documento)}</reg:documento>"
        f"<reg:nombres>{escape(c.nombres)}</reg:nombres>"
        f"<reg:apellidos>{escape(c.apellidos)}</reg:apellidos>"
        f"<reg:habilitado>{'true' if c.habilitado else 'false'}</reg:habilitado></reg:ciudadano>"
        for c in ciudadanos
    )
    return _xml(
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<soap:Envelope xmlns:soap="{SOAP_ENV}" xmlns:reg="{NS}"><soap:Body>'
        f"<reg:ConsultarPadronResponse><reg:codigoPadron>{escape(code)}</reg:codigoPadron>"
        f"<reg:fechaCorte>{FECHA_CORTE}</reg:fechaCorte>{items}</reg:ConsultarPadronResponse>"
        f"</soap:Body></soap:Envelope>"
    )

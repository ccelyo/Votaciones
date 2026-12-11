"""Cliente SOAP 1.1 del registro externo (lado "ellos" del Adapter).

Construye el sobre de ``ConsultarPadron``, interpreta la respuesta y los SOAP Fault, y
devuelve los ciudadanos tal como los describe el registro (``RegistryCitizen``), sin
interpretarlos: la traducción al modelo de Espivota es trabajo de ``translator``.
"""

from dataclasses import dataclass
from xml.sax.saxutils import escape

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

SOAP_ENV = "http://schemas.xmlsoap.org/soap/envelope/"
NS = "urn:registro-externo:padron:v1"
SOAP_ACTION = f"{NS}#ConsultarPadron"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True)
class RegistryCitizen:
    """Un ciudadano tal como lo envía el registro (todos los campos como texto)."""

    documento: str
    nombres: str
    apellidos: str
    habilitado: str


@dataclass(frozen=True)
class RegistryRoll:
    codigo_padron: str
    fecha_corte: str
    ciudadanos: list[RegistryCitizen]


class RegistryError(Exception):
    """El registro respondió con un error o algo que no cumple su contrato."""


class RollNotFound(RegistryError):
    """El registro no conoce el padrón pedido (SOAP Fault de cliente)."""


class RegistryUnavailable(RegistryError):
    """No se pudo hablar con el registro (red, TLS o timeout)."""


def build_request(codigo_padron: str) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<soap:Envelope xmlns:soap="{SOAP_ENV}" xmlns:reg="{NS}"><soap:Body>'
        f"<reg:ConsultarPadron><reg:codigoPadron>{escape(codigo_padron)}</reg:codigoPadron></reg:ConsultarPadron>"
        "</soap:Body></soap:Envelope>"
    ).encode()


def _text(element, name: str) -> str:
    child = element.find(f"{{{NS}}}{name}")
    return (child.text or "").strip() if child is not None else ""


def parse_response(raw: bytes) -> RegistryRoll:
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RegistryError("respuesta del registro demasiado grande")
    try:
        # defusedxml: el XML viene de un sistema externo; sin DTD/entidades (XXE, billion laughs).
        envelope = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, DefusedXmlException) as error:
        raise RegistryError("respuesta del registro mal formada") from error

    body = envelope.find(f"{{{SOAP_ENV}}}Body")
    if body is None:
        raise RegistryError("respuesta sin soap:Body")
    fault = body.find(f"{{{SOAP_ENV}}}Fault")
    if fault is not None:
        code = (fault.findtext("faultcode") or "").strip()
        message = (fault.findtext("faultstring") or "").strip()
        if code.endswith("Client") and "no encontrado" in message.lower():
            raise RollNotFound(message)
        raise RegistryError(f"SOAP Fault {code}: {message}")

    response = body.find(f"{{{NS}}}ConsultarPadronResponse")
    if response is None:
        raise RegistryError("respuesta sin ConsultarPadronResponse")
    return RegistryRoll(
        codigo_padron=_text(response, "codigoPadron"),
        fecha_corte=_text(response, "fechaCorte"),
        ciudadanos=[
            RegistryCitizen(
                documento=_text(item, "documento"),
                nombres=_text(item, "nombres"),
                apellidos=_text(item, "apellidos"),
                habilitado=_text(item, "habilitado"),
            )
            for item in response.findall(f"{{{NS}}}ciudadano")
        ],
    )


async def fetch_roll(client: httpx.AsyncClient, url: str, codigo_padron: str) -> RegistryRoll:
    try:
        response = await client.post(
            url,
            content=build_request(codigo_padron),
            headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{SOAP_ACTION}"'},
        )
    except httpx.HTTPError as error:
        raise RegistryUnavailable(f"registro no disponible: {type(error).__name__}") from error
    # SOAP 1.1 devuelve los Fault con HTTP 500: se interpreta el cuerpo en ambos casos.
    if response.status_code not in (200, 500):
        raise RegistryError(f"registro respondió HTTP {response.status_code}")
    return parse_response(response.content)

"""Datos del registro externo simulado: padrones con sus ciudadanos.

Incluye a propósito un ciudadano no habilitado y uno con documento mal formado, para
que la demo muestre cómo el Adapter traduce y cómo rechaza lo que no cumple el contrato.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Ciudadano:
    documento: str
    nombres: str
    apellidos: str
    habilitado: bool


FECHA_CORTE = "2026-12-01"

PADRONES: dict[str, list[Ciudadano]] = {
    "PADRON-2026-CONSEJO": [
        Ciudadano("1012345678", "Ana María", "Rojas Pérez", True),
        Ciudadano("1023456789", "Luis Carlos", "Gómez Díaz", True),
        Ciudadano("1034567890", "Sofía", "Martínez Ruiz", True),
        Ciudadano("1045678901", "Jorge Iván", "Castro León", False),
        # Documento inválido: el registro heredado lo acepta, Espivota no.
        Ciudadano("10-ABC-99", "Registro", "Mal Formado", True),
    ],
    "PADRON-VACIO": [],
}

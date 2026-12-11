"""Anti-Corruption Layer: del modelo del registro externo al modelo de Espivota.

El registro identifica a las personas por documento, con nombres y un indicador
``habilitado`` en texto. Espivota solo conoce cuentas (``username``) inscritas en el
padrón de una elección con ``is_eligible``. Este módulo es el único lugar donde se
conocen los dos modelos: nada del vocabulario del registro pasa a Identity.

Minimización de datos: nombres y apellidos se validan, pero NO se envían a Identity
(Espivota no los necesita para votar). En los reportes el documento va enmascarado.
"""

import re
from dataclasses import dataclass

from app.registry_client import RegistryCitizen

DOCUMENTO = re.compile(r"\d{6,12}")
USERNAME_PREFIX = "ciudadano-"
MAX_NAME = 100
TRUE_VALUES = {"true", "1"}
FALSE_VALUES = {"false", "0"}


@dataclass(frozen=True)
class Voter:
    """Votante en términos de Espivota."""

    username: str
    is_eligible: bool
    documento_masked: str


@dataclass(frozen=True)
class Rejection:
    documento_masked: str
    reason: str


def mask(documento: str) -> str:
    """Solo los 4 últimos caracteres: suficiente para que el registro ubique el caso."""
    tail = documento[-4:] if len(documento) > 4 else ""
    return f"****{tail}"


def username_for(documento: str) -> str:
    return f"{USERNAME_PREFIX}{documento}"


def translate(citizens: list[RegistryCitizen]) -> tuple[list[Voter], list[Rejection]]:
    voters: list[Voter] = []
    rejected: list[Rejection] = []
    seen: set[str] = set()
    for citizen in citizens:
        masked = mask(citizen.documento)
        if not DOCUMENTO.fullmatch(citizen.documento):
            rejected.append(Rejection(masked, "documento inválido: se esperan de 6 a 12 dígitos"))
            continue
        if citizen.documento in seen:
            rejected.append(Rejection(masked, "documento duplicado en el padrón del registro"))
            continue
        if not citizen.nombres or not citizen.apellidos:
            rejected.append(Rejection(masked, "nombres o apellidos vacíos"))
            continue
        if len(citizen.nombres) > MAX_NAME or len(citizen.apellidos) > MAX_NAME:
            rejected.append(Rejection(masked, "nombres o apellidos demasiado largos"))
            continue
        flag = citizen.habilitado.lower()
        if flag not in TRUE_VALUES | FALSE_VALUES:
            rejected.append(Rejection(masked, "valor de habilitado no reconocido"))
            continue
        seen.add(citizen.documento)
        voters.append(Voter(username_for(citizen.documento), flag in TRUE_VALUES, masked))
    return voters, rejected

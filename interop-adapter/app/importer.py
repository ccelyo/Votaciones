"""Caso de uso: importar el padrón del registro externo en una elección de Espivota.

Idempotente: repetir la importación no duplica cuentas ni inscripciones; solo
corrige la elegibilidad si el registro la cambió.
"""

from dataclasses import asdict, dataclass, field

from app.identity_client import IdentityClient
from app.registry_client import RegistryRoll
from app.translator import Rejection, translate


@dataclass
class ImportReport:
    codigo_padron: str
    fecha_corte: str
    election_id: str
    recibidos: int = 0
    cuentas_creadas: int = 0
    cuentas_existentes: int = 0
    inscritos: int = 0
    ya_inscritos: int = 0
    elegibilidad_actualizada: int = 0
    no_habilitados: int = 0
    rechazados: list[dict] = field(default_factory=list)

    def reject(self, rejection: Rejection) -> None:
        self.rechazados.append({"documento": rejection.documento_masked, "motivo": rejection.reason})

    def as_json(self) -> dict:
        return asdict(self)


async def import_roll(
    roll: RegistryRoll, election_id: str, identity: IdentityClient, initial_password: str
) -> ImportReport:
    report = ImportReport(roll.codigo_padron, roll.fecha_corte, election_id, recibidos=len(roll.ciudadanos))
    voters, rejected = translate(roll.ciudadanos)
    for rejection in rejected:
        report.reject(rejection)

    # Primero el padrón: si la elección no existe (404) no se crea ninguna cuenta.
    enrolled = await identity.voter_roll(election_id)
    users = await identity.active_users()

    for voter in voters:
        user_id = users.get(voter.username)
        if user_id is None:
            user_id = await identity.create_voter_account(voter.username, initial_password)
            if user_id is None:
                # 409 y no aparece entre los activos: la cuenta existe pero está desactivada.
                report.reject(Rejection(voter.documento_masked, "la cuenta existe en Espivota pero está desactivada"))
                continue
            report.cuentas_creadas += 1
        else:
            report.cuentas_existentes += 1

        if not voter.is_eligible:
            report.no_habilitados += 1
        if user_id not in enrolled:
            await identity.enroll(election_id, user_id, voter.is_eligible)
            report.inscritos += 1
        elif enrolled[user_id] != voter.is_eligible:
            await identity.set_eligibility(election_id, user_id, voter.is_eligible)
            report.ya_inscritos += 1
            report.elegibilidad_actualizada += 1
        else:
            report.ya_inscritos += 1
    return report

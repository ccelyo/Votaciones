"""interop-adapter: Adapter / Anti-Corruption Layer entre el registro externo (SOAP/XML)
y Espivota (REST/JSON). Escenario de interoperabilidad del Prototipo 4.

API publicada (OpenAPI 3.1 en contracts/openapi.json; a través del Gateway):
    POST /elections/{election_id}/census-import   {"codigo_padron": "PADRON-2026-CONSEJO"}
"""

import json
import ssl
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Header, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.config import Settings, get_settings
from app.identity_client import IdentityClient, IdentityError
from app.importer import import_roll
from app.registry_client import RegistryError, RegistryUnavailable, RollNotFound, fetch_roll



def _log(**entry) -> None:
    # Solo conteos y códigos: nunca documentos, nombres ni tokens.
    print(json.dumps(entry, ensure_ascii=False), flush=True)


def client_ssl_context(settings: Settings) -> ssl.SSLContext | bool:
    if not settings.tls_required:
        return True
    context = ssl.create_default_context(cafile=str(settings.tls_ca_file))
    context.load_cert_chain(str(settings.tls_cert_file), str(settings.tls_key_file))
    return context


def create_app(
    settings: Settings | None = None,
    registry_transport: httpx.AsyncBaseTransport | None = None,
    identity_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        verify = client_ssl_context(settings)
        app.state.registry = httpx.AsyncClient(
            verify=verify, timeout=settings.registry_timeout_seconds, transport=registry_transport
        )
        app.state.identity = httpx.AsyncClient(
            verify=verify, timeout=settings.identity_timeout_seconds, transport=identity_transport
        )
        yield
        await app.state.registry.aclose()
        await app.state.identity.aclose()

    app = FastAPI(
        title="Espivota interop-adapter",
        version="1.0.0",
        summary="Importa el padrón del registro externo (SOAP/XML) al padrón de Espivota (REST/JSON).",
        lifespan=lifespan,
    )

    def error(status: int, code: str, message: str) -> JSONResponse:
        # Formato de error acordado con el Gateway: {"error": {"code", "message"}}.
        return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return error(422, "invalid_request", "La solicitud no es válida.")

    class ImportRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")
        codigo_padron: str = Field(pattern=r"^[A-Z0-9-]{3,64}$", examples=["PADRON-2026-CONSEJO"])

    class Rejected(BaseModel):
        documento: str = Field(examples=["****5678"])
        motivo: str

    class ImportReportModel(BaseModel):
        codigo_padron: str
        fecha_corte: str
        election_id: str
        recibidos: int
        cuentas_creadas: int
        cuentas_existentes: int
        inscritos: int
        ya_inscritos: int
        elegibilidad_actualizada: int
        no_habilitados: int
        rechazados: list[Rejected]

    class ErrorBody(BaseModel):
        code: str
        message: str

    class ErrorModel(BaseModel):
        error: ErrorBody

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok"}

    @app.post(
        "/elections/{election_id}/census-import",
        response_model=ImportReportModel,
        summary="Importa un padrón del registro externo en una elección",
        responses={
            401: {"model": ErrorModel, "description": "Sin token de administrador"},
            403: {"model": ErrorModel, "description": "El token no tiene permisos de padrón/usuarios"},
            404: {"model": ErrorModel, "description": "La elección no existe"},
            422: {"model": ErrorModel, "description": "Cuerpo inválido o padrón desconocido en el registro"},
            502: {"model": ErrorModel, "description": "El registro respondió algo fuera de su contrato"},
            503: {"model": ErrorModel, "description": "Registro o Identity no disponibles"},
        },
    )
    async def census_import(
        body: ImportRequest,
        election_id: str = Path(pattern=r"^[0-9]{1,18}$"),
        authorization: str | None = Header(default=None),
    ):
        request_id = str(uuid.uuid4())
        started = time.monotonic()
        if not authorization or not authorization.lower().startswith("bearer "):
            return error(401, "unauthenticated", "Se requiere autenticación.")
        token = authorization.split(" ", 1)[1]
        if not settings.initial_password:
            return error(503, "not_configured", "La importación no está configurada.")

        try:
            roll = await fetch_roll(app.state.registry, settings.registry_url, body.codigo_padron)
            identity = IdentityClient(app.state.identity, settings.identity_url, token)
            report = await import_roll(roll, election_id, identity, settings.initial_password)
        except RollNotFound:
            _log(level="info", requestId=request_id, message="registry roll not found", roll=body.codigo_padron)
            return error(422, "roll_not_found", "El registro externo no tiene ese padrón.")
        except RegistryUnavailable as exc:
            _log(level="warn", requestId=request_id, message=str(exc))
            return error(503, "registry_unavailable", "El registro externo no está disponible.")
        except RegistryError as exc:
            _log(level="warn", requestId=request_id, message="registry contract violation", error=str(exc))
            return error(502, "registry_error", "El registro externo respondió algo inesperado.")
        except IdentityError as exc:
            _log(level="warn", requestId=request_id, message="identity error", status=exc.status, code=exc.code)
            if exc.status in (401, 403, 404):
                return error(exc.status, exc.code, exc.message or "Identity rechazó la operación.")
            return error(503 if exc.status >= 500 else 502, "identity_error", "No se pudo completar la importación.")

        _log(
            level="info",
            requestId=request_id,
            message="census imported",
            election=election_id,
            roll=report.codigo_padron,
            received=report.recibidos,
            created=report.cuentas_creadas,
            enrolled=report.inscritos,
            rejected=len(report.rechazados),
            ms=round((time.monotonic() - started) * 1000),
        )
        return report.as_json()

    return app


app = create_app()

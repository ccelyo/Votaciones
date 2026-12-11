"""Configuración del Adapter (variables INTEROP_*)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INTEROP_")

    # Registro externo (SOAP) e Identity (REST/JSON), ambos con mTLS.
    registry_url: str = "https://soap-registry:8443/soap"
    identity_url: str = "https://identity:8000"
    registry_timeout_seconds: float = 5.0
    identity_timeout_seconds: float = 5.0

    # Certificado propio (servidor hacia el Gateway y cliente hacia registro e Identity).
    tls_required: bool = True
    tls_cert_file: Path | None = None
    tls_key_file: Path | None = None
    tls_ca_file: Path | None = None

    # Contraseña inicial de las cuentas creadas por la importación. SOLO DESARROLLO:
    # en producción la cuenta se crearía sin contraseña y se activaría por un canal aparte.
    initial_password: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()

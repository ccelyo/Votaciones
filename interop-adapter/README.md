# interop-adapter

Adapter / Anti-Corruption Layer del escenario de interoperabilidad (Prototipo 4).
Importa el padrón de un registro externo **SOAP/XML** y lo traduce a las llamadas
**REST/JSON** de Identity. Diseño, escenario y evidencia: [`docs/p4-interoperability`](../docs/p4-interoperability/README.md).

| Carpeta | Qué hay |
|---|---|
| `app/registry_client.py` | Cliente SOAP 1.1 (`ConsultarPadron`), parseo seguro con `defusedxml` y manejo de Faults |
| `app/translator.py` | ACL: ciudadano del registro → votante de Espivota; validación y enmascarado |
| `app/identity_client.py` | Cliente REST de Identity con el token del administrador (token relay) |
| `app/importer.py` | Caso de uso idempotente: crear cuentas, inscribir y corregir la elegibilidad |
| `registry_mock/` | Registro externo **simulado** (SOAP 1.1, WSDL en `GET /soap?wsdl`) |
| `contracts/` | `registro-padron.wsdl` (externo) y `openapi.json` (OpenAPI 3.1, publicado) |

## API

`POST /elections/{election_id}/census-import`, a través del Gateway en
`POST /api/interop/elections/{election_id}/census-import` (solo administradores):

```json
{"codigo_padron": "PADRON-2026-CONSEJO"}
```

Responde con el reporte de la importación (`recibidos`, `cuentas_creadas`, `inscritos`,
`ya_inscritos`, `elegibilidad_actualizada`, `no_habilitados`, `rechazados`).

## Desarrollo

```bash
uv sync
uv run pytest                      # 21 pruebas (incluye el mock SOAP real)
uv run python export_openapi.py    # regenera contracts/openapi.json si cambia la API
```

Variables: `INTEROP_REGISTRY_URL`, `INTEROP_IDENTITY_URL`, `INTEROP_TLS_{CERT,KEY,CA}_FILE`,
`INTEROP_INITIAL_PASSWORD` (solo desarrollo) y `INTEROP_*_TIMEOUT_SECONDS`.
El mock usa `REGISTRY_TLS_{CERT,KEY,CA}_FILE` y arranca con `python run.py registry`.

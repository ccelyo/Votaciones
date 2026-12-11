# Prototipo 4 · Interoperabilidad: importación del padrón desde un registro externo SOAP

Espivota necesita el padrón electoral de un **registro externo de ciudadanos**. Es un
sistema heredado que no controlamos: solo habla **SOAP 1.1 / XML**, publica un **WSDL**
e identifica a las personas por documento. Espivota habla **REST/JSON** y conoce
cuentas (`username`) inscritas en el padrón de una elección. El componente
`interop-adapter` es el puente entre los dos mundos, y ninguno de ellos cambia por el otro.

## Escenario

| Parte | Descripción |
|---|---|
| **Fuente** | Administrador electoral (desde la web o la CLI, a través del WAF y el Gateway) |
| **Estímulo** | Pide importar el padrón `PADRON-2026-CONSEJO` del registro externo en una elección de Espivota |
| **Artefacto** | `interop-adapter` (Adapter / ACL), registro externo `soap-registry` (SOAP/XML) e Identity (REST/JSON) |
| **Entorno** | Operación normal. El registro externo es un sistema de terceros con contrato fijo (WSDL) y datos que no siempre cumplen las reglas de Espivota |
| **Respuesta** | El Adapter consume el servicio SOAP según su WSDL y traduce cada ciudadano al modelo de Espivota: crea la cuenta e inscribe al votante con su elegibilidad. Rechaza con motivo los registros que no cumplen el contrato y devuelve un reporte. Repetir la importación no duplica nada |
| **Medida** | Los 5 ciudadanos del padrón se procesan en **< 2 s** (medido: ~390 ms). El **100 %** de los válidos quedan inscritos con la elegibilidad del registro y el **100 %** de los inválidos se rechazan con motivo. **0 duplicados** al repetir. **0 líneas cambiadas en Identity y en el registro**. El votante importado **vota** de punta a punta |

## Tácticas

| Táctica (Bass et al.) | Cómo se aplica |
|---|---|
| **Localizar: descubrir el servicio** | El registro publica su contrato en `GET /soap?wsdl`, y su dirección está en el `<soap:address>` del WSDL y en `INTEROP_REGISTRY_URL` |
| **Gestionar interfaces: adaptar (*tailor*) la interfaz** | El Adapter expone una interfaz REST/JSON propia de Espivota (`POST /api/interop/elections/{id}/census-import`) y oculta SOAP, XML, namespaces y Faults |
| **Gestionar interfaces: orquestar** | Un solo comando del administrador coordina el registro externo (`ConsultarPadron`) e Identity (`GET /users`, `POST /users`, `GET/POST/PATCH /elections/{id}/voters`) en el orden correcto |
| **Contratos explícitos y versionados** | `contracts/registro-padron.wsdl` (lado externo) y `contracts/openapi.json` (OpenAPI 3.1, lado Espivota). Una prueba falla si el código se aparta del contrato publicado (`tests/test_contract.py`) |
| **Validar y sanear en la frontera** | Documentos de 6 a 12 dígitos, sin duplicados, nombres no vacíos y booleano reconocible. XML parseado con `defusedxml` (sin XXE ni *billion laughs*), con límite de tamaño |
| **Idempotencia** | Antes de crear o inscribir se consulta el estado actual. Repetir solo corrige la elegibilidad si el registro la cambió |

## Patrones

- **Adapter.** `interop-adapter` convierte la interfaz SOAP del registro en la interfaz REST que Espivota necesita, sin tocar ninguno de los dos sistemas.
- **Anti-Corruption Layer** (DDD). El vocabulario del registro (`ciudadano`, `documento`, `habilitado`, `codigoPadron`) solo existe en `app/registry_client.py` y `app/translator.py`; a Identity no llega nada de él. Además minimiza datos: nombres y apellidos se validan, pero **no** se envían a Espivota, y en los reportes el documento va enmascarado (`****5678`).
- **Gateway Routing.** La ruta pública vive en el catálogo del Gateway (`gateway/src/routes.ts`, acceso `admin`), así que el Adapter queda detrás del WAF, del límite de tasa y de la comprobación de sesión.
- **Token relay.** El Adapter **no tiene privilegios propios**: reenvía el token del administrador a Identity, que aplica `users:write` y `census:write`. Un votante que lo intente recibe 403.

## Componentes y conexiones

```
Administrador ──HTTPS──▶ WAF ──mTLS──▶ gateway-N ──mTLS (gw-interop-net)──▶ interop-adapter
                                                                              │
                                   mTLS (registry-net) SOAP/XML ◀─────────────┤
                                   soap-registry (externo, simulado)          │
                                                                              ▼
                                                     mTLS (interop-net) REST/JSON
                                                     identity-N ──▶ Auth DB / Census DB
```

| Red | Subred | Quién llama a quién | ACL de entrada |
|---|---|---|---|
| `gw-interop-net` | 10.89.35.0/24 | gateway-N → interop-adapter | `interop-adapter-fw`: `tcp:8000` solo desde el Gateway |
| `interop-net` | 10.89.78.0/24 | interop-adapter → identity-N | `identity-N-fw`: `+ tcp:8000:10.89.78.0/24` |
| `registry-net` | 10.89.80.0/24 | interop-adapter → soap-registry | `soap-registry-fw`: `tcp:8443` solo desde el Adapter |

El registro externo no comparte red con ningún otro servicio de Espivota. Desde él no
se alcanza ni a Identity ni al Gateway (lo comprueba `verify-segmentation.sh`).

## Contrato del registro externo (resumen del WSDL)

`ConsultarPadron(codigoPadron)` → `ConsultarPadronResponse { codigoPadron, fechaCorte, ciudadano* { documento, nombres, apellidos, habilitado } }`.
Los errores llegan como SOAP Fault con HTTP 500 (`soap:Client` si el padrón no existe).

| Respuesta del registro | Respuesta del Adapter |
|---|---|
| Padrón válido | `200` con el reporte |
| Fault "Padrón no encontrado" | `422 roll_not_found` |
| XML mal formado, Fault de servidor o respuesta fuera de contrato | `502 registry_error` |
| Registro caído o timeout (5 s) | `503 registry_unavailable` |
| Identity responde 401/403/404 | Se propaga (token inválido, sin permiso, elección inexistente) |

## Evidencia

Con el stack levantado:

```bash
VOTACIONES_TLS_CA_FILE=.dev-certs/ca-public/ca.crt python3 docs/p4-interoperability/verify_interop.py https://localhost:8088
bash docs/p3-network-segmentation/verify-segmentation.sh
cd interop-adapter && uv run pytest
```

- [`resultados.txt`](resultados.txt): 17 de 17 comprobaciones. Importación, idempotencia, voto del ciudadano importado, bloqueo del no habilitado, 403 para un votante, 422 de padrón desconocido, WAF ante un código malicioso y 404 de elección inexistente.
- [`segmentacion.txt`](segmentacion.txt): ACL y redes de los componentes nuevos (228 de 228 en total).
- Pruebas unitarias del Adapter: 21. Incluyen XXE, el contrato OpenAPI, idempotencia, cuenta desactivada y registro caído.

## Decisiones y límites

- **Cuenta de los importados.** El `username` es `ciudadano-<documento>`. La contraseña inicial sale de `INTEROP_INITIAL_PASSWORD` (en desarrollo, `prueba123`, como los usuarios de prueba). En producción la cuenta se crearía sin contraseña y se activaría por un canal aparte (correo o SMS).
- **Importación síncrona.** Es suficiente para padrones de demo. Para padrones grandes, la importación pasaría a ser un trabajo asíncrono (`202 Accepted` + estado) con eventos en RabbitMQ.
- **El mock** (`interop-adapter/registry_mock`) comparte imagen con el Adapter solo por comodidad de la demo. En la vista de despliegue es un sistema externo.

# Identity (Python)

Servicio de la **zona de identidad**. Incluye el frente M5: **login, MFA, sesiones,
roles, padrón electoral y confirmación de participación**, además del frente M6:
**urnas, token anónimo (firma ciega)** y **cliente gRPC hacia `ballot`**.

## Qué sabe y qué no sabe identidad

Identidad conoce `usuario → recibió token` y **nada más**. No guarda el mensaje cegado ni la
firma devuelta, así que no puede enlazar al usuario con la papeleta que llegue a `ballot`.

## Esquema de base de datos

La fuente de verdad es **`schema.sql`** (Kevin). Se usa tal cual (`roles`, `users`, `elections`,
`voter_roll`, `issued_tokens`) más **una tabla nueva**, `election_parameters`, 1 a 1 con
`elections`: guarda lo que `ballot` exige y `elections` no tiene (opciones, clave de cifrado,
clave de verificación de tokens y parámetros firmados).

- **`election_id` hacia fuera es el texto de `elections.id`** (`"1"`, `"2"`…). Es lo que recibe
  `ballot`, lo que va dentro del token y lo que usa la URL. Solo `app/elections.py` convierte
  entre ese texto y el entero de PostgreSQL. No hace falta cambiar `elections.id` a texto.
- `starts_at` / `ends_at` son `TIMESTAMP` sin zona: se interpretan siempre como **UTC**.
- `user_id` es el `users.id` entero y nunca sale de identidad.
- `tests/test_schema.py` compara los modelos con `schema.sql` y falla si se desfasan.

## Estructura (Prototipo 2)

| Carpeta | Contenido |
|---|---|
| `app/main.py`, `main.py` | `create_app` (inyección de dependencias) y arranque `uvicorn main:app` |
| `app/api/routes.py` | Endpoints HTTP (REST/JSON) |
| `app/services/` | Lógica de negocio: `tokens` (emisión de credencial), `voter_roll` (padrón sobre Census), `elections` (alta abierta o `draft`, apertura, cierre), `parameters`, `users` (alta y activación por el administrador); y, temporalmente, `login`/`sessions` (Auth: challenge MFA, sesión con hash del `jti`, revocación) |
| `app/db/` | `models.py` (base de Identity/Auth) y `census.py` (base Census) |
| `app/clients/` | `blind_signature.py` (REST a Blind Signature), `ballot_client.py` (gRPC temporal a Ballot) |
| `app/core/` | `config`, `errors`, `encoding`, `keys` (Ed25519 de parámetros y RSA del JWT), `jwt_tokens` (JWT RS256 de acceso y JWKS para el Gateway), `auth`, `security` |
| `app/pb/` | Stubs gRPC generados desde `proto/ballot.proto` |

Servicios hermanos: [`../blind-signature`](../blind-signature) (firma ciega, interno) y
[`../census`](../census) (esquema SQL de la base del padrón).

### Cómo se reparte la responsabilidad
- **Identity**: elegibilidad, una credencial por votante y elección, confirmación de participación.
- **Census** (PostgreSQL propio): `voter_roll` e `issued_credentials`. Solo el *día* de emisión.
- **Blind Signature**: toda la criptografía de firma ciega; recibe solo `election_id` + mensaje cegado.
- **Legado temporal**: login/MFA/sesiones (Auth) y alta de urnas (Election) siguen aquí hasta que Julian y Fabian entreguen sus servicios; el Gateway ya apunta a ellos.

## Endpoints

| Método y ruta | Acceso | Descripción |
|---|---|---|
| `POST /login` | público | Valida usuario/contraseña y crea un challenge MFA |
| `POST /login/mfa` | público | Consume el challenge y entrega el JWT de acceso |
| `GET /auth/me` | sesión | Devuelve `id`, `username` y `role` del usuario autenticado |
| `POST /logout` | sesión | Revoca la sesión del JWT actual (204) |
| `GET /.well-known/jwks.json` | público | Clave pública (JWKS) para validar el JWT en el Gateway |
| `GET /users` | `users:read` | Usuarios activos |
| `POST /users` | `users:write` | Crea un usuario `{username, password, role}` (`role`: `admin` o `voter`) |
| `PATCH /users/{id}` | `users:write` | Activa o desactiva un usuario `{is_active}` |
| `GET /elections/open` | público | Lista elecciones `open` dentro de su ventana UTC |
| `GET /elections` | `elections:read` | Todas las urnas (cualquier estado) |
| `POST /elections` | `elections:manage` | Crea la urna y firma sus parámetros; la registra en `ballot` salvo con `open: false` |
| `POST /elections/{id}/open` | `elections:manage` | Registra en `ballot` una urna `draft` y la deja `open` (idempotente) |
| `POST /elections/{id}/close` | `elections:manage` | Cierra la urna en `ballot` (irreversible, idempotente) y en PostgreSQL |
| `GET /elections/{id}/status` | `elections:read` | Estado en ambos lados y participación (`CountBallots`) |
| `GET /elections/{id}/parameters` | `voting:participate` | Parámetros firmados que descarga el navegador |
| `GET /elections/{id}/eligibility` | `voting:participate` | Elegibilidad, participación y credencial emitida del propio usuario |
| `POST /elections/{id}/voters` | `census:write` | Inscribe un usuario en el padrón electoral |
| `GET /elections/{id}/voters` | `census:read` | Consulta el padrón de una elección |
| `PATCH /elections/{id}/voters/{user_id}` | `census:write` | Actualiza la elegibilidad de un votante |
| `POST /tokens/blind` | `voting:participate` | Firma ciega del token. Body: `{"election_id", "blinded_token"}` (base64url) |
| `POST /vote-confirmation` | `voting:participate` | Marca `has_voted=true` para el usuario autenticado |
| `GET /keys` | público | Claves públicas de identidad (token y firma de parámetros) |
| `GET /`, `GET /health` | público | Liveness |

`POST /vote-confirmation` recibe únicamente `election_id`. El `user_id` se obtiene de la
sesión autenticada y no se envían a identidad el recibo, el `ballot_hash`, el token anónimo
ni datos de la papeleta.

`POST /elections` recibe `{name, options[], encryption_public_key (base64url), opens_at, closes_at}`
(epoch en segundos UTC) y opcionalmente `open` (por defecto `true`); responde `{election_id, status}`.
La fila se crea como `draft` y pasa a `open` solo cuando `ballot` confirma el registro; si `ballot`
falla se revierte todo. Con `open: false` queda en `draft` (sin llegar a `ballot`, sin emitir tokens)
hasta `POST /elections/{id}/open`; si ese registro falla sigue en `draft` y se puede reintentar.
Una urna `closed` no se reabre (`409 election_closed`); cerrar una `draft` no toca `ballot`.

`POST /login` recibe `{username, password}` y responde `{mfa_required, challenge_id}`.
`POST /login/mfa` recibe `{challenge_id, code}` y devuelve `{access_token, token_type, expires_in}`.
Las rutas de sesión requieren `Authorization: Bearer <access_token>`, donde `access_token` es el
JWT descrito en la sección siguiente.
`GET /elections/open` no requiere sesión y solo devuelve elecciones cuyo estado es `open` y cuya
hora UTC actual cae en `[starts_at, ends_at)`. Cada elemento contiene `id`, `name`,
`starts_at`, `ends_at` y `created_at`.

Errores: `{"error": {"code": "...", "message": "..."}}`. Códigos principales:
`401 unauthenticated`, `403 forbidden | not_in_voter_roll`, `404 election_not_found`,
`409 election_not_open | election_closed | token_already_issued | user_already_exists`,
`404 user_not_found`, `400 invalid_request`, `502 ballot_unavailable`.

## Control de acceso por roles (RBAC)

Escenario 5 del Prototipo 3, táctica *Authorize Actors*. En la columna «Acceso» de la tabla
anterior figura el permiso que exige cada ruta; `sesión` significa solo autenticado y
`público` significa sin token.

- **Catálogo central**: `app/core/permissions.py` define los permisos (`Permission`) y el
  mapa `ROLE_PERMISSIONS` rol → permisos. Es la única fuente de verdad; las rutas piden
  un permiso con `Depends(require_permission(Permission.X))` (`app/core/auth.py`), nunca un rol.
- **Denegación por defecto**: un rol que no está en el mapa no tiene permisos. Sin sesión
  válida la respuesta es `401 unauthenticated`; con sesión pero sin el permiso, `403 forbidden`.
  FastAPI resuelve la dependencia antes de ejecutar la ruta, así que una petición denegada no
  modifica datos.
- **Origen del rol**: el rol sale de la base de datos al validar la sesión
  (`principal_from_token`), no del claim del JWT ni de cabeceras del cliente (`X-User-Roles`
  se ignora; `X-Dev-*` solo existe con `IDENTITY_DEV_AUTH=true`). No hay migración ni cambio
  en el JWT.

| Permiso | Operaciones | `admin` | `voter` |
|---|---|:-:|:-:|
| `users:read` | `GET /users` | ✔ | — |
| `users:write` | `POST /users`, `PATCH /users/{id}` | ✔ | — |
| `census:read` | `GET /elections/{id}/voters` | ✔ | — |
| `census:write` | `POST /elections/{id}/voters`, `PATCH /elections/{id}/voters/{user_id}` | ✔ | — |
| `elections:read` | `GET /elections`, `GET /elections/{id}/status` | ✔ | — |
| `elections:manage` | `POST /elections`, `POST /elections/{id}/open`, `POST /elections/{id}/close` | ✔ | — |
| `voting:participate` | `GET /elections/{id}/parameters`, `GET /elections/{id}/eligibility`, `POST /tokens/blind`, `POST /vote-confirmation` | ✔ | ✔ |

`voting:participate` solo opera sobre el usuario autenticado. El administrador la conserva
para no cambiar el comportamiento anterior; quitársela (separación de funciones) queda
pendiente de decisión del grupo. El padrón y la unicidad de la credencial aplican igual.

Pruebas: `tests/test_rbac.py`, con JWT reales y `dev_auth=False`. Comprueba que cada ruta
declara el permiso esperado, la matriz 401/403, los roles desconocidos y las cabeceras
falsificadas, que una modificación denegada no deja cambios, y el flujo de voto completo
de un votante.

## JWT de acceso (contrato con el Gateway)

`POST /login/mfa` devuelve un **JWT firmado con RS256**. El Gateway lo valida sin secretos
compartidos, con la clave pública de `GET /.well-known/jwks.json`.

| Elemento | Valor |
|---|---|
| Cabecera | `alg: RS256`, `typ: JWT`, `kid` (16 hex del SHA-256 de la clave pública DER) |
| `iss` | `IDENTITY_JWT_ISSUER` (por defecto `votaciones-identity`) |
| `aud` | `IDENTITY_JWT_AUDIENCE` (por defecto `votaciones`) |
| `sub` | `users.id` como texto |
| `username`, `role` | Usuario y rol (`admin` o `voter`) |
| `iat`, `nbf`, `exp` | Epoch en segundos; `exp = iat + IDENTITY_SESSION_TTL_SECONDS` (3600 por defecto) |
| `jti` | Id aleatorio de la sesión; identidad guarda solo su SHA-256 en `sessions.token_hash` |

Reglas de validación para el Gateway:

1. Aceptar **solo** `RS256` (rechazar `none` y `HS*`) y buscar la clave por `kid` en el JWKS
   (cacheable; recargar ante un `kid` desconocido para soportar rotación).
2. Comprobar `iss`, `aud`, `exp` y `nbf` (tolerancia de reloj ≤ 30 s, la misma que usa identidad).
3. Autorizar por `role`: las rutas de administración exigen `admin` (identidad, además,
   vuelve a autorizar por permiso; ver «Control de acceso por roles»).
4. **No reenviar el JWT a `ballot`**: la zona de votación es anónima y no debe recibir datos de identidad.

Identidad además comprueba en cada petición que la sesión del `jti` no esté revocada (`/logout`) y
que el usuario siga activo, y toma el rol de la base de datos. Con `GATEWAY_SESSION_CHECK=identity`
(escenario de seguridad 2) el Gateway también lo comprueba: antes de reenviar una ruta `user` o
`admin` consulta `GET /auth/me` por mTLS y reutiliza la respuesta como máximo
`GATEWAY_SESSION_CACHE_TTL_MS` (5 s). Un `logout` o un `PATCH /users/{id}` que pasan por el Gateway
invalidan esa caché al instante; si la revocación llega por otro camino (o hay varias réplicas del
Gateway), la ventana es como mucho ese TTL, no el `exp` del JWT.

La clave del JWT (`jwt_signing.pem`) es **distinta** de la de firma ciega: esta última firma lo que
envía el votante, así que con la misma clave cualquiera podría obtener un JWT forjado.

## Flujo del token anónimo

1. El navegador baja `GET /elections/{id}/parameters` y verifica la firma Ed25519.
2. Genera `nonce` (32 bytes) y el mensaje
   `"votaciones.ballot.anonymous-token.v1\0" || uint16_be(len(election_id)) || election_id || nonce`,
   antepone el prefijo aleatorio RFC 9474 de 32 bytes y lo **ciega** con `token_key`.
3. `POST /tokens/blind` con el mensaje cegado (debe medir exactamente el módulo RSA: 256 bytes).
4. Identidad comprueba urna abierta y padrón (`is_eligible`), firma a ciegas y registra la emisión.
   Un mensaje inválido **no consume** el derecho al token; un segundo intento da `409`.
5. El navegador **desciega**, verifica y arma el sobre del token que entiende `ballot`
   (`ballot/docs/qa/happy-path.md`).

### Para M4 (cliente en el navegador)

El servidor solo hace `BlindSign` (`s = m^d mod n`), pero **`m` debe ser el mensaje codificado con
EMSA-PSS**, no el `prepared` en crudo. `lib/m4/blind.ts` hoy hace `os2ip(prepared)` directamente y por
eso las firmas no verificarían en Go. Lo que falta (RFC 9474, SHA-384, MGF1-SHA384, `sLen = 48`):

1. `EM = EMSA-PSS-ENCODE(prepared, emBits = bitlen(n) - 1)`; `m = OS2IP(EM)`.
2. `blinded = m · r^e mod n`; `inv = r⁻¹ mod n`.
3. `sig = blind_sig · inv mod n` y **verificar** `RSASSA-PSS-VERIFY(prepared, sig)` antes de usarla.

Referencia ejecutable: `tests/rsabssa_client.py` (≈80 líneas). Vectores para comprobar el TS:
`ballot/internal/token/testdata/rfc9474.json.gz` (traen `input_msg`, `salt`, `inv`, `blinded_msg`,
`blind_sig` y `sig`; con `salt` e `inv` fijos el resultado debe coincidir byte a byte).

### Para M3/M4 (nombres de campo)

La API usa `snake_case` en inglés (como `01-Prototype.md §15`). Equivalencias con `lib/m4/api.ts`:

| `ParametrosEleccion` (front) | `GET /elections/{id}/parameters` |
|---|---|
| `electionId` | `election_id` |
| `opciones` | `options` |
| `claveCifradoB64` | `encryption_public_key` (base64url, **sin** relleno) |
| `parametrosFirmadosB64` | `signed_parameters` |
| `firmaParametrosB64` | `signature.value` |
| `algoritmoFirma` / `kidFirma` | `signature.algorithm` / `signature.key_id` |
| *(no existe)* | `token_key.public_key_der` (SPKI DER): **la necesita el cegado** |

Todo va en **base64url sin relleno**, no base64 estándar (`btoa`).

## Decisiones propuestas (pendientes de acuerdo)

- **Parámetros firmados** (M1/M4): JSON canónico (claves ordenadas, sin espacios, ASCII) con
  `v, election_id, name, options, encryption_public_key, opens_at, closes_at, token_key`; firma Ed25519
  sobre `"votaciones.identity.election-parameters.v1\0" || bytes`. `ballot` los guarda sin
  interpretarlos en el Prototype 1.
- **Clave de tokens**: una RSA de 2048 bits de identidad, con `kid` = primeros 16 hex del SHA-256
  de su SPKI DER, registrada en cada elección. La rotación usa `AddTokenVerificationKey`
  (el cliente ya lo expone; aún no hay endpoint que lo dispare).
- **Clave de cifrado de la elección**: la aporta el administrador al crear la urna; identidad
  nunca ve la clave privada.
- `GET /elections/{id}/parameters` exige sesión (como asume `lib/m4/api.ts`), aunque su contenido es público.

## Pendiente de otros frentes

- **M2**: carga de `schema.sql` al iniciar PostgreSQL y mTLS del canal gRPC
  (hoy `grpc.insecure_channel`, igual que el listener de `ballot`).
- **M8**: ejecutar un token real firmado por este servicio contra el verificador Go.

## Configuración (variables de entorno)

| Variable | Defecto | Uso |
|---|---|---|
| `IDENTITY_CENSUS_DATABASE_URL` | = base de Identity | PostgreSQL de Census (en Docker: `postgres-census`) |
| `IDENTITY_BLIND_SIGNATURE_URL` | `http://127.0.0.1:8100` | Servicio Blind Signature |
| `IDENTITY_BLIND_SIGNATURE_API_KEY` | vacío | Secreto compartido opcional (`X-Internal-Token`) |
| `DATABASE_URL` o `IDENTITY_DATABASE_URL` | `postgresql+psycopg://user:password@localhost:5432/votaciones` | PostgreSQL. Acepta el formato `postgresql://` de `.env.example`. Para el Warm Spare del Prototipo 4 se listan varios nodos: `postgresql://u:p@/db?host=postgres:5432&host=postgres-replica:5432&target_session_attrs=read-write` (libpq usa el que acepta escrituras; ver `docs/p4-replication/`) |
| `IDENTITY_AUTO_CREATE_TABLES` | `false` | Crea tablas al arrancar (solo desarrollo; la fuente es `schema.sql`) |
| `IDENTITY_BALLOT_GRPC_ADDR` | `127.0.0.1:9091` | Listener gRPC interno de `ballot` |
| `IDENTITY_BALLOT_GRPC_TIMEOUT_SECONDS` | `5` | Deadline por llamada |
| `IDENTITY_KEYS_DIR` | `./keys` | Claves privadas; se crean con `0600` si faltan. Están en `.gitignore` |
| `IDENTITY_ALLOWED_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Orígenes CORS del frontend, separados por coma |
| `IDENTITY_DEV_AUTH` | `false` | Autenticación simulada (solo desarrollo) |
| `IDENTITY_MFA_CODE` | `123456` | Código MFA de demostración para Prototype 1 |
| `IDENTITY_MFA_CHALLENGE_TTL_SECONDS` | `300` | Vigencia del challenge MFA en segundos |
| `IDENTITY_SESSION_TTL_SECONDS` | `3600` | Vigencia de la sesión y `exp` del JWT, en segundos |
| `IDENTITY_JWT_ISSUER` | `votaciones-identity` | Claim `iss` del JWT (el Gateway valida el mismo) |
| `IDENTITY_JWT_AUDIENCE` | `votaciones` | Claim `aud` del JWT (el Gateway valida el mismo) |

## Ejecutar

```bash
cd identity
uv sync
psql "$DATABASE_URL" -f schema.sql                 # una vez, sobre una base vacía
uv run uvicorn main:app --reload                   # http://localhost:8000/docs
uv run pytest -q
```

`IDENTITY_DEV_AUTH=true` queda disponible únicamente para desarrollo y pruebas.
El flujo normal usa login, MFA y sesión Bearer.

## Docker

`.env.example` documenta todas las variables de despliegue.

```bash
cd identity
docker build -t votaciones-identity .
docker run --env-file .env -p 8000:8000 -v identity-keys:/app/keys votaciones-identity
```

La imagen escucha en el puerto 8000 y guarda las claves en `/app/keys`, que debe ser un
volumen persistente. `schema.sql` se carga aparte sobre PostgreSQL.

## Regenerar los stubs gRPC

Ver `proto/README.md` (incluye la corrección del import relativo).

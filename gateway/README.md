# API Gateway (TypeScript)

Punto de entrada único de los clientes (Web SSR, App móvil y CLI) hacia los servicios
lógicos, según la vista C&C del prototipo 2 (`docs/entregables/P2/cc-view-p2.html`).
Responsabilidades: enrutamiento REST/JSON, validación de JWT, CORS, límites de tasa
y transporte mTLS hacia los servicios internos. No contiene lógica de votación,
identidad ni análisis.

Desde el escenario de seguridad 2 (Prototipo 3) es el **reverse proxy de aplicación**,
detrás del WAF: revalida cada sesión en identity (mediación completa) y sanea las
respuestas para no revelar servicios, hosts ni frameworks. Validación:
[`docs/p3-reverse-proxy/`](../docs/p3-reverse-proxy/README.md).

Está escrito en TypeScript y se ejecuta directamente con Node ≥ 22.19 (eliminación de
tipos nativa); Undici configura el cliente mTLS de los upstreams.

## Ejecutar

```bash
docker compose up --build            # desde la raíz: levanta todo el sistema
curl --cacert .dev-certs/ca-public/ca.crt https://localhost:8088/api
curl --cacert .dev-certs/ca-public/ca.crt https://localhost:8088/readyz
```

Sin Docker (modo local de desarrollo; no publiques estos listeners HTTP):

```bash
pnpm install
pnpm test        # pruebas (node:test)
pnpm typecheck   # tsc --noEmit
```

`pnpm start` requiere Redis con TLS mutuo y RabbitMQ disponibles; configura
`GATEWAY_REDIS_URL`, `GATEWAY_REDIS_TLS_CA_FILE`, `GATEWAY_REDIS_TLS_CERT_FILE`,
`GATEWAY_REDIS_TLS_KEY_FILE` y `GATEWAY_RABBITMQ_URL` (o
`GATEWAY_RABBITMQ_URIS` con una lista separada por comas), además de los upstreams.

## Catálogo de endpoints (CR-01)

La fuente de verdad es [`src/routes.ts`](src/routes.ts); `GET /api` lo devuelve en JSON.
Acceso: **public** sin token · **user** JWT válido · **admin** JWT con rol `admin` ·
**anonymous** ruta de votación sin credenciales.

| Método | Ruta pública | Servicio | Ruta del servicio | Acceso |
| --- | --- | --- | --- | --- |
| POST | `/api/auth/login` | Auth | `/login` | public |
| POST | `/api/auth/login/mfa` | Auth | `/login/mfa` | public |
| GET | `/api/auth/me` | Auth | `/auth/me` | user |
| POST | `/api/auth/logout` | Auth | `/logout` | user |
| GET · POST | `/api/auth/users` | Auth | `/users` | admin |
| PATCH | `/api/auth/users/:userId` | Auth | `/users/:userId` | admin |
| GET | `/api/elections/open` | Election | `/elections/open` | public |
| GET · POST | `/api/elections` | Election | `/elections` | admin |
| GET | `/api/elections/:id/parameters` | Election | `/elections/:id/parameters` | user |
| GET | `/api/elections/:id/status` | Election | `/elections/:id/status` | admin |
| POST | `/api/elections/:id/open` | Election | `/elections/:id/open` | admin |
| POST | `/api/elections/:id/close` | Election | `/elections/:id/close` | admin |
| GET | `/api/identity/keys` | Identity | `/keys` | public |
| GET | `/api/identity/elections/:id/eligibility` | Identity | `/elections/:id/eligibility` | user |
| POST | `/api/identity/tokens/blind` | Identity | `/tokens/blind` | user |
| POST | `/api/identity/vote-confirmation` | Identity | `/vote-confirmation` | user |
| GET · POST | `/api/identity/elections/:id/voters` | Identity | `/elections/:id/voters` | admin |
| PATCH | `/api/identity/elections/:id/voters/:userId` | Identity | `/elections/:id/voters/:userId` | admin |
| POST | `/api/ballots` | Ballot | `/v1/ballots` | anonymous |
| GET | `/api/ballots/elections/:id/parameters` | Ballot | `/v1/elections/:id/parameters` | anonymous |
| GET | `/api/ballots/elections/:id/results` | Ballot | `/v1/elections/:id/results` | anonymous |
| POST | `/api/tally/elections/:id` | Tally | `/v1/tally/elections/:id` | admin |
| GET | `/api/tally/elections/:id` | Tally | `/v1/tally/elections/:id` | user |
| GET | `/api/analytics/summary` | Analytics | `/v1/analytics/summary` | user |
| GET | `/api/analytics/elections` | Analytics | `/v1/analytics/elections` | user |
| GET | `/api/analytics/elections/:id[/results\|/participation\|/turnout]` | Analytics | `/v1/analytics/elections/:id[...]` | user |
| POST | `/api/analytics/elections/:id/recompute` | Analytics | `/v1/analytics/elections/:id/recompute` | admin |
| GET | `/api/notifications` | Notifications | `/v1/notifications` | user · provisional |

- **Blind Signature no tiene ruta**: según la vista solo es accesible desde Identity.
- Las rutas **provisionales** dependen de contratos que Notifications aún no ha
  publicado. Hay que confirmarlas con Camilo.
- Un servicio sin URL configurada responde `503 service_not_configured`.
- La consulta (`?limit=…`) se reenvía tal cual.
- `GET /api` publica solo `method`, `path`, `access` y `description` de cada ruta: no
  dice qué servicio la atiende ni si está configurado.
- La CLI de administración (`admin-cli/`) usa exclusivamente estas rutas; una prueba
  (`test/cli-catalog.test.ts`) comprueba que cada operación de la CLI está en el catálogo.

## Contrato JWT con identity (CR-04 / JU-05)

Acordado con Julian; el lado emisor está en `identity/README.md`, sección
"JWT de acceso (contrato con el Gateway)".

- Algoritmo **RS256**. Se rechaza cualquier otro `alg`, incluidos `none` y `HS*`
  (evita la confusión de algoritmo con la clave pública).
- La clave pública se obtiene del JWKS de identity (`GATEWAY_JWKS_URL`, p. ej.
  `http://identity:8000/.well-known/jwks.json`) y se elige por el `kid` de la cabecera.
  El Gateway no comparte ningún secreto: solo identity puede firmar tokens.
- El JWKS se cachea. Si llega un `kid` desconocido (rotación de clave) se recarga, como
  mucho una vez cada 30 s para que tokens con `kid` inventados no saturen a identity. Solo
  se aceptan claves RSA de firma de al menos 2048 bits.
- Claims exigidos: `iss` = `votaciones-identity` (`GATEWAY_JWT_ISSUER`), `aud` =
  `votaciones` (`GATEWAY_JWT_AUDIENCE`), `sub` (id del usuario, en texto) y `exp`. Si viene
  `nbf` también se aplica. Se toleran 30 s de desfase de reloj.
- Rol: claim `role` (`admin` | `voter`). `admin` habilita las rutas de administración.
- El token llega en `Authorization: Bearer <jwt>`. Con un token válido, el Gateway
  reenvía al servicio `Authorization`, `X-User-Id` y `X-User-Roles`, **excepto a Ballot**,
  que nunca recibe nada de identidad. Las cabeceras `X-User-*` que envíe el cliente se
  descartan siempre.
- Token inválido o expirado: `401 invalid_token`. Si identity no responde y no hay JWKS en
  caché: `503 auth_unavailable`.
- **Revocación y mediación completa** (`GATEWAY_SESSION_CHECK=identity`, activo en
  Compose): tras validar la firma, el Gateway consulta `GET /auth/me` en identity (por el
  mismo cliente mTLS) antes de reenviar cualquier ruta `user` o `admin`. Si identity
  responde 401/403 (sesión revocada, usuario desactivado), el Gateway responde
  `401 invalid_token` sin contactar el servicio destino. El rol que decide `admin` es el
  que devuelve identity, no el claim del JWT. El resultado positivo se cachea por
  `sha256(token)` durante `GATEWAY_SESSION_CACHE_TTL_MS` (5 s), nunca más allá del `exp`;
  un `POST /api/auth/logout` o un `PATCH /api/auth/users/:id` correctos invalidan la caché
  al momento en esa réplica; una consulta a identity que estaba en vuelo durante esa
  invalidación no vuelve a guardar su resultado. Tras el `PATCH`, el id que se invalida es
  el que devuelve identity en el cuerpo (`/users/05` es el usuario 5). Si identity no
  responde, falla cerrado: `503 auth_unavailable`.
  Las rutas `public` y `anonymous` (Ballot) nunca provocan la consulta.

**Modo `passthrough`** (solo desarrollo): si no hay `GATEWAY_JWKS_URL`, el Gateway exige
un Bearer en las rutas `user` y `admin` pero delega su validación y la del rol en el
servicio de destino. `GATEWAY_JWT_SECRET` ya no se admite: si está definido, el Gateway
no arranca, para que ningún despliegue crea que sigue validando con HS256.

## Ruta anónima de votación

En las rutas `anonymous` (Ballot) el Gateway solo reenvía `Content-Type`, `Accept` y
`Accept-Language`. No reenvía `Authorization`, cookies, `X-Forwarded-For`, `User-Agent`,
`Referer` ni `X-Request-Id`, y no registra IP, cuerpo ni identificadores. Así Ballot no
puede vincular una papeleta con el votante. El Servidor SSR de la web aplica la misma
regla antes de llegar al Gateway.

Además, el Gateway nunca reenvía `Authorization` ni `X-User-*` al servicio Ballot,
aunque se le añada una ruta que no sea `anonymous`: la zona de votación no recibe nada
de identidad.

## Otras protecciones

- **CORS**: solo los orígenes de `GATEWAY_ALLOWED_ORIGINS` reciben
  `Access-Control-Allow-Origin`, sin credenciales (la autenticación va en la cabecera
  `Authorization`, no en cookies). La web no lo necesita porque llama al Gateway desde su
  servidor; está para clientes de navegador que llamen directamente. A esos orígenes se
  les expone `X-Request-Id` (`Access-Control-Expose-Headers`); el Servidor SSR de la web
  también lo reenvía al navegador.
- **Límites de tasa** por cliente y minuto: `login` 20, `default` 300, `ballot` 600.
  Responde `429` con `Retry-After`. La cuota es por IP de origen; detrás del Servidor SSR
  todas las peticiones de la web comparten la IP del contenedor, salvo que un proxy de
  borde envíe `X-Forwarded-For` (`GATEWAY_TRUST_FORWARDED_FOR=true`). Las papeletas nunca
  llevan la IP del votante, así que su cuota es compartida y más alta. Los contadores son
  atómicos y compartidos por todas las réplicas mediante Redis; si Redis no permite
  aplicar el límite, el Gateway responde `503 rate_limit_unavailable`.
- **Cache-aside de lecturas**: solo se cachean respuestas JSON `200` de
  `/api/elections/open`, parámetros de Election/Ballot y resultados publicados de
  Ballot/Tally/Analytics. No se cachean lecturas en tiempo real (resumen, participación,
  turnout ni estado), pues dependen de eventos de votos o censo que no forman parte de
  esta invalidación. Se respetan `private`, `no-store` y `no-cache`, y el tamaño máximo.
  Las rutas protegidas se autentican antes de consultar Redis y la clave incluye usuario
  y roles; también incluye consulta, parámetros, idioma y versiones de invalidación.
  Un fallo de lectura/escritura de caché reenvía al servicio; si RabbitMQ pierde conexión,
  las lecturas cacheables omiten tanto la lectura como la escritura de caché hasta que se
  restaure el consumidor.
- Las respuestas de elecciones se invalidan con `election.*`; los resultados, con
  `tally.completed`. El consumidor confirma el evento después de incrementar la versión
  Redis, reencola ante fallos transitorios y manda mensajes inválidos a la DLQ. Al conectar
  o reconectar, avanza primero la versión global antes de habilitar los hits de caché.
  Redis usa
  un contenedor separado en `cache-net`, sin puerto publicado, TLS mutuo y certificado
  validado por la CA de desarrollo. RabbitMQ usa una red de cliente separada para el
  Gateway. La pérdida del consumidor de invalidación hace que `/readyz` se degrade.
- Tiempo máximo por servicio (`504`), servicio caído (`502`), cuerpo máximo de 1 MiB
  (`413`), método no permitido (`405` con `Allow`). Las cookies que fije un servicio no
  se reenvían.
- Errores propios del Gateway: `{"error": {"code": "...", "message": "...", "requestId": "..."}}`.
  Los mensajes no nombran el servicio; el detalle va al log con el mismo `requestId`.
- **Toda respuesta lleva `X-Request-Id`**, que correlaciona con el log del Gateway. La
  línea de acceso de cada petición incluye `forwarded: true|false`: `false` significa que
  el Gateway la rechazó (ruta, tasa, token, sesión, rol) sin llegar al servicio.
- **Respuestas de los servicios saneadas**:
  - `5xx` → cuerpo descartado; `502` (o `503`/`504` con `Retry-After`) y
    `{"error":{"code":"upstream_error",...}}`. Esto incluye los 5xx con formato acordado
    de identity (`ballot_unavailable`, `blind_signature_unavailable`...): sus códigos
    nombran servicios internos, así que el cliente solo ve `upstream_error` y el código
    original queda en el log (`upstreamStatus`, `service`) con el mismo `requestId`.
  - `4xx` con el formato acordado se reconstruye conservando solo el código:
    `{"error":"<código>","requestId":"..."}` (Ballot, Tally, Analytics) o
    `{"error":{"code":...,"message":...,"requestId":...}}` (identity; `message` solo si
    es texto). Cualquier otro campo se descarta. Cualquier otro cuerpo (el 422 de
    validación del framework, el `404 page not found` en texto plano, HTML) se reescribe a
    `{"error":{"code":"invalid_request|unauthenticated|forbidden|not_found|conflict|request_error",...}}`.
  - `Location` solo se reenvía si es relativa y empieza por `/api/`.
  - Solo se reenvían las cabeceras de la allowlist (`Content-Type`, `Cache-Control`,
    `ETag`, `Last-Modified`, `Retry-After`).
- `GET /readyz` responde solo `{"status":"ready"|"degraded"}`; el estado por servicio va
  al log. Como es público, el resultado se reutiliza 2 s y las consultas simultáneas
  comparten una sola ronda de sondas (no una ráfaga mTLS por petición). `GET /healthz` no cambia (lo usan Compose y la validación de segmentación).

## Circuit Breaker (Prototipo 4, confiabilidad 4)

`src/circuitBreaker.ts` envuelve solo la llamada al servicio de destino, después de la
autenticación, la sesión, el RBAC y el límite de tasa: un circuito abierto nunca deja
pasar una petición que esos controles rechazarían (responde `401`/`403` como siempre).

- **Un circuito por servicio lógico y por réplica** (`auth`, `election`, `analytics`...),
  en memoria y sin compartir. Cada réplica cuenta solo las peticiones que ella atiende:
  necesita 5 fallas consecutivas propias para abrir el suyo. Por eso 15 peticiones
  fallidas en total no garantizan que se abran los 3 circuitos; depende de cómo reparta
  el tráfico el balanceador (hoy el WAF, por el alias `gateway`), y una respuesta correcta
  en una réplica reinicia su cuenta. Mientras unas réplicas tengan el circuito abierto y
  otras no, el cliente puede recibir 503 rápidos y respuestas lentas mezcladas.
- **Estados**: `closed` → 5 fallas consecutivas → `open` (responde `503
  service_unavailable` con `Retry-After`, sin contactar el servicio) → a los 10 s
  `half-open` (pasa una sola petición de prueba, sin reintentos; las demás reciben `503`)
  → `closed` si el servicio responde (también con un `500`, que muestra que está
  disponible) u `open` de nuevo ante una falla de disponibilidad.
- **Falla de disponibilidad**: error de red, timeout o `502`/`503`/`504` del servicio.
  Un `4xx` (autenticación, permisos, validación, negocio) muestra que el servicio responde:
  cuenta como éxito. Un `500` (u otro 5xx) ni suma ni resta: es una falla de esa petición
  concreta, y si contara, un cliente podría abrir el circuito para todos con una entrada
  que provoque un error.
- **Se cuenta una falla por petición lógica**, después de los reintentos, no una por
  intento HTTP.
- **Lecturas (`GET`)**: timeout de 3 s por intento, que cubre también la lectura del
  cuerpo, y hasta 2 reintentos con backoff exponencial y jitter (≈100 ms, ≈200 ms) ante
  una falla de disponibilidad. No se reintenta si el servicio envió `Retry-After` ni si el
  circuito cambió de estado mientras tanto.
- **Escrituras** (`POST`, `PATCH`, `PUT`, `DELETE`; entre ellas el voto): nunca se
  reintentan y conservan `GATEWAY_UPSTREAM_TIMEOUT_MS`.
- **Concurrencia**: cada transición cambia la "época" del circuito; el resultado de una
  petición autorizada en otra época (una lenta que termina tarde) se descarta.
- **Log**: `circuit state changed` (`service`, `from`, `to`, `reason`) en cada transición,
  `upstream retry` en cada reintento, y en la línea de acceso `attempts` (intentos HTTP
  reales; `0` si no salió ninguno) y `circuit` (estado al decidir la petición), aparte de
  `forwarded`. Ninguna respuesta pública nombra el servicio ni el estado interno.
- **Interruptor**: `GATEWAY_CIRCUIT_BREAKER=off` (valor por defecto en código) conserva el
  comportamiento anterior: un solo intento con el timeout global. Compose lo activa.

## Configuración

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `GATEWAY_PORT` | `8088` | Puerto del listener |
| `GATEWAY_AUTH_URL` … `GATEWAY_NOTIFICATIONS_URL` | — | URL base de cada servicio: `AUTH`, `ELECTION`, `IDENTITY`, `BALLOT`, `TALLY`, `ANALYTICS`, `NOTIFICATIONS` |
| `GATEWAY_AUTH_MODE` | `jwt` si hay JWKS, si no `passthrough` | Modo de autenticación |
| `GATEWAY_JWKS_URL` | — | JWKS de identity con la clave pública del JWT |
| `GATEWAY_JWT_ISSUER` · `_AUDIENCE` | `votaciones-identity` · `votaciones` | `iss` y `aud` exigidos |
| `GATEWAY_ALLOWED_ORIGINS` | — | Orígenes CORS, separados por coma |
| `GATEWAY_RATE_LIMIT_LOGIN` · `_DEFAULT` · `_BALLOT` | `20` · `300` · `600` | Peticiones por minuto (`0` desactiva) |
| `GATEWAY_REDIS_URL` | — | URL `rediss://` obligatoria en el proceso Gateway |
| `GATEWAY_REDIS_TLS_CA_FILE` | — | CA que valida el certificado TLS de Redis |
| `GATEWAY_REDIS_TLS_CERT_FILE` · `_KEY_FILE` | — | Certificado/clave cliente para mTLS con Redis |
| `GATEWAY_RABBITMQ_URIS` / `GATEWAY_RABBITMQ_URL` | — | URLs AMQP del consumidor de invalidación; varias separadas por comas, con la singular como respaldo |
| `GATEWAY_READ_CACHE_TTL_MS` | `30000` | TTL de respaldo de lecturas cacheables |
| `GATEWAY_READ_CACHE_MAX_BYTES` | `262144` | Tamaño máximo del cuerpo JSON cacheado |
| `GATEWAY_TRUST_FORWARDED_FOR` | `false` | Usar `X-Forwarded-For` como IP del cliente |
| `GATEWAY_UPSTREAM_TIMEOUT_MS` | `10000` | Tiempo máximo por petición al servicio |
| `GATEWAY_MAX_BODY_BYTES` | `1048576` | Tamaño máximo del cuerpo |
| `GATEWAY_SESSION_CHECK` | `off` | `identity`: revalida cada sesión en identity (`GET /auth/me`); exige `GATEWAY_AUTH_URL` y modo `jwt`. Compose lo activa |
| `GATEWAY_SESSION_CACHE_TTL_MS` | `5000` | Tiempo que se reutiliza una sesión ya comprobada (ventana máxima de revocación) |
| `GATEWAY_SESSION_CACHE_MAX` | `10000` | Sesiones en caché; se expulsa la más antigua |
| `GATEWAY_TLS_REQUIRED` | `false` | Habilita HTTPS de entrada; exige certificado, clave y certificado de autorización público de clientes |
| `GATEWAY_TLS_CERT_FILE` · `_KEY_FILE` · `_CLIENT_CA_FILE` | — | Identidad TLS del Gateway y certificado de autorización público de los clientes mTLS internos |
| `GATEWAY_UPSTREAM_TLS_REQUIRED` | `false` | Exige HTTPS/mTLS para todos los upstreams |
| `GATEWAY_UPSTREAM_TLS_CA_FILE` | — | Certificado de autorización público que valida los certificados de servicio |
| `GATEWAY_UPSTREAM_TLS_CERT_FILE` · `_KEY_FILE` | — | Certificado/clave cliente presentados a los upstreams |
| `GATEWAY_CIRCUIT_BREAKER` | `off` | `on`: Circuit Breaker, timeout corto y reintentos en GET. Compose lo activa |
| `GATEWAY_CB_FAILURE_THRESHOLD` | `5` | Peticiones fallidas consecutivas que abren el circuito |
| `GATEWAY_CB_OPEN_MS` | `10000` | Tiempo abierto antes de admitir una prueba (`half-open`) |
| `GATEWAY_CB_READ_TIMEOUT_MS` | `3000` | Timeout de cada intento de un GET (respuesta y cuerpo) |
| `GATEWAY_CB_READ_RETRIES` | `2` | Reintentos máximos de un GET |
| `GATEWAY_CB_BACKOFF_MS` | `100` | Base del backoff exponencial entre reintentos |

En `docker-compose.yml`, Auth y Election apuntan por ahora a `identity`, que todavía
contiene esas funciones. Cuando Julian y Fabian separen sus servicios, solo cambian
`GATEWAY_AUTH_URL` y `GATEWAY_ELECTION_URL`, sin tocar los clientes.
Compose activa los dos modos TLS y publica el Gateway únicamente detrás del WAF.

| Módulo | Responsabilidad |
| --- | --- |
| `src/routes.ts` | Catálogo de rutas, acceso y cuotas |
| `src/router.ts` | Coincidencia de rutas y construcción de la ruta del servicio |
| `src/jwt.ts` | Validación RS256 y caché del JWKS |
| `src/circuitBreaker.ts` | Circuit Breaker por servicio, timeout por intento y reintentos de GET |
| `src/session.ts` | Comprobación de la sesión en identity y su caché |
| `src/rateLimit.ts` | Ventana fija por cliente y cuota compartida |
| `src/cache.ts` · `src/redis-store.ts` | Claves cache-aside y almacenamiento Redis/TLS |
| `src/cache-events.ts` | Consumidor de invalidaciones y DLQ |
| `src/config.ts` | Variables de entorno |
| `src/app.ts` | CORS, autenticación, reenvío, saneamiento de respuestas y errores |
| `src/server.ts` | Servidor HTTPS/mTLS en Compose |

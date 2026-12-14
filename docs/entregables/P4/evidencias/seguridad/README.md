# Regresión de seguridad del Prototipo 4

Este documento comprueba que los cinco escenarios de seguridad del Prototipo 3 se siguen cumpliendo sobre la arquitectura del Prototipo 4: Gateway e Identity con 3 réplicas, sidecars de ACL por réplica, la red `gw-peer-net` entre réplicas, la interoperabilidad SOAP y el Circuit Breaker (C4) activo.

## Condiciones de la corrida válida (`results/run3/`)

| Dato | Valor |
|---|---|
| Fecha (UTC) | 2026-12-14T01:36:22Z |
| Commit | `0f07aaf` (rama `feat/p4-circuit-breaker`, sobre `origin/main` `c71ea1c`). El árbol solo tenía sin rastrear esta carpeta. |
| Circuit Breaker | `on` en gateway-1..3: umbral 5, 10 s abierto, lectura 3 s, 2 reintentos GET. Configuración por defecto de `docker-compose.yml`. |
| Sesiones | `GATEWAY_SESSION_CHECK=identity` con caché de 5 s en las 3 réplicas. |
| Entorno | Windows 11, Git Bash, Docker 29.9.2, Compose 5.6.1, Node 26.13.1, Python 3.13.1, curl 8.17.0 (Schannel). |
| Contenedores | Los 40 servicios del proyecto estaban levantados y sanos; el listado está en `00-condiciones.txt`. |

Comando, desde la raíz del repositorio y con el stack levantado:

```bash
bash docs/entregables/P4/evidencias/seguridad/run-all.sh run3
```

`run-all.sh` escribe en `results/<corrida>/`:

- `00-condiciones.txt`: las condiciones de la tabla anterior.
- `NN-*.txt`: la salida completa de cada verificación.
- `codigos.tsv`: el código de salida y la duración de cada paso.

## Resultado por escenario

| # | Escenario | Comprobaciones (script) | Resultado | Fallas |
|---|---|---|---|---|
| 1 | Secure Channel (TLS/mTLS) | `verify-secure-channel.sh` (nuevo; automatiza las sondas manuales de P3). Además, E2E de voto para el canal gRPC entre identity y ballot. | 74 correctas, 0 fallidas, 1 no ejecutada por curl. El E2E de voto pasó, lo que cubre el canal gRPC. | Ninguna |
| 2 | Reverse Proxy (y sesiones) | `verify-reverse-proxy.sh --static` y en vivo; complemento P4, sección A | En `run3`: estático 20/21, en vivo 58/59, complemento 9/9. En `run3-cli`, con las dependencias de Maven descargadas: estático 21/21 y en vivo 59/59. | Ninguna. La falla de `run3` era del entorno y se resolvió en `run3-cli`. |
| 3 | Network Segmentation | `verify-segmentation.sh` | 228 correctas, 0 fallidas | Ninguna |
| 4 | WAF | `verify-waf.sh` | 25 correctas, 0 fallidas | Ninguna |
| 5 | RBAC | `rbac_live.py`; `pytest identity/tests/test_rbac.py`; pruebas del Gateway; complemento P4, sección B | 7/7. 47 aprobadas. 132/132. 16/16. | Ninguna |

**No se encontró ninguna regresión real.** La única falla de `run3` era del entorno: faltaban las dependencias de Maven de la CLI. Se resolvió y se repitió en `run3-cli` (ver la tabla de fallas).

### Corrida complementaria (`results/run3-cli/`)

`run3-cli` se ejecutó el 2026-12-14 a las 02:08 UTC, con el mismo commit y la misma configuración que `run3`. Antes se descargaron en `~/.m2` las dependencias de `admin-cli`, desde Maven Central (el repositorio por defecto del `pom.xml`, sin repositorios adicionales). No se cambiaron versiones ni dependencias del proyecto.

```bash
cd admin-cli && sh ./mvnw -B test                      # 29 pruebas, 0 fallas (descarga las dependencias)
sh ./mvnw -B -q package -DskipTests && cd ..           # admin-cli/target/votaciones-admin.jar (ignorado por git)
ONLY='reverse-proxy|e2e' bash docs/entregables/P4/evidencias/seguridad/run-all.sh run3-cli
```

| Paso | Resultado |
|---|---|
| Modo estático | 21/21, incluidas las pruebas de la CLI: todos los comandos piden solo `/api/...` y `ApiClient` rechaza las rutas internas. |
| Modo en vivo | 59/59, ahora con la CLI real en lugar de curl: login con MFA, `users list` y `create`, y `elections create`, `open`, `status` y `close`, todo por el WAF. |
| E2E | Pasó con la elección 9. |

### 1. Secure Channel

[`verify-secure-channel.sh`](verify-secure-channel.sh) ejecuta las sondas internas desde contenedores efímeros (`espivota/netfw:dev`). Cada contenedor comparte el espacio de red del origen y presenta el certificado que se indica.

- **Borde.**
  - Los puertos 8088 y 3000 negocian TLS 1.3 con `Verify return code: 0`.
  - Se acepta TLS 1.2 (el mínimo configurado). TLS 1.1 se rechaza con `alert protocol version`.
  - HTTP plano recibe 400.
  - Un cliente que no confía en la CA local no acepta el certificado del WAF.
- **WAF → `gateway`, `gateway-1`, `gateway-2`, `gateway-3`.** Con el certificado del WAF responde 200. Se rechazan:
  - las conexiones sin certificado de cliente;
  - HTTP plano;
  - un cliente que no confía en la CA;
  - un certificado válido de otro servicio (ballot), aunque esté firmado por la misma CA.
- **Platform → Gateway.** Responde 200.
- **WAF → Platform.** Con certificado responde 200; sin certificado se rechaza.
- **gateway-1 → servicios internos.** Hacia identity, identity-1..3, ballot, tally, analytics, notification e interop-adapter: con certificado responde 200; sin certificado se rechaza.
- **Canal entre réplicas (nuevo en P4).**
  - gateway-2 → gateway-3-peer con mTLS responde 200; sin certificado se rechaza.
  - El aviso `/internal/sessions/invalidate` con el certificado del Gateway responde 204; con el del WAF responde 404.
- **Interoperabilidad (nuevo en P4).** interop-adapter → soap-registry: con certificado responde 200, sin certificado se rechaza. interop-adapter → identity responde 200.
- **Certificados.**
  - Los SAN de `gateway` e `identity` incluyen el nombre lógico y las 3 réplicas.
  - Los 17 certificados están firmados por la CA local y siguen vigentes durante más de 30 días.
  - Solo `dev-certificates` monta la llave privada de la CA.
- **Identity → Ballot (gRPC).** curl no puede sondear este canal. Lo cubre el E2E de voto (`10-e2e.txt`), que emite la papeleta por él. El script lo informa como NO EJECUTADO y no lo cuenta como correcto.

### 2. Reverse Proxy y revocación de sesión entre réplicas

`verify-reverse-proxy.sh` ya estaba adaptado a P4. Comprobó lo siguiente:

- Solo el WAF y mobile publican puertos.
- Las 3 réplicas del Gateway comparten la configuración de sesión.
- Ningún servicio es alcanzable desde el host.
- Un token revocado se rechaza de inmediato y también pasados 5 s.
- Un usuario desactivado pierde el acceso.
- Las respuestas no revelan servicios ni frameworks.

El complemento [`verify-p4-sessions-cb.py`](verify-p4-sessions-cb.py), sección A, prueba la revocación réplica por réplica:

1. Se calienta la caché de sesión de gateway-1..3 con el mismo token: 6 respuestas 200.
2. Se cierra la sesión por el WAF: 204, atendido por una réplica.
3. Las otras dos réplicas registran `session invalidated by peer`.
4. El mismo token recibe 401 en cada réplica y por el WAF. El log de cada réplica muestra `forwarded:false`, es decir, el servicio nunca recibe la petición.

### 3. Network Segmentation

`verify-segmentation.sh` ya consideraba las réplicas. Sus secciones y comprobaciones correctas:

| Sección | Correctas |
|---|---|
| Sidecars con denegación por defecto y servicios sin `NET_ADMIN` | 32 |
| Puertos del host | 53 |
| Flujos permitidos, con mTLS (incluye el canal entre réplicas por `gw-peer-net`) | 39 |
| Movimientos laterales denegados | 83 |
| Atacante en la red de borde | 13 |
| Registro de los intentos denegados en los sidecars | 8 |

La red de avisos entre réplicas solo la ven las réplicas del Gateway: identity-1 y el WAF no resuelven `gateway-*-peer`.

### 4. WAF

`verify-waf.sh`: los 16 ataques reciben 403, entre ellos SQLi, XSS, path traversal, escáneres y el cuerpo JSON. Las peticiones legítimas por el API y por la web no se bloquean. El WAF resuelve `gateway` al arrancar, y desde entonces reparte la carga entre las 3 réplicas.

### 5. RBAC, y el Circuit Breaker frente a 401/403

- `rbac_live.py`, 7/7: el votante recibe 403 en las rutas de administración; sin token, 401; el administrador, 200.
- Pruebas unitarias de RBAC en identity: 47 aprobadas.
- Pruebas del Gateway: 132/132, incluidas las de auth y RBAC con el circuito abierto.

El complemento, sección B, pausa analytics y abre su circuito en cada réplica. En cada una hicieron falta 6 peticiones hasta obtener el 503 rápido, y el log registra una transición a `open`. Con el circuito abierto:

| Petición | Respuesta |
|---|---|
| Sin token | 401 |
| Token inválido | 401 |
| Votante en `POST /api/analytics/elections/1/recompute` (ruta de administración) | 403 |
| Votante en `GET /api/analytics/summary` | 503 |

Todas las respuestas tardan entre 9 y 26 ms y su log muestra `forwarded:false, attempts:0`. **El Circuit Breaker no cambia los códigos de autenticación ni de autorización**, porque estos se deciden antes de llegar al circuito. analytics se reanuda siempre en un bloque `finally`. La API volvió a responder 200 6,4 s después de reanudarlo.

## Fallas y su clasificación

### Corrida válida (`run3`)

| Falla | Clasificación | Detalle |
|---|---|---|
| Pruebas de la CLI Java (`mvnw -o test`), en el modo estático y en el modo en vivo de `verify-reverse-proxy.sh` | Entorno (**resuelta**) | Maven corre sin conexión (`-o`) y las dependencias (picocli, jackson) nunca se habían descargado en esta máquina; el modo en vivo usó curl con las mismas rutas. Con autorización se descargaron en `~/.m2` y la repetición (`run3-cli`) pasó completa. |

### Corridas anteriores (se conservan como registro)

| Corrida | Falla | Clasificación | Corrección |
|---|---|---|---|
| prueba manual | `verify-secure-channel.sh` daba por negociado TLS 1.1 | Script (nuevo) | openssl imprime la versión que intenta aunque el handshake falle. Ahora se exige una suite negociada. |
| prueba manual | El complemento A aceptaba el token tras el logout | Script (nuevo) | Usaba `/api/elections/open`, una ruta pública en la que el token no se evalúa. Se cambió por `/api/analytics/summary`, que requiere usuario. |
| run1 | WAF 0/25, 3 sondas del host en segmentación, parte de reverse-proxy en vivo | Entorno | El curl de Git for Windows (Schannel) consulta la revocación y la CA local no publica CRL, así que cada petición termina en exit 60. |
| run1 | `rbac_live.py` terminó con `UnicodeEncodeError` | Entorno | Consola cp1252. |
| run1, run2 | `GATEWAY_SESSION_CHECK='identity'` (esperado `identity`) | Entorno | Python en Windows escribe `\r\n`. |
| run2 | 3 sondas del host en segmentación seguían en 000 | Entorno | Con `MSYS_NO_PATHCONV=1`, `CURL_HOME=/tmp/...` deja de traducirse para `curl.exe`. |

### Adaptaciones de entorno

Las adaptaciones solo se activan en Windows, dentro de `run-all.sh`. No modifican los scripts de P3 ni la configuración del sistema:

- **Shim de `python3`.** Llama a `python`, elimina los `\r` y conserva el código de salida.
- **`.curlrc` temporal con `ssl-no-revoke`, en una ruta de Windows.** Equivale al comportamiento de curl con OpenSSL en Linux o macOS, que no consulta la revocación por defecto. La cadena se sigue validando contra `--cacert`: sin la CA, la conexión falla igual (exit 60, comprobado en el escenario 1).
- **`PYTHONUTF8=1`** para la salida de Python.
- **`MSYS_NO_PATHCONV=1`** solo para los scripts que pasan rutas de contenedor a `docker run`.

Ninguna protección del sistema se modificó para que una prueba pasara.

## Datos que modifican las pruebas

Las pruebas en vivo de reverse-proxy crean y desactivan usuarios de prueba, y cada E2E crea una elección. Por eso el E2E corre al final; pasó con la elección 7 en `run3` y con la 9 en `run3-cli`. Antes de la demostración puede ser conveniente partir de una base limpia, sin borrar volúmenes de otros proyectos.

## Limitaciones y lo que falta integrar

- **Puertos del host ocupados por procesos ajenos.** Otros procesos del host (otro proyecto local) ocupan `localhost:8000` y `localhost:5432`. El script de segmentación los marca como AVISO y no los cuenta. Que el proyecto no publica esos puertos lo confirma la comprobación estática de `docker compose config`.
- **Rama nueva de un compañero.** `origin/feat/p4-replication` apareció el 2026-12-13, después de estas corridas, y no está en `main`. No se verificó.
- **Canal gRPC entre identity y ballot.** Solo está cubierto de forma indirecta, por el E2E.
- **Componentes que todavía no están en `main` ni en el compose.** `.dev-certs` ya contiene certificados para ellos, emitidos de antemano, pero ningún servicio los usa todavía:

  | Componente | Táctica |
  |---|---|
  | Balanceadores dedicados | D1 |
  | Cache-Aside con Redis (PR #51, abierto) | D2 |
  | Postgres en espera activa | C1 |
  | Consul | C2 |
  | Clúster RabbitMQ (hoy hay un solo nodo) | C3 |

  **Tras la integración final hay que repetir:**
  - `run-all.sh` completo.
  - La segmentación extendida a los nodos nuevos: ACL de sus sidecars, flujos permitidos y denegados, y puertos.
  - El Secure Channel hacia redis, lb-*, consul, postgres-replica y rabbitmq.
  - El complemento A si cambia el reparto entre réplicas, por ejemplo con un balanceador delante del Gateway.
  - Con PR #51: que la caché no sirva respuestas de rutas autenticadas a otro usuario ni se salte la revocación.

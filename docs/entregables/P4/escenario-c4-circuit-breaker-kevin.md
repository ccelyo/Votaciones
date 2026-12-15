# Escenario C4: Circuit Breaker en el API Gateway

**Responsable:** Kevin David Rodriguez Riveros · **Componente:** `gateway/` (API Gateway) · **Rama:** `feat/p4-circuit-breaker`

**Atributo de calidad:** confiabilidad (disponibilidad ante la falla de un servicio interno).

**Commits:**

| Commit | Contenido |
|---|---|
| `bbc0dd5` | Implementación |
| `0f07aaf` | Evidencia de la inyección de fallas |
| `07b8e45` | Regresión de seguridad |

Este documento está preparado para trasladarse a la sección de confiabilidad de `p4_2c.md`. Sigue el mismo formato: escenario, tácticas, patrón, componentes, evidencia, decisiones y límites.

## 1. Escenario de calidad

| Parte | Descripción |
|---|---|
| **Fuente** | Una falla interna: el servicio Analytics deja de responder (proceso colgado, no caído), mientras usuarios autenticados lo siguen consultando desde la web, la app o la CLI, a través del WAF y el Gateway. |
| **Estímulo** | Llegan peticiones `GET /api/analytics/summary` a un servicio que acepta la conexión pero nunca responde. En la demo: `docker compose pause analytics`, 60 peticiones con concurrencia 6. |
| **Artefacto** | El API Gateway (3 réplicas, `gateway-1..3`), en concreto su conexión hacia Analytics (`gateway/src/circuitBreaker.ts`, usado por `app.ts`). Indirectamente, el resto de rutas y servicios que comparten el Gateway. |
| **Entorno** | Operación normal del Prototipo 4: WAF delante de 3 réplicas del Gateway, mTLS hacia los servicios y el stack completo en Docker. La falla es sostenida, dura más que el periodo abierto del circuito, y el resto del sistema está sano. |
| **Respuesta** | El Gateway detecta cada petición fallida con un timeout de 3 s. Cada réplica abre su circuito tras 5 fallas consecutivas. Desde entonces responde `503` con `Retry-After` de inmediato, sin contactar a Analytics. Las rutas de otros servicios siguen funcionando. Cuando Analytics vuelve, cada circuito deja salir una petición de prueba (half-open) y se cierra si recibe respuesta. |
| **Medida de la respuesta** | En la comparación controlada (mismo timeout de 3 s, sin reintentos), frente a no usar el patrón: <ul><li>los intentos HTTP hacia Analytics bajan de **60 a 18 (−70 %)**;</li><li>la mediana de respuesta baja de **3,0 s a 33 ms**;</li><li>la carga termina en **9,4 s en lugar de 30,5 s**;</li><li>los 42 rechazos del circuito se resuelven con p95 de **46 ms** y `attempts: 0`;</li><li>las rutas de control responden **200 en el 100 %** de los sondeos;</li><li>el circuito abre a los **9,2 s** en las 3 réplicas;</li><li>el servicio vuelve a responder **9,1 s** después de reactivarlo. Sin el patrón tarda menos de 0,8 s: ese es el costo del periodo abierto.</li></ul> |

## 2. Patrón: Circuit Breaker

El Circuit Breaker envuelve cada llamada a un servicio remoto con un contador de fallas. Mientras el servicio responde, las peticiones pasan (closed). Cuando las fallas consecutivas llegan a un umbral, el circuito se abre: durante un tiempo, las peticiones a ese servicio fallan de inmediato en el propio Gateway, sin esperar un timeout y sin cargar al servicio caído (open). Al vencer ese tiempo, el circuito deja pasar una sola petición de prueba (half-open). Si la prueba recibe respuesta, el circuito se cierra; si falla, vuelve a abrirse.

En Espivota, el patrón resuelve un problema concreto. Sin él, cada petición a un servicio colgado ocupa una conexión y al cliente durante el timeout completo. Ese timeout es de 70 s, aunque en la práctica lo corta a los ~10 s el timeout de conexión de undici (ver hallazgos). Además, cada nueva petición vuelve a intentar contra un servicio que ya se sabe caído.

![Escenario C4: Circuit Breaker en el API Gateway (Prototipo 4)](./conf-4-circuit-breaker-p4.svg)

### Estados

| Estado | Qué hace el Gateway | Transiciones |
|---|---|---|
| **closed** | Reenvía las peticiones y cuenta las fallas consecutivas. Una respuesta de disponibilidad (< 500) reinicia el contador. | A **open** cuando la falla número 5 es consecutiva. |
| **open** | No contacta al servicio. Responde `503 service_unavailable` con `Retry-After` (los segundos que faltan del periodo abierto), en milisegundos. El log registra `attempts: 0` y `forwarded: false`. | A **half-open** con la primera petición que llega después de los 10 s del periodo abierto. |
| **half-open** | Esa petición es la única prueba, y sale sin reintentos. Las demás peticiones reciben `503` mientras la prueba está en curso. | A **closed** si la prueba recibe respuesta (< 500, o 500 y otros 5xx). A **open** si la prueba falla, y empieza otro periodo de 10 s. |

**Qué cuenta como falla.** Solo los problemas de disponibilidad:

- Falla: error de red, timeout, `502`, `503` o `504`.
- Éxito: cualquier respuesta < 500, porque el servicio respondió. Incluye `400`, `401`, `403`, `404` y `409`.
- Neutral: `500` y otros 5xx. Indican un error de lógica en una petición, no que el servicio esté caído, así que con el circuito cerrado no suman ni reinician el contador. En half-open, recibirlos sí cierra el circuito, porque prueban que el servicio responde.

Cada petición lógica cuenta una sola vez, después de sus reintentos.

**Concurrencia.** Node atiende las peticiones en un solo hilo, así que comprobar y marcar la prueba de half-open ocurre sin interrupciones y solo una petición la obtiene. Cada transición incrementa la generación del circuito. Si una petición lenta emitida en una generación anterior termina después de un cambio de estado, su resultado se ignora: no puede reabrir ni cerrar un circuito que ya cambió.

## 3. Tácticas

Las categorías son las de tácticas de disponibilidad de Bass, Clements y Kazman.

| Táctica | Cómo se aplica |
|---|---|
| **Detectar fallas: detección de excepciones (timeout)** | Cada intento GET tiene un timeout de 3 s (`AbortSignal.timeout`), que cubre también la lectura del cuerpo. Un servicio que se cuelga a mitad de la respuesta tampoco retiene la petición. Los errores de red y `502/503/504` se clasifican como fallas de disponibilidad. |
| **Recuperarse: reintento** | Solo para GET (idempotentes): hasta 2 reintentos con backoff exponencial (100 ms × 2ⁿ) y jitter. No se reintenta si el servicio envió `Retry-After`, si el circuito cambió de estado ni en la prueba de half-open. Las escrituras nunca se reintentan, para no duplicar votos, usuarios ni elecciones. |
| **Prevenir fallas: retirar del servicio** | Con el circuito abierto, el servicio queda fuera del enrutamiento durante 10 s: no recibe peticiones y tiene tiempo de recuperarse. |
| **Recuperarse: manejo de excepciones** | El rechazo es un error normalizado del Gateway (`503 service_unavailable` con mensaje genérico y `Retry-After`). No revela hosts, servicios ni la causa interna. |
| **Recuperarse: degradación elegante** | Solo se degradan las rutas del servicio que falla, con un `503` rápido en lugar de una espera. Los demás servicios siguen respondiendo, porque cada uno tiene su propio circuito. |
| **Reintroducción controlada** | Es un mecanismo del patrón, no una táctica de la lista: la prueba de half-open devuelve el servicio al enrutamiento con una sola petición, en lugar de enviarle de golpe toda la carga acumulada. |

## 4. Ubicación en el Gateway y relación con los demás servicios

- **Dónde.** En el reenvío del Gateway (`forward()` de `gateway/src/app.ts`), después de los controles de seguridad (catálogo de rutas, JWT, sesión vigente y rol) y antes de la llamada mTLS al servicio (`transport.ts`, sin cambios).
- **Por qué no altera 401 y 403.** Una petición sin token, con token inválido o sin el rol necesario se rechaza antes de llegar al circuito: ni cuenta como falla ni recibe `503`. Esto se verificó en vivo con el circuito abierto (sección 9).
- **Un circuito por servicio lógico.** Hay uno por cada servicio: `auth`, `identity`, `election`, `ballot`, `tally`, `analytics`, `notifications` e `interop`. La caída de Analytics no afecta al voto, a la autenticación ni a los resultados.
- **Estado por réplica, en memoria.** Cada una de `gateway-1..3` tiene sus propios circuitos y no los comparte. Cada réplica descubre la falla con sus propias 5 fallas, de modo que en el peor caso el servicio caído recibe 15 peticiones fallidas antes de que se abran los 3 circuitos. Compartir el estado, por ejemplo en Redis, añadiría una dependencia en la ruta de cada petición; se decidió no hacerlo en P4.
- **Componentes que no cambian.** Ni los servicios ni el WAF. La comprobación de sesión contra Identity (`session.ts`) sigue su propio camino y no pasa por el circuito.

| Archivo | Responsabilidad |
|---|---|
| `gateway/src/circuitBreaker.ts` (nuevo) | Máquina de estados, clasificación de fallas, timeout por intento, reintentos con backoff y registro de transiciones |
| `gateway/src/app.ts` | Usa el circuito en `forward()` si el patrón está activo, traduce el rechazo a `503` y añade `attempts` y `circuit` al log de acceso |
| `gateway/src/config.ts` | Variables `GATEWAY_CIRCUIT_BREAKER` y `GATEWAY_CB_*`, con validación |
| `gateway/test/circuitBreaker.test.ts` (nuevo) | 30 pruebas (unitarias y de integración con servicios simulados). La suite del Gateway pasa 132/132. |
| `docker-compose.yml` | Activa el patrón en las 3 réplicas (`on` por defecto) |

## 5. Configuración implementada

| Variable | Valor | Efecto |
|---|---|---|
| `GATEWAY_CIRCUIT_BREAKER` | `on` en el compose (`off` por defecto en el código) | Con `off`, el Gateway se comporta exactamente como en P3: un intento y el timeout global |
| `GATEWAY_CB_FAILURE_THRESHOLD` | 5 | Fallas consecutivas para abrir |
| `GATEWAY_CB_OPEN_MS` | 10 000 | Duración del periodo abierto |
| `GATEWAY_CB_READ_TIMEOUT_MS` | 3 000 | Timeout por intento de un GET, incluido el cuerpo |
| `GATEWAY_CB_READ_RETRIES` | 2 | Reintentos de un GET con el circuito cerrado |
| `GATEWAY_CB_BACKOFF_MS` | 100 | Base del backoff exponencial, más un jitter de hasta 100 ms |
| `GATEWAY_UPSTREAM_TIMEOUT_MS` | 70 000 (sin cambio) | Timeout de las escrituras, que nunca se reintentan |

**Registro.** El log incluye `circuit state changed` (servicio, estado anterior, estado nuevo y motivo) y `upstream retry` (intento y motivo). El log de acceso añade `attempts` (intentos HTTP reales) y `circuit` (estado al decidir). No se registran tokens ni credenciales.

## 6. Resultados comparativos (mediciones reales)

**Procedimiento:**

- Stack completo en Docker con 3 réplicas detrás del WAF.
- Falla: `docker compose pause analytics`.
- Carga: 60 peticiones `GET /api/analytics/summary` con concurrencia 6.
- Rutas de control (`/api/elections/open` y `/api/auth/me`) consultadas cada segundo.
- Cada respuesta se cruza con el log de la réplica que la atendió, mediante `X-Request-Id`.
- Dos series completas; se reporta la serie 2.

Con Analytics sano, las cuatro configuraciones respondieron 30/30 con `200`.

### Comparación principal: efecto aislado del circuito

Mismo timeout de 3 s por petición y sin reintentos. La única diferencia es el circuito.

| Medida | Sin patrón (`off-3s`) | Con circuito (`on-3s-noretry`) | Cambio |
|---|---|---|---|
| Códigos durante la falla | 504: 60 | 503: 42, 504: 18 | 42 respuestas pasan a ser rechazos rápidos |
| Mediana (p50) | 3 042 ms | 33 ms | −99 % |
| p95 | 3 128 ms | 3 107 ms | Sin cambio (ver nota) |
| Duración de la carga | 30,5 s | 9,4 s | −69 % |
| Peticiones que salieron a Analytics | 60 | 18 | −70 % |
| Intentos HTTP a Analytics | 60 | 18 | −70 % |
| Rechazos del circuito (503) | — | 42, todos con `attempts: 0` y `forwarded: false`; p50 25 ms, p95 46 ms | — |
| Apertura del circuito (por réplica) | — | 9,2 s · 9,2 s · 9,2 s | — |
| Rutas de control durante la falla | 100 % `200` | 100 % `200` | — |
| Primer `200` tras reactivar Analytics | ≤ 0,8 s | 9,1 s, con 34 `503` mientras tanto | Más lento (costo del patrón) |

**Nota sobre el p95.** El p95 no mejora porque el 30 % de las peticiones, las 5 a 7 de cada réplica antes de abrir, esperan el timeout completo. El patrón no ahorra esas primeras fallas: evita las siguientes.

Durante la falla, ninguna configuración devuelve respuestas correctas. El patrón no hace que la ruta funcione. Lo que cambia es cuánto se espera, cuánta carga recibe el servicio caído y cómo se recupera.

### Configuración completa frente a la actual (referencia)

| Medida | Sin patrón, timeout actual (`off-70s`) | Patrón completo (`on-full`: 3 s, 2 reintentos) |
|---|---|---|
| Códigos | 502: 54, 504: 6 | 503: 38, 504: 22 |
| p50 / p95 | 10 518 ms / 70 103 ms | 51 ms / 9 743 ms |
| Duración de la carga | 164,7 s | 32,2 s |
| Peticiones que salieron / intentos HTTP | 60 / 60 | 22 / 58 |
| Apertura del circuito (por réplica) | — | 28,8 s · 28,4 s · 19,2 s |
| Primer `200` tras reactivar | ≤ 0,6 s | 5,5 s, con 24 `503` mientras tanto |

Esta comparación mezcla tres efectos (timeout corto, reintentos y circuito). Por eso la principal es la anterior.

## 7. Ventajas, desventajas y limitaciones

**Ventajas**

- Falla rápido: con el circuito abierto, la respuesta tarda decenas de milisegundos en lugar de segundos. El cliente puede mostrar un error o reintentar según `Retry-After`.
- Protege al servicio caído: 70 % menos intentos en la comparación controlada, y ninguno mientras el circuito está abierto.
- Aísla la falla: un circuito por servicio, así que la caída de Analytics no afecta al voto ni a la autenticación. Las rutas de control se mantuvieron al 100 %.
- No cambia la seguridad: los 401 y 403 se deciden antes del circuito, y el rechazo no revela información interna.
- Es reversible: `GATEWAY_CIRCUIT_BREAKER=off` restaura el comportamiento de P3 sin redesplegar código.

**Desventajas (medidas)**

- **Recuperación más lenta.** Sin el patrón, la ruta vuelve en menos de 1 s. Con el patrón, cada réplica espera a que venza su periodo abierto y a que su prueba salga bien: entre 5,5 y 9,1 s, con 24 a 34 `503` durante ese tiempo.
- **Los reintentos encarecen una falla sostenida.** Con 2 reintentos, cada petición fallida con el circuito cerrado tarda ~9,5 s (3 × 3 s más el backoff). El circuito tarda 19–29 s en abrirse, frente a 9,2 s sin reintentos. Los intentos HTTP casi no bajan: 58 frente a 60. Los reintentos solo ayudan ante fallas breves, que esta demo no midió.
- **Estado por réplica.** Cada réplica abre en un momento distinto: en `on-full`, gateway-3 abrió casi 10 s antes que las otras. Mientras tanto, el cliente recibe `503` rápidos mezclados con `504` lentos, según la réplica que lo atienda.

**Limitaciones**

- Se midió una sola falla (servicio colgado con `pause`), una ruta y una carga de 60 peticiones. No se midió una falla breve ni un servicio detenido (`stop`), que rechaza la conexión de inmediato.
- Hubo dos repeticiones por configuración. Las diferencias entre series son pequeñas, pero no hay análisis estadístico. Los números absolutos dependen de la máquina (Docker Desktop en Windows).
- Las mediciones son de la topología anterior a D1, D2 y C2 (`bbc0dd5` sobre `c71ea1c`). Desde entonces, el patrón convive en `main` con el Cache-Aside (PR #51), `lb-gateway` y `lb-identity` (D1) y Consul (C2). Con el balanceador cambia el reparto entre réplicas, y las rutas cacheadas pueden responder desde Redis sin pasar por el circuito. La ruta medida no se cachea. La demo comparativa no se repitió sobre la topología integrada.
- Los parámetros son fijos por configuración, iguales para todos los servicios, y no se adaptan a la latencia de cada uno.

**Hallazgos de la medición**

- **El timeout efectivo sin el patrón no es de 70 s.** 54 de 60 peticiones fallaron con `502` a los ~10,5 s. El `Agent` de undici tiene un timeout de conexión por defecto de 10 s que incluye el handshake TLS, y con el servicio en pausa una conexión nueva se cuelga en ese handshake. Afecta a todos los servicios y no lo cambió este trabajo.
- **El WAF no reparte por igual entre las réplicas** (por ejemplo, 16, 26 y 18 peticiones). Además, resuelve `gateway` solo al arrancar, así que hay que reiniciarlo si se recrean las réplicas.

## 8. Evidencias reproducibles

| Evidencia | Ubicación |
|---|---|
| Procedimiento, resultados e interpretación | [`evidencias/c4-circuit-breaker/README.md`](./evidencias/c4-circuit-breaker/README.md) |
| Serie válida (resumen, datos crudos y logs de las 3 réplicas) | [`evidencias/c4-circuit-breaker/results/run2/`](./evidencias/c4-circuit-breaker/results/run2/) |
| Serie 1 (tiempos de recuperación no válidos; ver su `NOTA.md`) | [`evidencias/c4-circuit-breaker/results/run1/`](./evidencias/c4-circuit-breaker/results/run1/) |
| Pruebas automatizadas | `gateway/test/circuitBreaker.test.ts` (`cd gateway && node --test test/*.test.ts`) |
| 401/403 con el circuito abierto, en vivo | [`evidencias/seguridad/verify-p4-sessions-cb.py`](./evidencias/seguridad/verify-p4-sessions-cb.py), sección B; salida en `evidencias/seguridad/results/run3/09-p4-sessions-cb.txt` |

Para repetir la demostración comparativa, con el stack levantado, desde la raíz del repositorio (unos 11 minutos):

```bash
RESULTS_DIR="$PWD/docs/entregables/P4/evidencias/c4-circuit-breaker/results/runN" \
  bash docs/entregables/P4/evidencias/c4-circuit-breaker/run-all.sh
python docs/entregables/P4/evidencias/c4-circuit-breaker/summarize.py "$RESULTS_DIR" > "$RESULTS_DIR/RESUMEN.md"
```

Una sola corrida (por ejemplo, la comparación principal):

```bash
bash docs/entregables/P4/evidencias/c4-circuit-breaker/run-scenario.sh off-3s off 3000 3000 0
bash docs/entregables/P4/evidencias/c4-circuit-breaker/run-scenario.sh on-3s-noretry on 70000 3000 0
```

`run-all.sh` reactiva Analytics y restaura la configuración por defecto al terminar, también si algo falla.

## 9. Regresión de seguridad sobre la arquitectura disponible

Los cinco escenarios de seguridad del Prototipo 3 se volvieron a verificar con el Circuit Breaker activo. La topología disponible es la de `main` (`c71ea1c`) más este trabajo: Gateway e Identity con 3 réplicas, sidecars de ACL por réplica, `gw-peer-net` e interoperabilidad SOAP. La corrida válida es del 2026-12-14 (`run3`, commit `0f07aaf`). El detalle está en [`evidencias/seguridad/README.md`](./evidencias/seguridad/README.md).

| # | Escenario | Resultado |
|---|---|---|
| 1 | Secure Channel | 74 sondas TLS/mTLS correctas y 0 fallidas (nuevo script `verify-secure-channel.sh`), incluidas las réplicas, el canal entre réplicas y la interoperabilidad. El canal gRPC entre Identity y Ballot lo cubre el E2E de voto. |
| 2 | Reverse Proxy | 21/21 en el modo estático y 59/59 en vivo, con la CLI real. La revocación de sesión entre réplicas pasa 9/9: tras un logout, ninguna réplica acepta el token y el servicio no recibe la petición. |
| 3 | Network Segmentation | 228/228 |
| 4 | WAF | 25/25 |
| 5 | RBAC | 7/7 en vivo y 47 pruebas de Identity. Con el circuito de Analytics abierto en las 3 réplicas: sin token o con token inválido, `401`; votante en una ruta de administración, `403`. En los dos casos, `attempts: 0`. |

No se encontró ninguna regresión. Las fallas de las corridas previas se debieron al entorno Windows y a dos errores de los scripts nuevos; todas están clasificadas en el README de la evidencia.

**Lo que no se verificó.** Los componentes que todavía no están integrados en `main` ni en el compose:

- balanceadores (D1);
- Cache-Aside con Redis (D2, PR #51);
- PostgreSQL en espera (C1);
- Consul (C2);
- clúster de RabbitMQ (C3).

Tampoco la rama `feat/p4-replication`, publicada después de las corridas. Tras la integración final hay que repetir `run-all.sh` y extender la segmentación y el Secure Channel a esos nodos.

## 10. Propuesta de representación en las vistas

Las vistas generales de P4 las mantiene Cristhian con `docs/entregables/P4/build_views.py`, en la rama `feat/p4-doc`, que todavía no está en `main`. Esta propuesta no modifica esos archivos. Indica qué añadir en cada vista, con la notación que ya usan.

| Vista | Cambio propuesto |
|---|---|
| **Figura del escenario** (nueva) | `conf-4-circuit-breaker-p4.svg` y su `.html`, generadas con [`build_c4_diagram.py`](./build_c4_diagram.py). Siguen la tipografía, la paleta y el envoltorio de las figuras `sec-*-p3`. Contienen la máquina de estados UML (estado inicial, closed, open, half-open y transiciones *evento [guarda] / acción*), la clasificación de fallas, la configuración y la posición del circuito entre el paso 4 (rol por ruta) y el 5 (reenvío mTLS) de la cadena del escenario 2. |
| **C&C** | En el componente *API Gateway · Reverse proxy de aplicación · 3 réplicas*, añadir la etiqueta «Circuit Breaker por servicio (C4)». En los conectores del Gateway hacia los servicios, completar la propiedad del conector: «mTLS · timeout 3 s (GET) · circuit breaker». En *Patrones arquitectónicos*, añadir *Circuit Breaker*. |
| **Despliegue** | En los contenedores `gateway-1..3`, añadir una nota: «estado de los circuitos en memoria, independiente por réplica». En *Condiciones de validación y evidencias*, enlazar la evidencia de C4. |
| **Capas** | En la caja del Gateway (capa de comunicación), añadir una línea con el mismo estilo que la de «Aviso de invalidación de sesión a réplicas»: «Circuit Breaker por servicio: closed / open / half-open». |
| **Descomposición** | En el módulo `gateway/`, añadir el chip `circuitBreaker.ts (C4)` con el estilo «seguridad/soporte» que se elija para los módulos transversales. Con `app.ts` y `config.ts` basta una mención en el texto. |

Para regenerar la figura del escenario:

```bash
python docs/entregables/P4/build_c4_diagram.py
```

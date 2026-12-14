# C4 · Circuit Breaker en el Gateway: demo comparativa

Evidencia del escenario de confiabilidad 4 del Prototipo 4. Compara el comportamiento
del sistema **con y sin** el patrón ante la misma falla controlada de Analytics, con
mediciones reales del stack completo en Docker (commit `bbc0dd5`, rama
`feat/p4-circuit-breaker`).

## Procedimiento

| Paso | Qué se hace |
|---|---|
| Ruta | `GET /api/analytics/summary` (usuario autenticado), por el WAF en `https://localhost:8088` |
| Falla | `docker compose pause analytics`: el servicio queda colgado (no responde) |
| Carga | 60 peticiones, concurrencia 6, timeout del cliente 120 s (mayor que los 70 s del Gateway). Número fijo de peticiones, no duración fija, para que la referencia lenta complete la misma carga |
| Credencial | `votante1`, un solo token por corrida |
| Réplicas | `gateway-1..3` detrás del WAF en todas las corridas |
| Rutas de control | `GET /api/elections/open` y `GET /api/auth/me`, una vez por segundo durante la falla |
| Recuperación | `docker compose unpause analytics` y sondeo de la ruta cada 0,25 s durante 30 s; tiempos medidos desde el `unpause` |
| Evidencia por petición | `X-Request-Id` de cada respuesta cruzado con la línea de acceso de la réplica que la atendió: `attempts`, `forwarded`, `circuit` |

Cuatro corridas con la misma carga:

| Corrida | `GATEWAY_CIRCUIT_BREAKER` | Timeout de un GET | Reintentos | Propósito |
|---|---|---|---|---|
| `off-70s` | `off` | 70 s (`GATEWAY_UPSTREAM_TIMEOUT_MS`, el actual) | 0 | Referencia real sin el patrón |
| `on-full` | `on` | 3 s por intento | 2 | Configuración completa del patrón |
| `off-3s` | `off` | 3 s | 0 | Control: mismo timeout, sin circuito |
| `on-3s-noretry` | `on` | 3 s | 0 | Control: aísla el efecto del circuito |

Comparar `off-3s` con `on-3s-noretry` evita atribuir al Circuit Breaker una mejora que
en realidad viene del timeout más corto o de los reintentos. **Esa es la comparación
principal para la documentación**; las otras dos muestran la configuración real y sus
desventajas (recuperación más lenta y más intentos por los reintentos ante una falla
sostenida).

Las credenciales que usan los scripts (`votante1` / `prueba123`, MFA `123456`) son las
del seed público de desarrollo, las mismas de `docs/demo/e2e_vote.py`; los resultados no
guardan tokens.

### Cómo repetirlo

Con el stack levantado (`docker compose up -d --build`), desde la raíz del repositorio:

```bash
RESULTS_DIR="$PWD/docs/entregables/P4/evidencias/c4-circuit-breaker/results/runN" \
  bash docs/entregables/P4/evidencias/c4-circuit-breaker/run-all.sh
python docs/entregables/P4/evidencias/c4-circuit-breaker/summarize.py <RESULTS_DIR> > <RESULTS_DIR>/RESUMEN.md
```

Tarda unos 11 minutos. `run-all.sh` reactiva Analytics y restaura la configuración por
defecto al terminar, también si algo falla; si la restauración no queda sana, termina
con error. Una sola corrida: `bash run-scenario.sh <etiqueta> <on|off> [upstream_ms] [read_ms] [reintentos]`.

| Archivo | Uso |
|---|---|
| `run-all.sh` | Las 4 corridas y la restauración |
| `run-scenario.sh` | Una corrida: configura, mide sano, pausa, mide, reactiva, mide recuperación, analiza |
| `reconfigure-gateways.sh` | Recrea las réplicas con otra configuración, sus sidecars de ACL y reinicia el WAF |
| `measure.py` · `recovery.py` | Cliente de carga y sondeo de recuperación (solo biblioteca estándar) |
| `analyze_logs.py` · `summarize.py` | Cruce con los logs de las réplicas y tabla comparativa |
| `results/run2/` | Serie de referencia (`RESUMEN.md`, datos crudos, logs de las 3 réplicas) |
| `results/run1/` | Primera repetición; ver su `NOTA.md` (sus tiempos de recuperación no son válidos) |

## Resultados (serie 2; la serie 1 se indica entre corchetes)

Con Analytics sano, las cuatro configuraciones respondieron 30/30 con `200`.

Durante la falla (Analytics en pausa), **ninguna configuración devuelve respuestas
correctas**: todas responden errores. El patrón no hace que la ruta funcione; cambia
cuánto se tarda en responder, cuánta carga recibe el servicio caído y cómo se recupera.

| Corrida | Códigos | p50 | p95 | Duración de la carga | Peticiones que salieron a Analytics | Intentos HTTP a Analytics |
|---|---|---|---|---|---|---|
| `off-70s` | 502: 54, 504: 6 [igual] | 10 518 ms [10 485] | 70 103 ms [70 163] | 164,7 s [164,7] | 60 [60] | 60 [60] |
| `on-full` | 503: 38, 504: 22 [39 / 21] | 51 ms [54] | 9 743 ms [9 538] | 32,2 s [31,5] | 22 [21] | 58 [57] |
| `off-3s` | 504: 60 [igual] | 3 042 ms [3 043] | 3 128 ms [3 140] | 30,5 s [30,6] | 60 [60] | 60 [60] |
| `on-3s-noretry` | 503: 42, 504: 18 [igual] | 33 ms [72] | 3 107 ms [3 151] | 9,4 s [9,8] | 18 [18] | 18 [18] |

**Rechazos del circuito.** Todos los `503` de las corridas con el patrón (38 y 42) tienen
en el log `attempts: 0`, `forwarded: false` y `circuit: open` (o `half-open` con la
prueba ocupada): no contactaron Analytics. Su latencia: p50 40 ms y p95 75 ms (`on-full`),
p50 25 ms y p95 46 ms (`on-3s-noretry`).

**Apertura de los circuitos** (segundos desde la primera petición de la carga):

| Corrida | gateway-1 | gateway-2 | gateway-3 |
|---|---|---|---|
| `on-full` | 28,8 [28,5] | 28,4 [28,4] | 19,2 [19,0] |
| `on-3s-noretry` | 9,2 [6,2] | 9,2 [9,3] | 9,2 [9,4] |

**Transiciones observadas.** Con el patrón, cada réplica recorrió closed → open y, tras
el `unpause`, open → half-open → closed. En `on-full` (serie 2), gateway-3 además pasó por
half-open → open (`probe failed`) a los 32,2 s, porque Analytics seguía en pausa: su
prueba no tuvo reintentos y el circuito se reabrió por otros 10 s. Detalle en
`results/run2/RESUMEN.md`.

**Recuperación** (segundos desde el `unpause`, serie 2):

| Corrida | Primer 200 | Estable desde | Cierre del circuito por réplica | 503 durante la recuperación |
|---|---|---|---|---|
| `off-70s` | ≤ 0,6 (el primer sondeo ya dio 200) | ≤ 0,6 | no aplica | 0 |
| `on-full` | 5,5 | 8,7 | 5,6 · 6,6 · 9,3 | 24 |
| `off-3s` | ≤ 0,8 | ≤ 0,8 | no aplica | 0 |
| `on-3s-noretry` | 9,1 | 9,1 | 9,4 · 9,7 · 9,1 | 34 |

**Rutas no afectadas.** En las 8 corridas con falla, `/api/elections/open` y
`/api/auth/me` respondieron `200` en el 100 % de los sondeos (hasta 151 por ruta), con
p95 entre 51 y 160 ms. Ni la referencia sin el patrón, con peticiones colgadas, degradó
las otras rutas.

## Interpretación

1. **Efecto aislado del circuito** (`off-3s` frente a `on-3s-noretry`, mismo timeout,
   sin reintentos): los intentos hacia Analytics bajan de 60 a 18 (−70 %), la carga
   termina en 9,4 s en lugar de 30,5 s y la mediana pasa de 3,0 s a 33 ms. El p95 apenas
   cambia (3,1 s en los dos): el 30 % de las peticiones (las 5–7 por réplica antes de
   abrir) siguen esperando el timeout completo.
2. **Configuración completa frente a la actual** (`off-70s` frente a `on-full`): la carga
   termina en 32,2 s en lugar de 164,7 s, el p50 pasa de 10,5 s a 51 ms y el p95 de
   70,1 s a 9,7 s; solo 22 de 60 peticiones salen hacia Analytics. Pero **los intentos
   HTTP no bajan** (58 frente a 60): antes de abrir, cada petición fallida hace 3 intentos.
   Esa mejora mezcla tres efectos (timeout corto, reintentos y circuito); el punto 1 es
   el que mide solo el circuito.
3. **Costo de los reintentos.** Con 2 reintentos, cada petición fallida con el circuito
   cerrado tarda unos 9,5 s (3 × 3 s más el backoff) y el circuito tarda 19–29 s en
   abrirse; sin reintentos, 9,2 s. Ante una falla dura, los reintentos solo retrasan la
   apertura; ayudan ante fallas breves (un intento perdido), que esta demo no mide.
4. **Costo en la recuperación.** Sin el patrón, la ruta vuelve en menos de 1 s. Con el
   patrón, cada réplica espera a que venza su periodo abierto (10 s) y a que su prueba
   salga bien: 5,5–9,1 s hasta el primer 200, con 24–34 respuestas `503` mientras tanto.
5. **Estado por réplica.** Cada réplica abrió su circuito con sus propias 5 fallas y en
   distinto momento (gateway-3 casi 10 s antes en `on-full`). Mientras unas réplicas lo
   tienen abierto y otras no, el cliente recibe `503` rápidos mezclados con `504` lentos.

## Hallazgos

- **El timeout real sin el patrón no es de 70 s.** De 60 peticiones, 54 fallaron con `502`
  a los ~10,5 s y solo 6 con `504` a los ~70 s. El log del Gateway registra `fetch
  failed` en las 54. El `Agent` de undici (`gateway/src/transport.ts`) tiene un timeout
  de conexión por defecto de 10 s (`node_modules/undici/lib/core/connect.js:86`,
  `timeout == null ? 10e3`), que incluye el handshake TLS: con Analytics en pausa, una
  conexión nueva se cuelga en el handshake. Solo las peticiones que reutilizaron una
  conexión keep-alive esperaron los 70 s. Afecta a todos los servicios, no solo a
  Analytics, y no lo cambió este trabajo.
- **El WAF no reparte por igual entre las réplicas** (p. ej. 16/26/18 peticiones). nginx
  resuelve el alias `gateway` al arrancar y, probablemente, cada proceso *worker* lleva
  su propio round-robin. Por la misma razón, **al recrear las réplicas hay que reiniciar
  el WAF**: si no, sigue enviando a las IP antiguas (`reconfigure-gateways.sh` lo hace).

## Problemas encontrados durante la medición

- **Restauración incompleta en la serie 1.** Al recrear `gateway-3`, su sidecar de ACL
  murió y Compose falló al detenerlo («container is not running»), dejando las 3 réplicas
  sin arrancar (la API respondía `504` en el WAF). Se restauraron a mano y se corrigió con
  `reconfigure-gateways.sh` (retira los sidecars, recrea las réplicas, vuelve a crear los
  sidecars, verifica `-P INPUT DROP` y reinicia el WAF). La serie 2 lo usó sin errores.
- **Tiempos de recuperación de la serie 1 mal referenciados.** Se medían desde el inicio
  del sondeo (unos 3 s después del `unpause`), no desde el `unpause`. Corregido en
  `recovery.py`; la serie 2 es la válida. Detalle en `results/run1/NOTA.md`.

## Limitaciones

- Una sola falla (servicio colgado con `pause`), una sola ruta y una carga de 60
  peticiones. No se midió una falla breve, donde los reintentos sí aportan.
- El patrón aún no está integrado con el PR #51 (Cache-Aside), ni con el balanceador
  (D1) o Consul (C2); la ruta usada no está en la caché del PR #51.
- Dos repeticiones por configuración; las diferencias entre series son pequeñas, pero no
  hay análisis estadístico.
- Docker Desktop en Windows; los números absolutos dependen de la máquina.

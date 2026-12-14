# Escenario C2: Service Discovery con Consul

**Responsable:** Fabián Espitia · **Componentes:** `consul/`, `lb/`, `gateway/src/clientAccess.ts`, `docker-compose.yml` · **Rama:** `feat/p4-service-discovery`

**Atributo de calidad:** confiabilidad (disponibilidad ante la falla de una réplica).

Este documento está preparado para trasladarse a la sección de confiabilidad de `p4_2c.md`, con el mismo formato que el escenario C4.

## 1. Escenario de calidad

| Parte | Descripción |
|---|---|
| **Fuente** | Una falla interna en una de las tres réplicas del API Gateway, mientras clientes web, móvil o CLI siguen llamando a la API a través del WAF. |
| **Estímulo** | La réplica `gateway-2` deja de atender. Hay dos variantes: **caída** (`docker compose stop gateway-2`: el proceso termina) y **colgada** (`docker compose pause gateway-2`: el proceso sigue, pero no responde). |
| **Artefacto** | El catálogo de instancias (Consul), el balanceador `lb-gateway` y su lista de destinos. Lo mismo aplica a `lb-identity` delante de `identity-1..3`. |
| **Entorno** | Operación normal del Prototipo 4: stack completo en Docker, con 4 clientes concurrentes en bucle contra `GET /healthz` por el WAF (≈ 60 peticiones/s). Las otras dos réplicas están sanas. |
| **Respuesta** | Consul detecta la falla con su health check HTTPS y marca la instancia como `critical`. consul-template la quita del upstream del balanceador y nginx recarga sin cortar conexiones. Desde ese momento, el tráfico se reparte solo entre las réplicas sanas. Cuando la réplica vuelve, Consul la ve sana y el balanceador la reincorpora sin intervención manual. |
| **Medida de la respuesta** | <ul><li>**Caída:** detección en **3,6 s**, fuera del upstream a los **3,7 s**. Hubo **0 errores en 2 222 peticiones**: las conexiones que alcanzaron la réplica caída antes de la detección (9) se reintentaron en otra réplica. Latencia máxima: 1,0 s.</li><li>**Colgada:** detección en **6,3 s**, fuera del upstream a los **6,4 s**. Hubo **4 errores (504) en 1 802 peticiones (0,22 %)**, todos de peticiones que ya estaban en curso en la réplica antes de la detección.</li><li>**Reincorporación:** la réplica vuelve al upstream entre **1,9 y 2,8 s** después de recuperarse.</li><li>Sin la réplica, sus conexiones se reparten entre las otras dos (546/556), y al volver el reparto es otra vez parejo (161/166/168).</li></ul> |

## 2. Patrón: Service Discovery

Los clientes no tienen fija la lista de instancias de un servicio. Cada instancia se **registra** en un registro de servicios (Consul) al arrancar. El registro **vigila su salud** con health checks, y los consumidores, en este caso los balanceadores, **consultan el registro** y solo usan las instancias sanas. Es la variante de *server-side discovery*: el cliente sigue llamando a un nombre fijo (`gateway`, `identity`), y quien consulta el registro es el balanceador.

```
 gateway-N-reg ── PUT /v1/agent/service/register (mTLS) ──▶ ┌────────┐
 (sidecar en la red de gateway-N)                           │ Consul │ 10.89.75.2
 gateway-N ◀──── health check HTTPS GET /healthz, 2 s ───── └────────┘
                                                               │ watch "gateway|passing"
 WAF / Platform ──▶ lb-gateway (nginx L4, least_conn) ◀────────┘ consul-template
                        └──▶ solo réplicas en passing           (render + SIGHUP)
```

### Componentes

| Componente | Archivo | Responsabilidad |
|---|---|---|
| Servidor Consul | `consul/consul.hcl` | Registro de servicios con un solo nodo servidor. Solo expone la API HTTPS 8501 con TLS mutuo; HTTP, DNS y gRPC están apagados. Ejecuta los checks con su certificado (`enable_agent_tls_for_checks`). |
| Sidecar de registro | `consul/registrar/` | Un `<réplica>-reg` por réplica, en el espacio de red de la réplica (como los `*-fw`). Registra la IP de la réplica en la red de su balanceador, junto con el check. Si Consul pierde el registro, lo repone; al detenerse, da de baja la réplica. No cambia el código de los servicios. |
| Health check | definido por el sidecar, ejecutado por Consul | `HTTPS GET /healthz` (Gateway) o `/health` (Identity) con mTLS. Intervalo de 2 s, timeout de 1 s, `critical` tras 2 fallos y baja automática tras 1 min en `critical`. |
| Balanceadores | `lb/` (`lb-gateway`, `lb-identity`) | nginx `stream` (TCP) con `least_conn`. No abre el TLS: el mTLS sigue siendo de extremo a extremo entre el cliente y la réplica. consul-template vigila `service "<x>\|passing"`, reescribe el upstream y envía SIGHUP a nginx. Si no queda ninguna instancia sana, el upstream rechaza la conexión al instante. |
| Gateway | `gateway/src/clientAccess.ts`, `server.ts` | Acepta el certificado `consul`, pero solo para `GET /healthz`; cualquier otra ruta responde 404. Pruebas: `gateway/test/clientAccess.test.ts`. |

## 3. Tácticas

Las categorías son las de tácticas de disponibilidad de Bass, Clements y Kazman.

| Táctica | Cómo se aplica |
|---|---|
| **Detectar fallas: ping/echo (health check)** | Consul hace a cada réplica una petición HTTPS real cada 2 s, con el mismo mTLS que exige el servicio. Detecta tanto un proceso caído (conexión rechazada) como uno colgado (timeout). |
| **Detectar fallas: monitor** | Consul es un componente aparte que vigila a las réplicas y publica su estado. Los balanceadores reaccionan a ese estado, no a sus propios errores. |
| **Recuperarse: retirar del servicio** | Una réplica en `critical` sale del upstream automáticamente, sin que nadie edite la configuración. |
| **Recuperarse: redundancia activa** | Las 3 réplicas atienden a la vez. Al retirar una, las otras dos absorben su tráfico sin tiempo de conmutación. |
| **Recuperarse: reintento** | Durante la ventana de detección, si una réplica no acepta la conexión, nginx la reintenta en otra réplica (`proxy_next_upstream`, conexión de 1 s). Así, ninguna petición se perdió con la réplica caída. |
| **Reintroducción** | Cuando la réplica vuelve y pasa el check, se reincorpora sola. El sidecar se vuelve a registrar si la réplica se recreó. |

## 4. Decisiones de diseño

- **Auto-registro con un sidecar, no en el código.** El Gateway (Node) e Identity (Python) no cambian, y el sidecar vive y muere con su réplica (`network_mode: service:<réplica>`). Quien decide la salud es Consul, no el sidecar: el sidecar no puede marcar como sana a una réplica colgada.
- **Balanceo de capa 4.** Se reenvía el TCP sin terminar TLS. Así no hace falta que el balanceador tenga una identidad de cliente nueva ante el Gateway, y el Gateway sigue viendo el certificado del WAF o de Platform. El nombre que verifica el cliente sigue siendo `gateway` o `identity`, que está en el SAN de cada réplica.
- **Registro por IP.** El sidecar registra la IP de la réplica en la red de su balanceador (`lb-gw-net` y `lbid-identity-net`), no su nombre. Si se registrara el nombre, nginx fallaría al recargar si el nombre de una réplica detenida dejara de resolver.
- **Los alias pasan a los balanceadores.** `gateway` y `identity` ahora resuelven a `lb-gateway` y `lb-identity`, así que los clientes (WAF, Platform, Gateway) no cambian su URL. Las réplicas ya no comparten red con sus clientes.
- **Ventaja secundaria.** Antes, el WAF resolvía `gateway` una sola vez al arrancar y repartía de forma desigual (hallazgo del escenario C4). Ahora resuelve un balanceador estable, y el reparto medido es parejo: 170/156/166.

## 5. Segmentación (los escenarios de seguridad siguen en pie)

| Red | Quién | ACL |
|---|---|---|
| `waf-lb-net` 10.89.70 | WAF → `lb-gateway` | `lb-gateway-fw`: tcp/8088 desde 10.89.70 y 10.89.22 (Platform) |
| `lb-gw-net` 10.89.71 | `lb-gateway` → `gateway-N` | `gateway-N-fw`: tcp/8088 desde 10.89.71, 10.89.79 (pares) y 10.89.75.2/32 (Consul) |
| `gw-lbid-net` 10.89.72 | `gateway-N` → `lb-identity` | `lb-identity-fw`: tcp/8000 desde 10.89.72 |
| `lbid-identity-net` 10.89.73 | `lb-identity` → `identity-N` | `identity-N-fw`: tcp/8000 desde 10.89.73, 10.89.78 (interop) y 10.89.75.2/32 |
| `discovery-net` 10.89.75 | Consul, LB, réplicas | `consul-fw`: tcp/8501 desde 10.89.75. Consul tiene la IP fija .2 y las IP dinámicas salen de .128/25 |

`waf-api-net` (10.89.21) y `gw-identity-net` (10.89.30) dejaron de usarse. `docs/p3-network-segmentation/verify-segmentation.sh` se amplió con las comprobaciones nuevas y pasa **301/301**. Entre ellas:

- el WAF y Platform ya no ven las réplicas, solo `lb-gateway`;
- las réplicas no se alcanzan entre sí por `discovery-net`;
- un LB comprometido no llega a bases de datos ni a otros servicios;
- el certificado de Consul recibe 404 fuera de `/healthz`;
- nmap desde el borde sigue viendo solo el WAF.

El E2E de voto (`docs/demo/e2e_vote.py`) pasa completo por los dos balanceadores.

## 6. Resultados (mediciones reales, 2026-12-14)

Procedimiento: `scenario.py`. 4 clientes en bucle por el WAF. Se inyecta la falla en `gateway-2`, se sondea Consul y el upstream cada 0,2 s, se mantiene la falla 15 s y luego se recupera. Cada conexión se cruza con el log de `lb-gateway`, que registra a qué réplica fue.

### Tiempos

| Medida | Caída (`stop`) | Colgada (`pause`) |
|---|---|---|
| Falla → Consul marca `critical` | 3,60 s | 6,33 s |
| Falla → fuera del upstream de `lb-gateway` | 3,67 s | 6,40 s |
| Recuperación → `passing` | 2,70 s | 1,79 s |
| Recuperación → de vuelta en el upstream | 2,77 s | 1,86 s |

consul-template tarda unos **70 ms** desde el cambio en Consul hasta la recarga de nginx. Casi todo el tiempo es la detección: 2 checks fallidos con intervalo de 2 s, y en la variante colgada, además, 1 s de timeout por check.

### Efecto en los clientes por fase

| Fase | Caída: peticiones / errores / p95 / máx | Colgada: peticiones / errores / p95 / máx |
|---|---|---|
| 1. Antes de la falla | 489 / 0 / 19 ms / 59 ms | 488 / 0 / 21 ms / 55 ms |
| 2. Falla → fuera del upstream | 152 / **0** / 20 ms / 1 018 ms | 51 / **4 (504)** / 10 015 ms / 10 021 ms |
| 3. Sin la réplica | 1 090 / 0 / 19 ms / 64 ms | 770 / 0 / 20 ms / 48 ms |
| 4. Réplica de vuelta | 491 / 0 / 20 ms / 49 ms | 493 / 0 / 19 ms / 33 ms |
| **Total** | **2 222 / 0** | **1 802 / 4 (0,22 %)** |

### Reparto de conexiones (log de `lb-gateway`, variante caída)

| Fase | gateway-1 | gateway-2 | gateway-3 |
|---|---|---|---|
| Antes | 170 | 156 | 166 |
| Ventana de detección | 71 | 9 (+7 intentos reintentados en otra réplica) | 73 |
| Sin la réplica | 546 | 0 (+2 intentos reintentados) | 556 |
| De vuelta | 161 | 166 | 168 |

**Interpretación.**

- Con la réplica **caída**, su IP deja de aceptar conexiones. nginx lo nota al conectar y reintenta en otra réplica, así que el cliente solo paga hasta 1 s de latencia (el `proxy_connect_timeout`) en 9 peticiones, sin errores. Consul retira la réplica a los 3,7 s, y desde ahí ni siquiera hay reintentos.
- Con la réplica **colgada**, el kernel sigue aceptando la conexión TCP, así que nginx no puede saber que la réplica falla. Las peticiones que ya estaban en la réplica esperan hasta el timeout del WAF (10 s, 504). El health check sí lo detecta, porque usa timeout, y a partir de los 6,4 s no llega ninguna petición nueva.
- Esto muestra el valor del patrón: el balanceador solo, con sus chequeos pasivos, no habría retirado una réplica colgada. Consul sí.

## 7. Ventajas, desventajas y limitaciones

**Ventajas**

- Las réplicas fallidas salen del tráfico solas en segundos y vuelven solas, sin editar configuración ni reiniciar balanceadores.
- Agregar una réplica es declarar `gateway-4` y su `gateway-4-reg`; los balanceadores la incorporan cuando pasa el check.
- Detecta procesos colgados, no solo caídos.
- Los clientes no cambian su URL y el mTLS sigue siendo de extremo a extremo.

**Desventajas y limitaciones**

- **Consul es un solo nodo.** Si cae, los balanceadores siguen funcionando con la última lista conocida: consul-template conserva el archivo y reintenta. Se comprobó: al recrear Consul, las 6 instancias volvieron a quedar registradas y en `passing`. Lo que se pierde mientras Consul está caído es la reacción a nuevas fallas. En producción irían 3 o 5 servidores con Raft.
- **Ventana de detección.** Hasta ~4 s si la réplica cae y ~6,5 s si se cuelga. Se puede bajar con un intervalo menor, a cambio de más tráfico de checks y más riesgo de falsos positivos.
- **Peticiones en curso en una réplica colgada.** El patrón no las salva (4 × 504 en la demo). Mitigarlo requiere timeouts más cortos en el borde, o reintentos de lecturas, que el Circuit Breaker (C4) aplica entre Gateway y servicios, no entre WAF y Gateway.
- **Sin ACL de Consul.** Un cliente con un certificado de la CA local que esté en `discovery-net` podría dar de baja instancias. Siguiente paso: ACL con un token por sidecar (`service:write` solo para su servicio) y tokens de solo lectura para los LB.
- `interop-adapter` sigue llegando a Identity por DNS round-robin (`interop-net`), sin pasar por `lb-identity`.
- Una sola máquina (Docker Desktop en macOS) y una corrida por variante.

## 8. Evidencias reproducibles

| Evidencia | Ubicación |
|---|---|
| Catálogo y upstream actuales | `bash docs/entregables/P4/evidencias/c2-service-discovery/catalog.sh` |
| Demo de falla (caída y colgada) | [`evidencias/c2-service-discovery/`](./evidencias/c2-service-discovery/): `results/run1-stop/`, `results/run1-pause/` (`result.json`, `timeline.txt`, log de `lb-gateway`) |
| Segmentación con la topología nueva | `evidencias/c2-service-discovery/results/verify-segmentation.txt` (301/301) |
| Pruebas del Gateway | `gateway/test/clientAccess.test.ts` |
| UI de Consul (solo desarrollo) | `docker compose -f docker-compose.yml -f docker-compose.consul-ui.yml up -d` → http://127.0.0.1:8500/ui |

```bash
docker compose up -d --build
python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py             # caída
FAULT=pause python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py # colgada
```

## 9. Relación con los demás escenarios

- **D1 Load Balancer.** Este trabajo crea `lb-gateway` y `lb-identity` (nginx `least_conn`), porque son los consumidores del catálogo. Las pruebas de carga k6 con 1, 2 y 3 réplicas siguen siendo parte de D1.
- **C4 Circuit Breaker.** Es complementario: C4 protege al Gateway de un *servicio* que falla, y C2 protege a los clientes de una *réplica* que falla.
- **Vistas.**
  - **C&C:** añadir Consul (registro) y los LB, con los conectores «registro (HTTPS mTLS)», «health check (HTTPS mTLS)» y «watch del catálogo».
  - **Despliegue:** añadir los contenedores `consul`, `lb-*`, `*-reg` y las redes 10.89.70–75.
  - **Descomposición:** añadir las carpetas `consul/` y `lb/`.

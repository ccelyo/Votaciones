# Prototipo 4 — espivota · Plan de implementación y reparto

## Contexto

El enunciado *Prototype 4 — Quality Attributes, Part 2* pide rediseñar la arquitectura de P3 y entregar el prototipo final:

| Requisito | Patrón exigido |
|---|---|
| Desempeño/escalabilidad 1 | **Load Balancer** + pruebas de desempeño |
| Desempeño/escalabilidad 2 | Patrón elegido por el equipo |
| Confiabilidad 1 | **Replication (Hot/Warm/Cold Spare)** |
| Confiabilidad 2 | **Service Discovery** |
| Confiabilidad 3 | **Cluster** |
| Confiabilidad 4 | Patrón elegido por el equipo |
| Interoperabilidad | Escenario + tácticas + patrones |
| Seguridad | Los 5 escenarios de P3 deben seguir funcionando tras el rediseño |

Entregable: `p4_2c.md` → `p4_2c.pdf` (MiCampus), con las vistas C&C, despliegue, capas y descomposición, y para cada atributo: escenarios, tácticas, patrones y, en desempeño, el análisis de las pruebas. **Fecha límite: lunes 14 de diciembre de 2026. Presentación: martes 15 de diciembre.** Hoy es 2 de diciembre, así que quedan 12 días.

Punto de partida (P3): WAF (nginx + ModSecurity) → Platform/Gateway → 8 servicios; mTLS en todas partes; 23 redes, una por relación; sidecars `*-fw` con `network_mode: service:<x>`; certificados generados por `security/dev-certs/main.go`. El lab 6 encontró que el cuello de botella es **Identity**, con la rodilla en unos 50 VUs. El lab 7 dejó un balanceador nginx en `scaling-patterns/`.

## Decisiones de diseño (las propongo yo; el equipo las ratifica en el kickoff)

| Escenario | Patrón | Dónde |
|---|---|---|
| D1 | **Load Balancer** (nginx, `least_conn`) | `lb-gateway` delante de `gateway-1..3` y `lb-identity` delante de `identity-1..3` (Identity es el cuello de botella medido) |
| D2 | **Cache-Aside** (Redis) | Lecturas calientes: `GET /api/elections/open` y resultados publicados; Redis también guarda el límite de tasa compartido entre réplicas del Gateway |
| C1 | **Replication: Warm Spare** | PostgreSQL de Auth/Census: primario + réplica en *streaming replication*; *failover* por promoción con `pg_ctl promote`/script |
| C2 | **Service Discovery** (Consul) | Los servicios se registran con su *health check*; `consul-template` regenera los `upstream` de los LB; el Gateway resuelve sus destinos por Consul |
| C3 | **Cluster** | RabbitMQ con 3 nodos y *quorum queues* (hoy el broker es un punto único de falla) |
| C4 | **Circuit Breaker** (+ timeout y reintento con *backoff*) | En el Gateway, por servicio de destino: falla rápido con `503` y se recupera en *half-open* |
| Interop. | **Adapter / Anti-Corruption Layer** | Servicio `interop-adapter` que importa el padrón desde un registro externo simulado en SOAP/XML y lo traduce al REST/JSON de Identity, con un contrato publicado (OpenAPI 3.1 / WSDL) |

### Restricciones técnicas que afectan a todos

1. **Réplicas con nombre propio.** Las réplicas se declaran como `gateway-1..3` e `identity-1..3` con anclas YAML (`x-gateway: &gateway`), no con `deploy.replicas`. El motivo: cada sidecar `*-fw` se ata a un solo contenedor mediante `network_mode: service:X`.
2. **Certificados.** `security/dev-certs/main.go` (lista `services`, línea 25) debe emitir SAN para el nombre lógico y para cada réplica (`gateway`, `gateway-1`…), y certificados para los componentes nuevos (`lb-*`, `consul`, `redis`, `rabbitmq-1..3`, `postgres-replica`, `interop-adapter`).
3. **Estado compartido.** El Gateway mueve los contadores de tasa a Redis y usa Cache-Aside para las lecturas declaradas en `gateway/src/routes.ts`. Redis corre con TLS mutuo en `cache-net`; el consumidor durable de `election.*` y `tally.completed` versiona las claves. La caché de sesión sigue local, porque su TTL es de 5 s y ya se documentó.
4. **Llaves compartidas.** Todas las réplicas de Identity deben firmar con la misma llave: el volumen `identity-keys` lo genera una sola vez un *init* y las réplicas lo montan en solo lectura.
5. **Segmentación.** Cada componente nuevo lleva su red interna `10.89.N.0/24` y su regla `FW_ALLOW`. El WAF sigue siendo la única entrada publicada. Consul UI y RabbitMQ UI solo se publican en `127.0.0.1` mediante un *override*.

## Reparto

| Integrante | Tarea | Carga |
|---|---|---|
| **Cristhian** | Integración: plantilla de réplicas en `docker-compose.yml`, SAN en `dev-certs`, convención de redes y FW. **Interoperabilidad** (`interop-adapter` + mock SOAP del registro externo). Ensamblado de `p4_2c.md` y PDF | Alta |
| **Andrés** | **D1 Load Balancer**: `lb-gateway` y `lb-identity` (nginx + mTLS al *upstream*), WAF → `lb-gateway`. **Pruebas k6** con 1, 2 y 3 réplicas (reutiliza `performance-tests/` y `docs/lab6-performance/`) y análisis de resultados | Alta |
| **Camilo** | **D2 Cache-Aside**: contenedor Redis (TLS, red propia), caché en el Gateway o en Election para las rutas de lectura, invalidación con `election.*` y `tally.completed`, y el límite de tasa de `rateLimit.ts` movido a Redis. k6 antes y después | Media-alta |
| **Julián** | **C1 Replication (Warm Spare)**: `postgres-replica` con *streaming replication* para Auth/Census, script de *failover* y cambio de `DATABASE_URL`, demo «cae el primario → se promueve la réplica → login sigue funcionando» | Media |
| **Fabián** | **C2 Service Discovery**: Consul (servidor y registro de cada servicio con su *health check* HTTPS), `consul-template` que alimenta los `upstream` de Andrés, demo «muere `gateway-2` → sale del catálogo → el LB deja de enviarle tráfico» | Media-alta |
| **Sebastián** | **C3 Cluster**: RabbitMQ con 3 nodos (`rabbitmq-1..3`, *erlang cookie*, `cluster_formation`), *quorum queues* en `rabbitmq/definitions.json`, clientes con varias URLs AMQP, demo «se cae un nodo y los eventos `votes.cast` no se pierden» | Media |
| **Kevin** | **C4 Circuit Breaker** en el Gateway (`gateway/src/transport.ts` y `app.ts`: estados *closed/open/half-open*, timeout, reintento solo para GET), pruebas unitarias. Además, **regresión de seguridad**: volver a correr los 5 escenarios de P3 sobre la topología nueva y actualizar `evidencias/` | Media-alta |
| **Sergio** | **Estructura de descomposición** : agregar al SVG/HTML de P3 y a sus tablas las carpetas nuevas (`lb/`, `consul/`, `redis/`, `interop-adapter/`, `rabbitmq/` en clúster) y llenar las secciones «Equipo» y «Sistema de software» del `p4_2c.md` | Baja |

**Documentación de cada escenario.** El dueño de cada escenario escribe su sección en `p4_2c.md`: escenario en 6 partes (fuente, estímulo, artefacto, entorno, respuesta, medida), tácticas, patrón y evidencia. También entrega a Cristhian el fragmento de su componente para las vistas C&C, de despliegue y por capas. Las vistas generales parten de los archivos de P3 en `docs/entregables/P3/*.html|svg` y las actualiza Cristhian.

## Cronograma

| Fecha | Hito |
|---|---|
| 2–3 dic | Kickoff y ratificación de patrones. Cristhian sube a `main` la plantilla de réplicas, los SAN y las redes nuevas. Cada quien abre su rama `feat/p4-<escenario>` |
| 4–9 dic | Implementación en paralelo. Se integra en este orden: Redis y Consul primero (son dependencias), luego los LB, el clúster de RabbitMQ, la réplica de PostgreSQL, el circuit breaker y el adaptador |
| 9 dic | **Congelamiento de código** en `main` |
| 10–11 dic | Corrida final de k6 (Andrés y Camilo), regresión de seguridad (Kevin), demos de falla grabadas como evidencia |
| 12–13 dic | Secciones del documento, vistas, revisión cruzada |
| 14 dic | Exportar `p4_2c.pdf` y subirlo a MiCampus (Cristhian) |
| 15 dic | Presentación en clase |

## Archivos críticos

- `docker-compose.yml`: réplicas, componentes nuevos, redes y sidecars FW
- `security/dev-certs/main.go`: SAN de réplicas y componentes nuevos
- `gateway/src/{rateLimit,transport,app,config}.ts`: Redis, circuit breaker y resolución por Consul
- `waf/`: `proxy_pass` hacia `lb-gateway`
- `rabbitmq/definitions.json` y `rabbitmq/rabbitmq.conf`: clúster y *quorum queues*
- Nuevos: `lb/`, `consul/`, `interop-adapter/`
- `docs/entregables/P4/p4_2c.md` y las vistas `*-p4.html|svg`
- Este plan: `docs/plan-prototipos/04-Prototype.md`

## Verificación

- `docker compose up -d --build` levanta todo en estado *healthy* y el flujo E2E de voto (`docs/demo/e2e_vote.py`) pasa.
- D1/D2: k6 con 1, 2 y 3 réplicas y con o sin caché; tabla de throughput, p95 y errores, y la rodilla comparada con la del lab 6 (unos 50 VUs).
- C1–C4: un script por escenario en `docs/entregables/P4/evidencias/` que inyecta la falla (`docker stop`/`kill`) y mide la respuesta (tiempo de recuperación, pérdida de mensajes, `503` rápidos).
- Interoperabilidad: el mock SOAP sirve el padrón; el adaptador lo importa y se comprueba que el votante importado puede votar.
- Seguridad: los 5 scripts de `docs/entregables/P3/evidencias/` y `docs/lab5-network-segmentation/verify-segmentation.sh` vuelven a pasar.

# Escenario C3: clúster de RabbitMQ con colas quórum

**Responsable:** Sebastián · **Componente:** `rabbitmq/` y clientes AMQP · **Rama:** `docs/p4-C3-Cluster`

**Atributo de calidad:** confiabilidad (disponibilidad del *broker* ante la caída de un nodo).

**Commits:**

| Commit | Contenido |
|---|---|
| `209be95` | Implementación del clúster, clientes con varias URLs y evidencias |
| `b3be00b` | La cookie Erlang se escribe también en el contenedor de bootstrap |

## 1. Escenario de calidad

| Parte | Descripción |
|---|---|
| Fuente del estímulo | Falla de un nodo del *broker* (`rabbitmq-2`) mientras Ballot publica `votes.cast` y Analytics/Notifications consumen |
| Estímulo | `docker compose kill rabbitmq-2` durante una carga de votación |
| Entorno | Docker Compose, tres nodos RabbitMQ, colas quórum, seis clientes AMQP, WAF y Gateway delante de Ballot |
| Respuesta esperada | El cliente detecta el cierre, elige otra URL y continúa; la cola conserva mayoría 2/3; las publicaciones se confirman; los consumidores se reenganchan |
| Medida de respuesta | **0 eventos `votes.cast` perdidos** con un nodo caído; 100 % de publicaciones confirmadas; reconexión ≤ 10 s p95; recuperación a tres réplicas ≤ 60 s; con dos nodos caídos, **0 confirmaciones falsas** y fallo explícito |

## 2. Patrón: clúster con colas quórum y failover en el cliente

El *broker* deja de ser un único contenedor. Tres nodos comparten la cookie
Erlang y se descubren mediante `cluster_formation.classic_config`; cada cola se
declara `x-queue-type=quorum`, de modo que RabbitMQ mantiene una réplica por nodo
y solo confirma una publicación cuando la mayoría (2 de 3) la ha persistido.

Los clientes no dependen de un nombre único: reciben una lista de URLs AMQP, la
recorren en orden y rotan a la siguiente cuando una conexión o un canal falla. Un
consumidor vuelve a declarar la topología y a consumir tras reconectarse; un
publicador reintenta el mismo sobre (mismo `event_id`) y espera el `confirm` del
*broker*.

```
Ballot ─┐
Election─┤
Tally ───┼── mq-*-net (una por cliente) ──┐
Analytics┤                                ├── rabbitmq-1
Notif. ──┤                                ├── rabbitmq-2
Gateway ─┘                                └── rabbitmq-3
                                              │
                                     mq-cluster-net 10.89.76.0/24
                                     Erlang: 4369 + 25672
```

### Estados de la cola

| Nodos vivos | Mayoría | Comportamiento |
|---|:---:|---|
| 3 | Sí | Publica y consume; tres réplicas |
| 2 | Sí | Publica y consume; dos réplicas; el nodo que vuelve se resincroniza |
| 1 | No | La cola no está disponible; la publicación falla y no se confirma |

## 3. Tácticas

| Táctica | Implementación |
|---|---|
| Redundancia activa | Tres nodos con una réplica de cada cola quórum |
| Detección de fallos | Healthcheck `rabbitmq-diagnostics ping`; cierre de conexión AMQP notificado al cliente |
| Conmutación por error | Lista de URLs AMQP y rotación con backoff 0,5 s…5 s |
| Recuperación | El nodo reiniciado se reincorpora y sincroniza sus réplicas |
| Consistencia de publicación | Publisher confirms; una cola quórum confirma con mayoría |
| Idempotencia | `event_id` estable por evento; Analytics deduplica en `processed_events` |
| Arranque determinista | Bootstrap one-shot que espera tres nodos e importa la topología una vez |
| Aislamiento | Una red por cliente y firewall por nodo; Erlang solo por `mq-cluster-net` |

## 4. Ubicación y relación con los demás servicios

| Servicio | Relación | Variable |
|---|---|---|
| Ballot | Publica `votes.cast`; consume `election.*` | `BALLOT_RABBITMQ_URIS` |
| Election | Publica `election.events` desde su outbox | `ELECTION_RABBITMQ_URIS` |
| Tally | Publica `tally.completed` | `TALLY_RABBITMQ_URIS` |
| Analytics | Consume `analytics.events` | `ANALYTICS_RABBITMQ_URIS` |
| Notifications | Consume `notifications.*` | `NOTIFICATION_RABBITMQ_URIS` |
| Gateway | Consume `gateway.cache-invalidation` | `GATEWAY_RABBITMQ_URIS` |

La variable singular histórica (`BALLOT_RABBITMQ_URI`, `GATEWAY_RABBITMQ_URL`,
etc.) sigue funcionando como respaldo para ejecuciones locales y pruebas.

## 5. Configuración implementada

### 5.1 `docker-compose.yml`

- `rabbitmq-1..3` con `hostname` y `RABBITMQ_NODENAME=rabbit@rabbitmq-N`.
- `RABBITMQ_ERLANG_COOKIE` común; por defecto un valor de desarrollo
  (`votaciones-c3-dev-cookie`), sobreescribible con el entorno.
- Volúmenes `rabbitmq-1-data`, `rabbitmq-2-data`, `rabbitmq-3-data`.
- Cada nodo en `mq-cluster-net` y en las seis `mq-*-net`.
- `rabbitmq-N-fw` con `4369/25672` solo desde `10.89.76.0/24` y `5672` desde las
  redes de cliente.
- `rabbitmq-bootstrap`: espera `await_online_nodes 3` e importa
  `rabbitmq/definitions.json` una sola vez.
- Los clientes esperan `rabbitmq-bootstrap: service_completed_successfully`.

### 5.2 `rabbitmq/rabbitmq.conf`

```ini
cluster_formation.peer_discovery_backend = classic_config
cluster_formation.classic_config.nodes.1 = rabbit@rabbitmq-1
cluster_formation.classic_config.nodes.2 = rabbit@rabbitmq-2
cluster_formation.classic_config.nodes.3 = rabbit@rabbitmq-3

default_queue_type = quorum
loopback_users.guest = false
vm_memory_high_watermark.relative = 0.4
disk_free_limit.absolute = 1GB
```

### 5.3 `rabbitmq/definitions.json`

- `x-queue-type=quorum` en las 13 colas (incluidas las DLQ).
- `ballot.elections` añadida con sus bindings a `election.created` y
  `election.closed`.
- Sin `x-quorum-initial-group-size`: el valor por defecto usa hasta tres nodos y
  no rompe un despliegue de un solo nodo en un rollback.

### 5.4 Clientes

| Servicio | Cambio |
|---|---|
| Ballot | Publisher con lista de URLs, reconexión y confirms; consumidor que reintenta todos los nodos; `event_id` estable entre reintentos |
| Tally | Rotación de URLs sobre la reconexión perezosa existente; conserva confirms y `mandatory=true` |
| Election | Rotación de URLs en el publicador del outbox; `confirm_delivery` |
| Analytics | Rotación en el bucle de reconexión; args quórum explícitos; QoS por consumidor |
| Notifications | Rotación de URLs; args quórum explícitos; backoff 0,5 s…5 s |
| Gateway | Rotación de URLs; args quórum explícitos; fallback singular para pruebas |

## 6. Resultados

La corrida debe ejecutarse en un entorno con Docker (este entorno de trabajo no
lo tiene). Los criterios de aceptación son:

| Métrica | Objetivo | Resultado |
|---|---|---|
| `votes.cast` perdidos con un nodo caído | 0 | Pendiente de ejecución |
| Eventos confirmados y contados | 100 % (aceptadas = contadas) | Pendiente de ejecución |
| Failover de publisher/consumer | ≤ 10 s p95 | Pendiente de ejecución |
| Recuperación a tres réplicas | ≤ 60 s | Pendiente de ejecución |
| Confirmaciones falsas con dos nodos caídos | 0 | Pendiente de ejecución |
| Duplicados contados en Analytics | 0 | Pendiente de ejecución |

Comandos de referencia:

```bash
docker compose up -d --build
docker compose exec rabbitmq-1 rabbitmq-diagnostics cluster_status
docker compose exec rabbitmq-1 rabbitmqctl list_queues name type members
docker compose exec rabbitmq-1 rabbitmq-queues quorum_status analytics.events

# Caída de un nodo durante la carga
docker compose kill rabbitmq-2
python docs/entregables/P4/evidencias/c3-rabbitmq-cluster/cast-votes.py --votes 40
docker compose start rabbitmq-2

# Sin mayoría
docker compose stop rabbitmq-2 rabbitmq-3
docker compose start rabbitmq-2 rabbitmq-3
```

## 7. Ventajas, desventajas y limitaciones

**Ventajas**

- Un nodo caído no detiene la votación ni pierde eventos confirmados.
- El failover es del cliente, sin un balanceador adicional que se convierta en
  otro punto único.
- La topología sigue siendo declarativa y reproducible.
- La segmentación por cliente se conserva: cada cliente solo comparte su
  `mq-*-net` con los tres nodos.

**Desventajas**

- Tres brokers consumen más memoria y disco; cada mensaje se replica tres veces.
- El arranque es más lento: hay que esperar tres nodos y el bootstrap.
- La configuración y las pruebas de falla son más complejas.
- El clúster vive en un solo host; no protege contra la caída del host.

**Limitaciones**

- Sin mayoría (dos nodos caídos) no hay publicación ni consumo. El sistema falla
  de forma explícita; no se finge una confirmación.
- Ballot no tiene outbox: con dos nodos caídos puede guardar la papeleta y no
  publicar el evento. La garantía de no pérdida del escenario es con **un** nodo
  caído. Un outbox en Ballot queda como trabajo posterior.
- El tipo de cola no se puede cambiar in situ; migrar de clásica a quórum exige
  recrear la cola vacía o los volúmenes.
- Las colas quórum no admiten QoS global ni colas exclusivas/no durables.

## 8. Evidencias reproducibles

Directorio:
`docs/entregables/P4/evidencias/c3-rabbitmq-cluster/`.

| Archivo | Uso |
|---|---|
| `README.md` | Procedimiento, comandos y tabla de resultados |
| `run-all.sh` | Ejecuta las cuatro corridas y restaura el entorno |
| `run-scenario.sh` | Una corrida: baseline, un nodo caído, recuperación o sin mayoría |
| `cast-votes.py` | Carga de votos por el flujo real y registro por petición |
| `inspect-cluster.sh` | Guarda `cluster_status`, colas, quórum y conexiones |
| `summarize.py` | Calcula pérdidas, confirms, duplicados y tiempos |
| `results/` | Resúmenes y CSV versionados |

## 9. Regresión de seguridad

- La cookie Erlang es un secreto: el valor del repositorio es solo de desarrollo;
  en un entorno real se define `RABBITMQ_ERLANG_COOKIE` con un valor aleatorio.
- `4369`, `25672` y `15672` no se publican. El firewall de cada nodo solo abre
  Erlang desde `mq-cluster-net`.
- La UI de gestión solo se publica en `127.0.0.1` con
  `docker-compose.rabbitmq-ui.yml` y desde `rabbitmq-1`.
- Cada cliente sigue aislado en su `mq-*-net`; los tres nodos no crean rutas
  laterales entre clientes.
- `guest/guest` sigue siendo administrador de desarrollo; no se amplía su
  alcance. Un usuario de mínimos privilegios para eventos queda como mejora.
- El contenedor de bootstrap solo está en `mq-cluster-net`.
- Verificación: `docs/entregables/P4/evidencias/c3-rabbitmq-cluster/verify-segmentation.sh`.

## 10. Propuesta de representación en las vistas

- **C&C:** componente `RabbitMQ Cluster` con tres instancias `rabbitmq-1..3`;
  conectores AMQP 5672 desde Ballot, Election, Tally, Analytics, Notifications y
  Gateway; conector interno Erlang 4369/25672 entre nodos, etiquetado
  «quorum queues».
- **Despliegue:** tres contenedores en `mq-cluster-net` y en las seis
  `mq-*-net`; un firewall sidecar por nodo; tres volúmenes nombrados; sin puertos
  en el host; UI opcional solo en `127.0.0.1`.
- **Capas:** los tres nodos en la capa de mensajería/infraestructura, no como
  componentes de negocio separados.
- **Descomposición:** `rabbitmq/` sigue siendo el módulo de configuración; las
  tres instancias son despliegue, no módulos distintos.

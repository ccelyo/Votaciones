# C3 · Clúster de RabbitMQ con colas quórum: evidencia

Evidencia del escenario de confiabilidad C3 del Prototipo 4. Mide qué pasa con
los `votes.cast` cuando se cae un nodo del *broker* y cuando se caen dos.

## Qué se demuestra

| Corrida | Nodos vivos | Qué se espera |
|---|---:|---|
| `baseline` | 3 | Referencia: todas las papeletas aceptadas se cuentan |
| `one-down` | 2 | **0 pérdidas**: el cliente rota a otro nodo y la cola quórum conserva mayoría 2/3 |
| `two-down` | 1 | Sin mayoría: la publicación no se confirma y Ballot lo registra; no hay confirmación falsa |

La comparación es directa: Ballot acepta una papeleta (`HTTP 201`) y publica
`votes.cast`; Analytics solo incrementa `total_ballots` cuando procesa ese evento.
Por eso **aceptadas − contadas = eventos perdidos** (`duplicadas` sería el caso
contrario, y debe ser 0).

## Requisitos

- Stack levantado con el clúster: `docker compose up -d --build`.
- Tres nodos en línea:
  `docker compose exec rabbitmq-1 rabbitmqctl await_online_nodes 3`.
- Un intérprete con `cryptography` y `identity/tests/rsabssa_client.py`, el mismo
  que usa `docs/demo/e2e_vote.py` (por ejemplo `identity/.venv/bin/python`).
- `VOTACIONES_TLS_CA_FILE` si el WAF no usa una CA del sistema; `C3_GATEWAY` si el
  Gateway no está en `https://localhost:8088`.

Las credenciales `admin1` y `votante1`/`prueba123`/MFA `123456` son las del seed
público de desarrollo, las mismas de `docs/demo/e2e_vote.py`. Los usuarios nuevos
se crean con el prefijo `c3-` y contraseña de desarrollo; los resultados no
guardan tokens ni contraseñas.

## Cómo repetirlo

Serie completa (tarda varios minutos; restaura los tres nodos al terminar):

```bash
RESULTS_DIR="$PWD/docs/entregables/P4/evidencias/c3-rabbitmq-cluster/results/runN" \
PYTHON=identity/.venv/bin/python \
  bash docs/entregables/P4/evidencias/c3-rabbitmq-cluster/run-all.sh
```

Una sola corrida:

```bash
RESULTS_DIR="$PWD/docs/entregables/P4/evidencias/c3-rabbitmq-cluster/results/runN" \
PYTHON=identity/.venv/bin/python \
  bash docs/entregables/P4/evidencias/c3-rabbitmq-cluster/run-scenario.sh one-down
```

Variables: `VOTES` (40 por defecto), `CONCURRENCY` (4), `MEASURE_TIMEOUT` (90 s).
Para `two-down` conviene bajar `VOTES` (por ejemplo 8): cada voto espera hasta el
timeout de 10 s del publicador antes de fallar.

| Archivo | Uso |
|---|---|
| `run-all.sh` | Las tres corridas, la verificación de segmentación y `RESUMEN.md` |
| `run-scenario.sh` | Una corrida: prepara, aplica la falla, vota, restaura, mide e inspecciona |
| `cast-votes.py` | `--prepare` (urna, usuarios, padrón), `--cast` (papeletas reales), `--measure` (Analytics) |
| `inspect-cluster.sh` | `cluster_status`, colas, réplicas quórum y conexiones de los tres nodos |
| `summarize.py` | Tabla de pérdidas, duplicados y veredicto a partir de los JSON |
| `verify-segmentation.sh` | Sin puertos publicados, UI solo en loopback, membresías y reglas de firewall |
| `results/runN/` | Condiciones, CSV por petición, medidas, logs y estado del clúster |

## Archivos que produce una corrida

| Archivo | Contenido |
|---|---|
| `<etiqueta>.conditions.txt` | Fecha, commit, nodos y carga |
| `<etiqueta>.election.json` | Urna y votantes usados (sin secretos de sesión) |
| `<etiqueta>.urn.pem` | Clave privada de la urna de la corrida (**no versionar**) |
| `<etiqueta>.cast.csv` | Una fila por papeleta: usuario, hora, HTTP, latencia y error |
| `<etiqueta>.cast.json` | Totales, códigos y percentiles de la carga |
| `<etiqueta>.measure.json` | `total_ballots` que Analytics llegó a contar |
| `<etiqueta>.ballot.log` | Log de Ballot durante la ventana de la falla |
| `<etiqueta>.cluster-status.txt` · `.queues.txt` · `.quorum-status.txt` · `.connections.txt` | Estado del clúster |

## Resultados

Pendiente de ejecutar en una máquina con Docker (el entorno donde se preparó esta
rama no tiene Docker). Al correr `run-all.sh` se escribe `results/run1/RESUMEN.md`
con esta tabla:

| Corrida | Papeletas | Aceptadas | Analytics contó | Perdidas | Duplicadas | Publicaciones fallidas | Veredicto |
|---|---:|---:|---:|---:|---:|---:|---|
| `baseline` | — | — | — | — | — | — | pendiente |
| `one-down` | — | — | — | — | — | — | pendiente |
| `two-down` | — | — | — | — | — | — | pendiente |

Criterios de aceptación:

- `one-down`: `perdidas = 0`, `duplicadas = 0` y `rechazadas = 0`.
- `two-down`: `publicaciones fallidas > 0` (el publicador no recibió confirmación).
- `baseline`: `perdidas = 0`.

## Notas

- El tipo de cola no se puede cambiar con una política. Si la serie se corre sobre
  volúmenes de una versión anterior con colas clásicas, hay que recrear las colas
  (vacías) o empezar con volúmenes nuevos.
- Con un nodo caído, Ballot sigue publicando; con dos, guarda la papeleta pero no
  anuncia el evento. Esa es la limitación documentada: la garantía de no pérdida
  del escenario es con **un** nodo caído. Un *outbox* en Ballot queda como trabajo
  posterior.
- `run-scenario.sh` restaura los nodos con `trap EXIT`; si el clúster no vuelve a
  tres nodos, lo reporta con error.

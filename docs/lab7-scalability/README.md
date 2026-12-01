# Laboratorio 7 – Scalability (escalamiento horizontal y balanceo de carga)

Arquitectura de Software, 2026-II, Universidad Nacional de Colombia. Guía: *[SwArch_2026ii] – Laboratory 7*.

## Objetivo

Demostrar el **escalamiento horizontal** como táctica para mejorar el **desempeño** y la **disponibilidad**:

- tres réplicas idénticas de un servicio *stateless* (Python/Flask) desplegadas con Docker Compose;
- Nginx como **balanceador de carga**, con tres algoritmos intercambiables: Round Robin, Least Connections e IP Hash;
- **identificación de la instancia** en cada respuesta, para observar directamente la distribución.

El laboratorio es **independiente del sistema Votaciones**:
- no modifica su `docker-compose.yml`, ni sus microservicios, ni la configuración del P3;
- usa un proyecto Compose propio (`lab7-scalability`) y una red propia;
- no declara volúmenes con nombre.

## Tecnologías

| Elemento | Versión usada |
|---|---|
| Backend | Python 3.11.18 (`python:3.11-slim`), Flask 3.1.3, servidor de desarrollo de Flask (multihilo) |
| Balanceador | `nginx:alpine` (nginx/1.31.10) |
| Orquestación | Docker Engine 29.9.2 (Docker Desktop, VM WSL 2 con kernel 6.18.58.1), Docker Compose v5.6.1 |
| Pruebas funcionales | `curl` 8.17 y Bash (Git Bash) / PowerShell 5.1; Python 3.13 del host (solo biblioteca estándar) |
| Prueba de carga (§9.4) | ApacheBench 2.3 de la imagen oficial `httpd:2.4-alpine` (`sha256:32bd0639…`), en un contenedor temporal |

## Estructura

```
scaling-patterns/                     ← nombres exactos de la guía (§4)
├── backend/
│   ├── app.py                        ← idéntico a la guía (§5a)
│   └── Dockerfile                    ← idéntico a la guía (§5b)
├── nginx/
│   ├── nginx.round-robin.conf        ← §6.1
│   ├── nginx.least-conn.conf         ← §6.2
│   └── nginx.ip-hash.conf            ← §6.3
└── docker-compose.yml                ← §7a + 3 ajustes (ver «Diferencias con la guía»)

docs/lab7-scalability/
├── README.md                         ← este documento
├── l7_2c.md                          ← borrador del entregable (guía §10)
├── .gitignore                        ← evidencias que no se versionan (ver «Evidencias excluidas»)
├── datos-vistas-arquitectura.md      ← insumos para las vistas C&C y de despliegue
├── run-functional-tests.sh           ← pruebas funcionales (§8, §9.1–9.3, §9.5, §9.6)
├── check_least_conn.py               ← estimación, desde el cliente, del comportamiento de least_conn
├── run-ab-comparison.sh              ← §9.4: Apache Bench, 3 réplicas vs 2
├── summarize_ab.py                   ← tabla, CSV y gráfica a partir de las salidas de ab
├── grafica-ab.svg                    ← throughput y latencia (A vs B)
└── evidencias/                       ← salidas reales (ver «Evidencias»)
```

## Arquitectura desplegada (datos reales)

```
            host (Windows) ── :80 ──┐
                                    ▼
                    ┌─────────────────────────────┐
                    │ load-balancer (nginx:alpine)│  única entrada
                    │ upstream backend_pool       │  172.19.0.5
                    └──────┬──────────┬───────────┘
          HTTP/1.1 :5000   │          │          │
                 ┌─────────▼─┐  ┌─────▼─────┐  ┌─▼─────────┐
                 │ backend_1 │  │ backend_2 │  │ backend_3 │   sin puertos publicados
                 │ Flask     │  │ Flask     │  │ Flask     │
                 └───────────┘  └───────────┘  └───────────┘
     ───────────── red lab7-scalability_backend-net (bridge, 172.19.0.0/16) ─────────────
```

Los datos detallados de componentes, conectores, red, puertos y diferencias entre 3 y 2 réplicas están en [`datos-vistas-arquitectura.md`](datos-vistas-arquitectura.md).

| Contenedor | Hostname | IP\* | Puertos publicados | Responsabilidad |
|---|---|---|---|---|
| `load-balancer` | (ID del contenedor) | 172.19.0.5 | `0.0.0.0:80→80/tcp`, `[::]:80→80/tcp` | Único punto de entrada. Reparte `/api/*` entre las réplicas del `upstream backend_pool` según el algoritmo montado. Detecta fallos solo de forma pasiva. |
| `backend_1` / `backend_2` / `backend_3` | `backend_N` | .4 / .2 / .3 | ninguno (escuchan en 5000 dentro de la red) | Réplica *stateless*: `GET /api/hello` (50–300 ms simulados) y `GET /api/status`. |

\* IPs dinámicas asignadas por Docker en este despliegue (gateway 172.19.0.1); pueden cambiar en otro equipo.

Nginx se conecta a los backends por **HTTP/1.1**: así lo registra el log de Flask (6 851 peticiones con `HTTP/1.1`). El upstream no tiene `keepalive`, por lo que cada petición abre una conexión nueva hacia el backend.

## Despliegue

Desde `scaling-patterns/` (PowerShell, Git Bash o WSL):

```bash
docker compose up --build -d     # §7b: construye y levanta los 4 contenedores
docker compose ps                # backend_1..3 y load-balancer en estado "Up"
curl -s http://localhost/api/hello      # en PowerShell 5.1 usar curl.exe
```

Para detener solo el laboratorio: `docker compose down`. Elimina únicamente sus 4 contenedores y su red.

## Cambio de algoritmo (guía §8.3)

Solo se recrea el balanceador; los backends siguen en ejecución.

- **Opción A, procedimiento literal de la guía:** editar el nombre por defecto en la línea del volumen (`${NGINX_CONF:-nginx.least-conn.conf}`) y ejecutar `docker compose up -d --no-deps load-balancer` y luego `docker logs load-balancer`.
- **Opción B, sin editar el archivo:**

```bash
NGINX_CONF=nginx.least-conn.conf docker compose up -d --no-deps load-balancer   # Bash / WSL
NGINX_CONF=nginx.ip-hash.conf    docker compose up -d --no-deps load-balancer
docker compose up -d --no-deps load-balancer                                    # sin variable = Round Robin
```

```powershell
$env:NGINX_CONF = 'nginx.least-conn.conf'; docker compose up -d --no-deps load-balancer; Remove-Item Env:NGINX_CONF
```

Comprobación (§9.6): `docker exec load-balancer nginx -T | grep -E "least_conn|ip_hash|server backend"`. Si no aparece ninguna de las dos directivas, el algoritmo activo es Round Robin.

Si el algoritmo no cambia, Compose **no recrea** el contenedor. Para reiniciar el estado de fallos que Nginx guarda en memoria hay que añadir `--force-recreate`.

## Pruebas funcionales

Desde la raíz del repositorio, con el stack levantado (≈2 min; termina en Round Robin con las 3 réplicas activas):

```bash
bash docs/lab7-scalability/run-functional-tests.sh      # genera evidencias/10–17
```

Los comandos individuales de la guía (§8.1, §8.2, §9.1–9.3, §9.5, §9.6) están reproducidos en el script. En Windows, el one-liner de la guía debe usar `python` en lugar de `python3`, porque `python3` es el alias de Microsoft Store.

### Resultados

Batería ejecutada 4 veces el 29-11-2026, con resultados cualitativamente idénticos en todas. Las cifras son de la última ejecución (02:33–02:35, -05:00).

| Prueba | Resultado |
|---|---|
| Despliegue | 4 contenedores `Up`. Solo `load-balancer` publica el puerto 80 ([10](evidencias/10-estado-despliegue.txt)). |
| Nginx → backends | `wget http://backend_N:5000/api/status` desde el balanceador → `healthy` ×3 ([11](evidencias/11-nginx-backends-endpoints.txt)). |
| Endpoints (§9.1) | `/api/hello` y `/api/status` por `:80` → `200 OK`, `Server: nginx/1.31.10`, JSON de la guía. |
| Round Robin (§9.2) | 9 secuenciales: `backend_3, 1, 2, 3, 1, 2, 3, 1, 2` (rotación estricta). 300 con concurrencia 10: **100/100/100** ([12](evidencias/12-round-robin.txt)). |
| Least Connections | Secuencial: desempata en rotación 1→2→3. 300 con concurrencia 10: 99/98/103 ([13](evidencias/13-least-conn.txt)). Ver la estimación más abajo. |
| IP Hash (§9.3) | 6/6 secuenciales y 60/60 concurrentes a **`backend_3`** ([14](evidencias/14-ip-hash.txt)). Se repitió en las 4 ejecuciones y también desde PowerShell. |
| Aislamiento (§9.5) | `curl http://localhost:5000/api/status` → `curl: (7) … Could not connect to server`. `docker port backend_N` vacío. Cada backend está solo en `backend-net` ([15](evidencias/15-aislamiento.txt)). |
| Caída de una réplica (§8.1) | `backend_3` detenido: 6/6 y 60/60 peticiones con `200`. Una tardó **3,34 s**: Nginx intentó la réplica caída (`113: Host is unreachable`) y reintentó en otra ([16](evidencias/16-tolerancia-fallos.txt)). Aquí la detección fue rápida; en otras observaciones tardó hasta 60 s (ver «Disponibilidad»). |
| Reincorporación (§8.2) | Justo después de `start`, `backend_3` **no** aparece en las 9 peticiones: Nginx lo excluye durante `fail_timeout=10s`. A los 12 s vuelve a la rotación. |

Con IPv4, `ip_hash` usa solo los tres primeros octetos de la IP del cliente. Todo el tráfico desde el host llega a Nginx como `172.19.0.1`, así que desde un solo equipo no se puede observar el reparto entre clientes distintos.

### Least Connections: estimación desde el cliente

Con retardos aleatorios de igual distribución en las tres réplicas, los **conteos totales** son ≈1/3 con cualquier algoritmo y no distinguen `least_conn` de Round Robin. Por eso [`check_least_conn.py`](check_least_conn.py) estima otra cosa: qué fracción de peticiones se envió a una réplica que tenía el **mínimo de peticiones en curso** en ese momento.

**Cómo se estima:**
1. Por cada petición se registran el instante de envío `t0` (antes de abrir la conexión con Nginx), el instante de respuesta `t1` (cuerpo leído) y la instancia que respondió.
2. Se toma `[t0, t1]` como el intervalo durante el que esa petición ocupó su réplica.
3. Al despachar la petición *i*, la carga de la réplica X es el número de peticiones de X cuyo intervalo contiene `t0_i`.
4. Se compara la réplica elegida con el mínimo de esas cargas. Los empates cuentan como acierto.

**No es una medición interna de Nginx.** Nginx OSS no expone su contador de conexiones activas por servidor (el módulo de API es de NGINX Plus). Limitaciones de la estimación:
- El intervalo del cliente **contiene** al de Nginx: empieza antes (conexión y envío) y termina después (la respuesta viaja de Nginx al cliente). En los bordes sobrecuenta conexiones activas.
- Se usa el instante de envío del cliente, no el de selección en Nginx. El planificador de hilos y el GIL pueden cambiar el orden de llegada.
- Solo se ve la réplica que respondió; un reintento de Nginx ocultaría su primera elección. En estas corridas no hubo errores.
- Supone que todo el tráfico hacia los backends es de este cliente y que Nginx tiene un único worker. Esto último está verificado: la configuración de la guía no define `worker_processes`, así que vale 1.
- Por los empates, un algoritmo que ignore la carga no da 33 %. La métrica **sirve para comparar**, no es una tasa de acierto absoluta.

Resultados: 3 corridas × 300 peticiones, concurrencia 10, cliente en el host ([17](evidencias/17-least-conn-vs-round-robin.txt)).

| Algoritmo | Fracción estimada enviada a la réplica con menos peticiones en curso | Exceso medio estimado sobre el mínimo |
|---|---|---|
| Round Robin | 72,0 % · 64,7 % · 68,7 % | 0,39 · 0,52 · 0,43 |
| **Least Connections** | **93,7 % · 91,7 % · 91,3 %** | **0,07 · 0,10 · 0,09** |

La diferencia se repite en las 4 ejecuciones: `least_conn` entre 91 y 96 %, Round Robin entre 63 y 72 %. Esto es **coherente** con que `least_conn` elija según la carga. El 6–9 % restante no puede atribuirse a Nginx, porque está dentro del error de la estimación.

## Prueba de rendimiento con Apache Bench (§9.4)

### Metodología

| Aspecto | Decisión |
|---|---|
| Herramienta | `ab` 2.3 de la imagen oficial `httpd:2.4-alpine`. Se verificó que existe `/usr/local/apache2/bin/ab`. No se instaló nada en Windows. |
| Comando medido | `ab -l -n 300 -c 10 http://load-balancer/api/hello`. Son los parámetros de la guía (300 peticiones, concurrencia 10, `/api/hello`) más `-l`. |
| `-l` | El JSON mide 87 u 88 bytes según `processing_ms`. Sin `-l`, `ab` toma la longitud de la primera respuesta como referencia y cuenta las demás como fallos. Comprobado: **6 de 30** marcadas `Failed (Length: 6)` siendo todas `200` ([ab/00](evidencias/ab/00-sin-l-justificacion.txt)). |
| Generador y destino | Un contenedor `lab7-ab-generator` (`httpd:2.4-alpine`, `sleep`) se une **temporalmente** a `lab7-scalability_backend-net`. Las corridas se lanzan con `docker exec` contra `http://load-balancer/api/hello`, que es Nginx, nunca los backends. Se crea con las 3 réplicas activas (IP 172.19.0.6) y se elimina al terminar; la arquitectura no cambia de forma permanente. |
| Algoritmo | Round Robin, verificado antes de cada escenario. El balanceador se recrea con `--force-recreate` para empezar sin estado de fallos. |
| Escenario A | 3 réplicas. Calentamiento `ab -l -n 50 -c 10` (descartado), 3 corridas medidas, 5 s de pausa entre corridas. |
| Escenario B | `docker compose stop backend_3`. Primero una **fase de detección** (descartada): `ab -l -s 120 -n 50 -c 10`, que termina cuando Nginx registra la caída. Se exige ≥1 error en su log antes de seguir. Después, calentamiento y 3 corridas medidas, igual que en A. |
| Datos complementarios | Por corrida: errores del log de Nginx y peticiones registradas por cada réplica (log de Flask). Una corrida extra, no contabilizada, por escenario con `docker stats`. |
| Reproducción | `bash docs/lab7-scalability/run-ab-comparison.sh` y luego `python docs/lab7-scalability/summarize_ab.py` (≈4 min). |

La fase de detección de B **no es** la prueba de disponibilidad de §8.1. Su único objetivo es que las mediciones de rendimiento empiecen con Nginx ya sabiendo que `backend_3` no está. El coste de la detección se describe aparte, en «Disponibilidad».

### Entorno

Fuente: [ab/01-entorno.txt](evidencias/ab/01-entorno.txt).

| | |
|---|---|
| Equipo | Lenovo 83ER, Intel Core i5-12450H (8 núcleos / 12 hilos), 15,7 GB RAM (2,3 GB libres al iniciar) |
| SO | Windows 11 Pro 10.0.26300, plan de energía «Equilibrado», conectado a la corriente |
| Docker | Docker Desktop, Engine 29.9.2, VM WSL 2 (kernel 6.18.58.1) con 12 CPUs y 7,6 GiB |
| Carga previa | CPU media del host **73 %** al iniciar (VS Code y otros procesos del usuario). Ningún otro contenedor en ejecución. |
| Ubicación | **Generador, balanceador y réplicas comparten el mismo equipo físico y la misma VM.** Las réplicas no aportan hardware adicional. |

### Resultados por corrida

Ejecución del 29-11-2026, 02:28–02:31 (-05:00). Salidas originales en [`evidencias/ab/`](evidencias/ab/); tabla y CSV en [ab/resumen.md](evidencias/ab/resumen.md) y [ab/resumen.csv](evidencias/ab/resumen.csv).

| Corrida | Completadas | Fallidas | No 2xx | req/s | Time/req media (ms) | p50 | p95 | p99 | máx (ms) | Total (s) | Peticiones b1/b2/b3 | Errores Nginx |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| A-run1 | 300 | 0 | 0 | 54.59 | 183.19 | 174 | 291 | 301 | 310 | 5.496 | 100/100/100 | 0 |
| A-run2 | 300 | 0 | 0 | 53.90 | 185.52 | 179 | 287 | 299 | 300 | 5.566 | 100/100/100 | 0 |
| A-run3 | 300 | 0 | 0 | 52.63 | 190.00 | 187 | 291 | 300 | 301 | 5.700 | 100/100/100 | 0 |
| B-run1 | 300 | 0 | 0 | 49.54 | 201.87 | 181 | 295 | 302 | 3174 | 6.056 | 150/150/0 | 1 |
| B-run2 | 300 | 0 | 0 | 49.88 | 200.47 | 186 | 292 | 302 | 3344 | 6.014 | 150/150/0 | 1 |
| B-run3 | 300 | 0 | 0 | 52.94 | 188.91 | 164 | 286 | 300 | 3331 | 5.667 | 150/150/0 | 1 |

*Time/req media* es el «Time per request (mean)» de `ab`. Los percentiles salen de su tabla «Percentage of the requests served within a certain time» y están en ms. Las columnas «No 2xx» son 0 porque `ab` no imprimió la línea `Non-2xx responses`.

### Resumen comparativo

| Métrica (media de 3; rango) | A · 3 réplicas | B · 2 réplicas | B vs A |
|---|---:|---:|---:|
| Throughput (req/s) | 53.71 (52.63–54.59) | 50.79 (49.54–52.94) | −5,4 % |
| Time per request, media (ms) | 186.24 (183.2–190.0) | 197.08 (188.9–201.9) | +5,8 % |
| p50 (ms) | 180.0 (174–187) | 177.0 (164–186) | −1,7 % |
| p95 (ms) | 289.7 (287–291) | 291.0 (286–295) | +0,5 % |
| p99 (ms) | 300.0 (299–301) | 301.3 (300–302) | +0,4 % |
| Máximo (ms) | 303.7 (300–310) | 3283 (3174–3344) | ×10,8 |
| Tiempo total (s) | 5.59 (5.50–5.70) | 5.91 (5.67–6.06) | +5,8 % |
| Fallidas / no 2xx | 0 / 0 | 0 / 0 | — |
| CPU por réplica durante la carga (`docker stats`) | 3,4–5,9 % | 5,7–7,5 % | — |

![Throughput por corrida y latencias medias, A vs B](grafica-ab.svg)

### Interpretación

**Con esta carga, pasar de 3 a 2 réplicas casi no cambia el desempeño.** La mediana y los percentiles p95 y p99 son prácticamente iguales; las diferencias caen dentro de la variación entre corridas. El throughput baja un 5,4 % de media, pero los rangos se solapan: B-run3 (52,94) supera a A-run3 (52,63). No se puede afirmar que la tercera réplica mejore el desempeño en estas condiciones. Las causas:

1. **La carga es de lazo cerrado con concurrencia fija.** `ab -c 10` mantiene exactamente 10 peticiones en vuelo. Por la ley de Little, el throughput ≈ concurrencia / tiempo de respuesta = 10 / 0,186 s ≈ **53,7 req/s**, justo lo medido en A. El throughput lo fija el cliente, no la capacidad del sistema.
2. **El tiempo de respuesta lo domina un `sleep`.** `processing_ms` sigue una distribución uniforme entre 50 y 300 ms, con media de 175 ms; el resto (~11 ms) es la sobrecarga de red, Nginx y Flask. Un `time.sleep` no consume CPU y libera el GIL.
3. **Flask atiende las peticiones en paralelo.** El servidor de desarrollo de Flask es multihilo, así que cada réplica atiende sus peticiones simultáneas en hilos separados. Con 3 réplicas cada una tiene ~3,3 en curso; con 2, ~5. Ninguna se satura: la CPU por réplica fue del 3–8 %. Con 10 peticiones concurrentes y este backend, probablemente **una sola réplica** daría un throughput similar. No se midió.
4. **Recursos compartidos.** Generador, balanceador y réplicas comparten una VM de 12 vCPU en un portátil que ya tenía el 73 % de CPU ocupado por otros procesos. Añadir réplicas en el mismo equipo no añade hardware. El beneficio de *k × N* de la guía (§2.3) supone réplicas en nodos distintos, o una réplica individual saturada.
5. **Según la estimación de la sección siguiente, la diferencia que aparece en B es atribuible en su mayor parte al reintento de Nginx hacia `backend_3`, no a falta de capacidad.**

### ¿Son comparables las corridas A y B?

**Por qué hubo un reintento en cada corrida B, aunque la caída ya se había detectado.** Es el mecanismo de detección pasiva de Nginx con los valores por defecto (`max_fails=1`, `fail_timeout=10s`):
- Tras un fallo de conexión, Nginx considera `backend_3` no disponible durante `fail_timeout`.
- Cuando vence ese plazo, la réplica vuelve a ser elegible y Nginx envía **una** petición para probarla.
- Si esa petición falla (la réplica sigue detenida), se registra un nuevo fallo, la petición se reintenta en otra réplica y empieza otra ventana de 10 s.
- La detección no es definitiva: Nginx no "da de baja" la réplica, solo la aparta 10 s cada vez.

Los registros de la ejecución final lo confirman ([ab/B-*.meta](evidencias/ab/)):

| Momento (UTC) | Evento |
|---|---|
| 07:30:32 | Primer fallo registrado (`110: Operation timed out`, al final de la fase de detección). Ventana hasta ≈07:30:42. |
| 07:30:41–07:30:42 | Calentamiento B: sin errores. Terminó antes de que la ventana venciera, o justo al vencer. |
| 07:30:50 → 07:30:53 | Empieza B-run1. La ventana ya había vencido, así que la primera petición a `backend_3` hace de prueba y falla a los ~3,2 s (`113: Host is unreachable`). |
| 07:31:03 → 07:31:07 | Empieza B-run2, 10 s después del fallo anterior. Nueva prueba y nuevo fallo. |
| 07:31:17 → 07:31:21 | Empieza B-run3. Lo mismo. |

Por tanto, **un reintento por corrida es consecuencia del espaciado del procedimiento**: las corridas arrancan cada ~13–14 s (≈6 s de corrida + 1 s + 5 s de pausa), más que los 10 s de `fail_timeout`. Cada corrida empieza con la ventana ya vencida. Con tráfico continuo habría una prueba cada ~13 s (10 s + ~3,2 s que tarda en fallar), sin relación con el inicio de cada corrida.

**Comparabilidad.** A y B usaron el mismo comando, el mismo generador, el mismo contenedor de Nginx, el mismo calentamiento y las mismas pausas. Pero **no son completamente comparables**:
1. Cada corrida B incluye una petición de prueba de ~3,2 s que A no tiene. Es un coste de disponibilidad (detección pasiva), no de capacidad.
2. B se ejecutó siempre después de A, sin intercalar escenarios.
3. La carga del host no estaba controlada (73 % de CPU al iniciar).
4. Solo hay 3 corridas por escenario.

**Cuánto afectó el reintento (estimación).** `ab` sin `-g` no guarda la latencia de cada petición, así que no se puede quitar el reintento de forma exacta. La estimación usa la latencia media real de `ab` («Connection Times → Total, mean», redondeada al ms), no «Time per request», que es concurrencia × tiempo total / peticiones:

| | A-run1–3 | B-run1–3 |
|---|---|---|
| Latencia media medida (ms) | 177 · 179 · 184 → **180,0** | 190 · 188 · 179 → **185,7** |
| Aporte del reintento a la media: (máx − 180) / 300 | — | ≈ 10,0 · 10,5 · 10,5 ms |
| Latencia media de B sin el reintento (estimada) | — | ≈ 180 · 178 · 169 → **≈175** |
| Throughput medido (req/s) | 54,59 · 53,90 · 52,63 → **53,71** | 49,54 · 49,88 · 52,94 → **50,79** |
| Throughput de B sin el reintento (estimado) | — | ≈ 52,1 · 52,6 · 56,1 → **≈53,6** |
| Máximo (ms) | 300–310 | 3 174–3 344 = **la propia petición de reintento** |

El throughput se estima quitando ≈0,3 s al tiempo total. El reintento ocupa ~3,0 s de más una de las 10 conexiones del cliente; como ocurrió al inicio, las otras 9 siguieron trabajando, y el retraso equivale a ≈3,0 s / 10 conexiones.

Conclusión, a partir de la estimación: el −5,4 % de throughput, el +5,8 % de tiempo por petición y el máximo ×10,8 de B serían atribuibles **casi por completo** a esa única petición de prueba por corrida. El máximo es la propia petición de prueba y sí está medido. Descontándola, A y B serían indistinguibles con esta carga. Es una estimación: depende de suponer que la petición de prueba no alargó el final de la corrida. Sin ella, `ab` no informa del segundo valor más alto de B, pero su p99 fue 300–302 ms, igual que el de A.

Para observar la mejora en desempeño del escalamiento horizontal haría falta que una réplica sola se saturara. Opciones: trabajo que consuma CPU en lugar de `sleep`, un servidor con un solo worker sin hilos, una concurrencia mucho mayor o réplicas en máquinas distintas. Queda fuera del alcance de la guía y no se hizo.

### Disponibilidad: sin errores HTTP, pero con recuperación demorada

Nginx (configuración de la guía, con `max_fails=1`, `fail_timeout=10s` y `proxy_connect_timeout=60s` por defecto) no sabe que una réplica cayó hasta que falla una conexión real hacia ella. Las peticiones que le envía antes de eso esperan hasta que el kernel devuelve `Host is unreachable` o vence `proxy_connect_timeout`. Después Nginx las reintenta en otra réplica (`proxy_next_upstream error timeout`, por defecto).

Las cuatro observaciones siguientes son distintas y no deben mezclarse:

| # | Observación | Cuándo | Qué ocurrió | Evidencia |
|---|---|---|---|---|
| 1 | Prueba funcional de caída (§8.1) | 07:34 UTC, prueba 16 | La detección tardó ~3,3 s (`113`). 1 petición demorada 3,34 s; el resto normales. 66/66 con 200. | [16](evidencias/16-tolerancia-fallos.txt) |
| 2 | Diagnóstico de detección (prueba aislada, no contabilizada) | 07:26 UTC | **10** peticiones fueron a `backend_3` antes del primer fallo registrado y esperaron 60 s (`110`). Con las 10 conexiones del cliente ocupadas, **0 respuestas durante ~58 s** (07:26:15–07:27:13). Luego las 10 se reintentaron: 50/50 con 200. | [diagnóstico](evidencias/ab/diagnostico-deteccion.txt) |
| 3 | Fase de detección del escenario B (descartada) | 07:29:32–07:30:33 UTC | **1** petición esperó 60,2 s (`110`); las demás respondieron con normalidad. 50/50 con 200 en 61,3 s. Las evidencias no permiten saber por qué aquí quedó atrapada 1 petición y en el diagnóstico 10: el log de acceso de esa fase se perdió al recrear el balanceador. | [ab/B-deteccion](evidencias/ab/B-deteccion.txt) |
| 4 | Corridas medidas B (caída ya detectada) | 07:30:50–07:31:23 UTC | 900/900 con 200. Un reintento de ~3,2 s por corrida (ver la sección anterior). | [ab/B-run*](evidencias/ab/) |

Lectura correcta:
- **Ninguna petición terminó en error HTTP ni se perdió** en estas observaciones: Nginx reintenta en otra réplica y la respuesta llega con 200.
- **La disponibilidad no fue continua.** Entre la caída y su detección, las peticiones dirigidas a la réplica caída esperaron de 3 a 60 s. En el diagnóstico, el servicio **no entregó ninguna respuesta durante ~58 s**. Lo observado es una **recuperación con demora**, no una conmutación transparente.
- **«0 fallidas» depende de la paciencia del cliente.**
  - En las observaciones 2 y 3, `ab -s 120` esperó.
  - Con el timeout por defecto de `ab` (30 s), el calentamiento del [intento 3](evidencias/ab/intento-3-sin-deteccion/B-calentamiento.txt) **abortó sin completar ninguna petición**.
  - Un cliente real con un timeout menor de 60 s habría registrado errores.
- **Tras la detección, la degradación no desaparece:** cada vez que vence `fail_timeout` con tráfico, una petición vuelve a probar la réplica caída y tarda ~3,2 s.
- **La duración de la demora no se controló.** Se vieron 3 s, ~22 s (`113`, resolución ARP fallida) y 60 s (`110`, `proxy_connect_timeout`).
- **Reincorporación:** requiere que venza `fail_timeout` desde el último fallo (prueba 16, §8.2).

### Problemas durante la prueba con `ab` (intentos archivados)

Los intentos anteriores se conservan íntegros en `evidencias/ab/intento-*/` y **no** se usan en los resultados:

| Intento | Problema | Corrección |
|---|---|---|
| [1](evidencias/ab/intento-1-host-docker-internal/) | Destino `http://host.docker.internal/api/hello`, a través del reenvío de puertos de Docker Desktop. 2 de 8 corridas abortaron (`apr_pollset_poll: The timeout specified has expired`): 69 y 21 peticiones nunca llegaron a Nginx según su log. Además, la restauración final no recreó el balanceador. | Generador en la red del laboratorio, con destino `load-balancer`. `--force-recreate` en la restauración. |
| [2](evidencias/ab/intento-2-ip-reutilizada/) | Un contenedor `--rm` por corrida. Con `backend_3` detenido, el nuevo contenedor **recibió la IP liberada, 172.19.0.3** (comprobado). Nginx, que resolvió `backend_3` al arrancar, enviaba los reintentos al generador, que los rechazaba al instante (`111: Connection refused`). Esto hacía la caída artificialmente barata. | Un único generador creado con las 3 réplicas activas. `B-estado.txt` confirma que nadie ocupa la IP de `backend_3`. |
| [3](evidencias/ab/intento-3-sin-deteccion/) | El calentamiento B (`ab` con timeout de 30 s) abortó sin completar ninguna petición. Sus conexiones colgadas fallaron durante B-run1 (13,03 req/s, p99 22,7 s), así que se midió antes de que Nginx detectara la caída. | Fase de detección con `-s 120` y verificación del error en el log de Nginx antes de calentar y medir. |

El intento 2 revela además un **riesgo arquitectónico**: Nginx guarda las IPs resueltas al arrancar. Un contenedor nuevo que se una a la red puede heredar la IP de una réplica caída y **recibir su tráfico**.

## Evidencias

Todas en [`evidencias/`](evidencias/):

| Archivo | Contenido |
|---|---|
| `00-compose-config-resuelto.yml` (solo local), `01-validacion-nginx-t.txt` | Compose validado; `nginx -t` correcto en las 3 configuraciones |
| `02-compose-up-build.txt`, `03-compose-ps.txt` | Primer despliegue |
| `04-problema-hostname-id-contenedor.txt` | `instance` con el ID del contenedor (antes de añadir `hostname:`) |
| `10-…` a `17-…` | Pruebas funcionales (última ejecución, 02:33–02:35) |
| `ab/00-sin-l-justificacion.txt` | `ab` sin `-l`: 6/30 falsos fallos por longitud |
| `ab/01-entorno.txt` | Hardware, SO, versiones, contenedores y condiciones |
| `ab/{A,B}-estado.txt` | Estado e IPs de cada escenario |
| `ab/{A,B}-calentamiento.*`, `ab/B-deteccion.*` | Fases descartadas (salida de `ab` y `.meta`) |
| `ab/{A,B}-run{1,2,3}.txt` | **Salidas originales de Apache Bench** |
| `ab/{A,B}-run{1,2,3}.meta` | Errores de Nginx y peticiones por réplica en cada corrida |
| `ab/{A,B}-recursos.txt` | `docker stats` durante una corrida extra |
| `ab/resumen.md`, `ab/resumen.csv` | Tablas generadas por `summarize_ab.py` |
| `ab/diagnostico-deteccion.txt` | Detección de la caída: errores, respuestas por segundo y estado ARP |
| `ab/99-restauracion.txt` | 3 réplicas y Round Robin restaurados |
| `ab/intento-{1,2,3}-*/` | Intentos descartados (ver tabla anterior). Solo se versionan los archivos que prueban cada problema. |

### Evidencias excluidas del repositorio

Todas se conservan en la copia local de trabajo. El repositorio las excluye mediante [`.gitignore`](.gitignore):

| Excluido | Motivo | Qué respalda lo mismo en el repositorio |
|---|---|---|
| `evidencias/00-compose-config-resuelto.yml` | Contiene rutas absolutas del equipo local (`C:\Users\…`). Se regenera con `docker compose config`. | `01-validacion-nginx-t.txt` y el propio `docker-compose.yml` |
| `intento-1-host-docker-internal/`: A-run1, A-run3, B-run1, B-run3, `*-estado`, `*-recursos`, `01-entorno`, `99-restauracion` | Corridas sin el problema que motivó el descarte, o duplicadas | Se versionan `A-run2.*` y `B-run2.*` (corridas colgadas) y `B-calentamiento.*` (detección de ~22 s) |
| `intento-2-ip-reutilizada/`: todo salvo dos `.meta` | Corridas A válidas pero repetidas; resúmenes de un escenario B falseado | Se versionan `B-calentamiento.meta` y `B-run1.meta` (`111: Connection refused` contra la IP reutilizada) |
| `intento-3-sin-deteccion/`: todo salvo calentamiento y run1 de B | Duplicados | Se versionan `B-calentamiento.*` (aborto con 0 respuestas) y `B-run1.*` (13 req/s y 10 errores de Nginx) |

En total se excluyen 59 archivos (~40 KB). Ningún resultado definitivo ni el diagnóstico de disponibilidad depende de los archivos excluidos.

## Diferencias con la guía

`app.py`, `Dockerfile` y las tres configuraciones de Nginx son **idénticos a la guía**. En `docker-compose.yml` hay tres cambios:

1. **`name: lab7-scalability`:** proyecto propio; la red queda separada de los recursos `votaciones_*`.
2. **`hostname: backend_N`:** sin esto, `instance` es el ID del contenedor; con él coincide con §9.1 y §9.2.
3. **`${NGINX_CONF:-nginx.round-robin.conf}`:** equivale por defecto a la línea de la guía y permite cambiar de algoritmo sin editar el archivo.

En §9.4 se usa `ab -l` y el generador corre en contenedor. Los motivos están en la metodología.

## Problemas encontrados y soluciones

| Problema | Causa | Solución |
|---|---|---|
| `instance` devolvía `21c88b4970ac`… | `container_name` no cambia el hostname; Docker usa el ID corto del contenedor | `hostname: backend_N` en el compose ([04](evidencias/04-problema-hostname-id-contenedor.txt)) |
| Los conteos no distinguen `least_conn` de Round Robin | Retardos con la misma distribución en todas las réplicas | Estimación desde el cliente con `check_least_conn.py` (con sus limitaciones) |
| La réplica reiniciada no recibe tráfico de inmediato | `fail_timeout=10s` por defecto | Esperar más de 10 s. Documentado; no se cambió la configuración de la guía. |
| Peticiones de 3 s a 60 s al caer una réplica | Detección pasiva: la conexión a la IP caída espera hasta `Host is unreachable` o `proxy_connect_timeout` | Documentado. Se mitigaría con un `proxy_connect_timeout` corto o con chequeos activos; no se aplica para no alterar la guía. |
| `ab` marca falsos fallos | La longitud del JSON varía | `ab -l` |
| Corridas de `ab` colgadas vía `host.docker.internal` | Reenvío de puertos de Docker Desktop | Generador en la red del laboratorio (intento 1) |
| El generador heredó la IP de `backend_3` | Docker reasigna IPs libres; Nginx guarda la IP resuelta al arrancar | Un único generador creado antes de detener la réplica (intento 2) |
| `python3` no funciona en Windows; `curl` en PowerShell no es curl | Alias de Microsoft Store; alias de `Invoke-WebRequest` | Usar `python` y `curl.exe` |

El puerto 80 estaba libre y no hubo conflicto: ningún contenedor de Votaciones en ejecución ni otro proceso escuchando en el 80.

## Limitaciones

- Todo corre en un solo equipo: el escalamiento es lógico (3 procesos en la misma VM), no físico.
- Un solo cliente: IP Hash no puede mostrar el reparto entre clientes, y `check_least_conn.py` es una estimación externa.
- A y B no se intercalaron (B siempre después de A), y cada corrida B incluye una petición de prueba de Nginx. La comparación de capacidad sin ese efecto es una estimación.
- §9.4 son 3 corridas cortas (~5,6 s) por escenario, con el host cargado al 73 %; sirve para comparar A con B en estas condiciones, no para caracterizar capacidad.
- No se buscó el punto de saturación (fuera del objetivo de la guía).

<!--
BORRADOR del entregable del Laboratorio 7 (guía, §10).
Antes de exportar a PDF:
  1. Renombrar a l7_<equipo>.md (y el PDF a l7_<equipo>.pdf).
  2. Completar los campos marcados [POR COMPLETAR].
  3. Insertar las vistas C&C y de despliegue en las secciones 5.1 y 5.2.
  4. Comprobar que el exportador a PDF renderiza la gráfica SVG (grafica-ab.svg).
-->

# Laboratorio 7 — Scalability

**Universidad Nacional de Colombia** · Facultad de Ingeniería
**Arquitectura de Software** · 2026-II · Profesor Jeisson Andrés Vergara Vargas

| Dato | Información |
|---|---|
| Laboratorio | 7 — Scalability (escalamiento horizontal y balanceo de carga) |
| Equipo | **[POR COMPLETAR: código del equipo, p. ej. 1a, 2b…]** |
| Fecha de entrega | 30 de noviembre de 2026 |
| Repositorio | [github.com/ccelyo/Votaciones](https://github.com/ccelyo/Votaciones), rama `lab7/scalability` |
| Implementación | `scaling-patterns/` · Documentación y evidencias: `docs/lab7-scalability/` |

### Integrantes

| Nombre completo |
|---|
| **[POR COMPLETAR]** |
| **[POR COMPLETAR]** |
| **[POR COMPLETAR]** |

---

## 1. Objetivo

Construir y desplegar un sistema que muestre el **escalamiento horizontal** como estrategia para mejorar los atributos de **desempeño** y **disponibilidad**:
- replicando un servicio *stateless* con Docker Compose;
- repartiendo las peticiones con Nginx como balanceador de carga, con tres algoritmos (Round Robin, Least Connections e IP Hash);
- exponiendo en cada respuesta la réplica que la atendió.

## 2. Implementación

El sistema está aislado del proyecto principal del repositorio: tiene su propio proyecto Compose (`lab7-scalability`), su propia red y ningún volumen.

| Elemento | Implementación |
|---|---|
| Servicio replicado | `backend/app.py` (Flask), copiado de la guía. `GET /api/hello` espera un tiempo aleatorio de 50–300 ms y responde `{instance, message, processing_ms}`. `GET /api/status` responde `{instance, status}`. No guarda estado entre peticiones. |
| Réplicas | Tres servicios Compose idénticos, `backend_1`, `backend_2` y `backend_3`, construidos con el mismo `Dockerfile`. No publican puertos. |
| Balanceador | `load-balancer` (`nginx:alpine`), único contenedor con puerto publicado (80). Hay tres configuraciones, una por algoritmo, que solo difieren en la directiva del bloque `upstream`. |
| Red | `lab7-scalability_backend-net`, de tipo *bridge*, compartida solo por los cuatro contenedores. |

Respecto a la guía hay tres ajustes, todos en `docker-compose.yml`:
1. **`name: lab7-scalability`**, para no compartir recursos con el sistema principal.
2. **`hostname: backend_N`.** Sin él, `socket.gethostname()` devuelve el ID del contenedor en lugar de `backend_N` ([evidencia](evidencias/04-problema-hostname-id-contenedor.txt)).
3. **`${NGINX_CONF:-nginx.round-robin.conf}` en la línea del volumen.** Por defecto equivale a la línea de la guía y permite cambiar de algoritmo sin editar el archivo.

## 3. Tecnologías

| Tecnología | Versión | Uso |
|---|---|---|
| Python / Flask | 3.11.18 / 3.1.3 | Servicio replicado (servidor de desarrollo multihilo) |
| Nginx | 1.31.10 (`nginx:alpine`) | Balanceador de carga y proxy inverso |
| Docker Engine / Compose | 29.9.2 / v5.6.1 (Docker Desktop, VM WSL 2) | Construcción, despliegue y red |
| curl, Bash, Python (biblioteca estándar) | 8.17 / Git Bash / 3.13 | Pruebas funcionales |
| ApacheBench | 2.3 (`httpd:2.4-alpine`) | Prueba de carga (§9.4) |

## 4. Escalabilidad horizontal y balanceo de carga

**Escalar horizontalmente** significa aumentar la capacidad añadiendo instancias idénticas de un componente, en lugar de dar más recursos a una sola (escalado vertical). Es posible porque el servicio es *stateless*: ninguna réplica guarda sesión, así que cualquiera puede atender cualquier petición.

El balanceador es el **único punto de entrada**. Recibe cada petición en `:80` y la reenvía, por HTTP/1.1 al puerto 5000, a una de las réplicas del `upstream backend_pool`:

| Algoritmo | Directiva | Criterio de elección |
|---|---|---|
| Round Robin | (ninguna, es el valor por defecto) | Rotación estricta 1 → 2 → 3 → 1… |
| Least Connections | `least_conn` | La réplica con menos conexiones activas en ese momento |
| IP Hash | `ip_hash` | Un hash de la IP del cliente; el mismo cliente va siempre a la misma réplica |

El algoritmo se cambia recreando solo el balanceador (§8.3), sin detener las réplicas: `docker compose up -d --no-deps load-balancer`.

**Tácticas arquitectónicas aplicadas** (Bass, Clements y Kazman):
- *Desempeño:* **mantener múltiples copias de cómputo** (las réplicas) y una **política de planificación** de recursos (el algoritmo del balanceador).
- *Disponibilidad:* **redundancia activa** (las tres réplicas atienden tráfico a la vez) y **reintento** (Nginx reenvía a otra réplica la petición cuya conexión falla).

La **detección de fallos es pasiva**. Nginx OSS no hace *health checks* activos: no hay *ping/echo* ni *heartbeat* hacia las réplicas. Solo concluye que una réplica falló cuando una petición real no logra conectarse a ella.

## 5. Vistas arquitectónicas

Los datos de los componentes, conectores, red, puertos y despliegues con 3 y 2 réplicas están en [`datos-vistas-arquitectura.md`](datos-vistas-arquitectura.md).

### 5.1 Vista de componentes y conectores (C&C)

> **[ESPACIO RESERVADO: vista C&C]**
> Debe mostrar: cliente → `load-balancer` (HTTP :80) → `backend_1..3` (HTTP/1.1 :5000), con la réplica como componente replicado ×3 y el conector de balanceo.

<!-- ![Vista C&C del Laboratorio 7](./cc-view-l7.svg) -->

### 5.2 Vista de despliegue

> **[ESPACIO RESERVADO: vista de despliegue]**
> Debe mostrar: equipo físico → Docker Desktop (VM WSL 2) → red `lab7-scalability_backend-net` con los 4 contenedores; solo `:80` publicado; despliegue con 3 réplicas y con 2.

<!-- ![Vista de despliegue del Laboratorio 7](./deployment-view-l7.svg) -->

## 6. Metodología y condiciones de las pruebas

| | |
|---|---|
| Equipo | Portátil Intel Core i5-12450H (8 núcleos / 12 hilos), 15,7 GB RAM, Windows 11 Pro, conectado a la corriente |
| Entorno Docker | Docker Desktop, VM WSL 2 con 12 vCPU y 7,6 GiB |
| Ubicación | **Cliente, generador de carga, balanceador y réplicas en el mismo equipo físico.** Las réplicas no aportan hardware adicional. |
| Carga previa | CPU media del host del 73 % al iniciar la prueba de carga. Ningún otro contenedor en ejecución. |
| Fecha | 29 de noviembre de 2026 |

- **Pruebas funcionales** (§8 y §9): script [`run-functional-tests.sh`](run-functional-tests.sh), ejecutado 4 veces con resultados cualitativamente idénticos. Se citan los de la última ejecución.
- **Prueba de carga** (§9.4): `ab -l -n 300 -c 10 http://load-balancer/api/hello`.
  - **Generador:** un contenedor temporal `httpd:2.4-alpine` unido a la red del laboratorio solo durante la prueba. El destino es siempre Nginx, nunca un backend.
  - **`-l`:** el JSON mide 87 u 88 bytes según `processing_ms`. Sin esta opción, `ab` contó como fallidas 6 de 30 respuestas, todas `200` ([evidencia](evidencias/ab/00-sin-l-justificacion.txt)).
  - **Algoritmo:** Round Robin.
  - **Escenario A**, 3 réplicas: calentamiento de 50 peticiones (descartado) y 3 corridas.
  - **Escenario B**, `docker compose stop backend_3`: primero una **fase de detección** (descartada), que termina cuando Nginx registra la caída; luego calentamiento y 3 corridas.
- **Medido vs. estimado.** Todos los valores de las tablas son medidos (salida de `ab`, logs de Nginx y de Flask), salvo los que se rotulan explícitamente como **estimación**.

## 7. Evidencias de los tres algoritmos

**Round Robin** ([12](evidencias/12-round-robin.txt)). 9 peticiones secuenciales siguen una rotación estricta:

```
backend_3  backend_1  backend_2  backend_3  backend_1  backend_2  backend_3  backend_1  backend_2
```

Con 300 peticiones y concurrencia 10, el reparto fue exactamente **100 / 100 / 100**.

**Least Connections** ([13](evidencias/13-least-conn.txt), [17](evidencias/17-least-conn-vs-round-robin.txt)):
- Sin concurrencia, todas las réplicas tienen 0 conexiones y `least_conn` desempata en rotación.
- Con concurrencia 10, el reparto total (99 / 98 / 103) no lo distingue de Round Robin, porque los retardos de las tres réplicas siguen la misma distribución.
- Para observar el criterio se usó [`check_least_conn.py`](check_least_conn.py). Estima, **desde el cliente**, cuántas peticiones tenía en curso cada réplica en el instante de cada envío.
- **No es una medición interna de Nginx.** Nginx OSS no expone ese contador. El intervalo medido en el cliente es más largo que el de Nginx, y los empates cuentan como acierto.

| Algoritmo (3 corridas × 300, c = 10) | **Estimación**: peticiones enviadas a la réplica con menos peticiones en curso |
|---|---|
| Round Robin | 72,0 % · 64,7 % · 68,7 % |
| Least Connections | 93,7 % · 91,7 % · 91,3 % |

La diferencia, repetida en las 4 ejecuciones, es **coherente** con una elección según la carga. No es una tasa de acierto exacta.

**IP Hash** ([14](evidencias/14-ip-hash.txt)). Las 6 peticiones secuenciales y las 60 concurrentes del mismo cliente fueron a **`backend_3`**. Con IPv4, `ip_hash` usa los tres primeros octetos de la IP, y todo el tráfico del host llega como `172.19.0.1`. Por eso el reparto entre clientes distintos no es observable desde un solo equipo.

## 8. Caída, recuperación y aislamiento

**Aislamiento** (§9.5, [15](evidencias/15-aislamiento.txt)):

```
$ curl http://localhost:5000/api/status
curl: (7) Failed to connect to localhost port 5000 after 2265 ms: Could not connect to server
```

Ningún backend publica puertos. La red contiene solo los 4 contenedores del laboratorio.

**Caída** (§8.1, [16](evidencias/16-tolerancia-fallos.txt)). Con `backend_3` detenido, las 6 peticiones secuenciales y 60 concurrentes respondieron `200`. Una tardó 3,34 s: Nginx intentó la réplica caída, registró `connect() failed (113: Host is unreachable)` y reenvió la petición a otra.

```
backend_1 200 0.076230
backend_2 200 0.137570
backend_1 200 3.337758
backend_2 200 0.297744
```

**Recuperación** (§8.2). Tras `docker compose start backend_3`, las 9 peticiones inmediatas no llegaron a `backend_3`. Nginx lo excluye durante `fail_timeout` (10 s por defecto). Repitiendo 12 s después, volvió a la rotación.

**Coste de la detección pasiva** ([diagnóstico](evidencias/ab/diagnostico-deteccion.txt)). Mientras Nginx no registra el primer fallo, sigue enviando peticiones a la réplica caída. Esas peticiones esperan hasta que el kernel devuelve `Host is unreachable` (3 s y ~22 s observados) o hasta que vence `proxy_connect_timeout` (60 s por defecto).
- En una prueba aislada, 10 peticiones quedaron atrapadas 60 s, ocuparon las 10 conexiones del cliente y **el servicio no entregó ninguna respuesta durante ~58 s**. Después, las 50 terminaron en `200`.
- La prueba §8.1 de arriba tuvo una detección rápida (~3 s).

Por tanto, la caída de una réplica no produjo errores HTTP, pero la **recuperación fue con demora y no transparente**. Un cliente que espere menos de 60 s sí habría visto errores.

## 9. Comparación de rendimiento: 3 réplicas vs. 2

ApacheBench reporta dos métricas *Time per request*, con significados distintos:
- **«Time per request (mean)»** = concurrencia × tiempo total / peticiones. Es el tiempo medio por petición visto por cada uno de los 10 clientes concurrentes. Ejemplo A-run1: 10 × 5 496 ms / 300 = 183,2 ms.
- **«Time per request (mean, across all concurrent requests)»** = tiempo total / peticiones = 1 / throughput. Ejemplo A-run1: 18,32 ms.

Las tablas usan la primera.

**Resultados medidos por corrida** ([salidas originales de `ab`](evidencias/ab/), [resumen](evidencias/ab/resumen.md)):

| Corrida | Completadas | Fallidas | No 2xx | req/s | Time per request (mean), ms | p50 | p95 | p99 | Máx. (ms) | Tiempo total (s) | Peticiones por réplica (log) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A-run1 | 300 | 0 | 0 | 54,59 | 183,19 | 174 | 291 | 301 | 310 | 5,496 | 100/100/100 |
| A-run2 | 300 | 0 | 0 | 53,90 | 185,52 | 179 | 287 | 299 | 300 | 5,566 | 100/100/100 |
| A-run3 | 300 | 0 | 0 | 52,63 | 190,00 | 187 | 291 | 300 | 301 | 5,700 | 100/100/100 |
| B-run1 | 300 | 0 | 0 | 49,54 | 201,87 | 181 | 295 | 302 | 3 174 | 6,056 | 150/150/0 |
| B-run2 | 300 | 0 | 0 | 49,88 | 200,47 | 186 | 292 | 302 | 3 344 | 6,014 | 150/150/0 |
| B-run3 | 300 | 0 | 0 | 52,94 | 188,91 | 164 | 286 | 300 | 3 331 | 5,667 | 150/150/0 |

**Resumen medido** (media de 3 corridas):

| Métrica | A · 3 réplicas | B · 2 réplicas | B vs A |
|---|---:|---:|---:|
| Throughput (req/s) | 53,71 | 50,79 | −5,4 % |
| Time per request (mean), ms | 186,2 | 197,1 | +5,8 % |
| p50 / p95 / p99 (ms) | 180 / 290 / 300 | 177 / 291 / 301 | ≈ 0 % |
| Máximo (ms) | 304 | 3 283 | ×10,8 |
| CPU por réplica (`docker stats`) | 3–6 % | 6–8 % | — |

![Throughput por corrida y latencias medias, escenarios A y B](grafica-ab.svg)

**El máximo de B y su efecto.** Aun con la caída ya detectada, en cada corrida B Nginx volvió a probar `backend_3` una vez. Es el mecanismo pasivo: tras cada fallo aparta la réplica durante `fail_timeout` (10 s), y al vencer el plazo la prueba con una petición, que vuelve a fallar a los ~3,2 s (`113`). Como las corridas empezaban cada ~13–14 s, cada una comenzó con el plazo vencido. Esa petición es el máximo de 3,2–3,3 s.

**Estimación** del efecto: a partir de la latencia media real que reporta `ab` («Connection Times, Total»), descontando ese único reintento por corrida:
- throughput de B ≈ **53,6 req/s**, frente a 53,71 medidos en A;
- latencia media de B ≈ **175 ms**, frente a 180 ms medidos en A.

Es una estimación, no una medición: `ab` no guarda la latencia de cada petición. Las corridas A y B **no son plenamente comparables**: B incluye ese reintento, se ejecutó siempre después de A y la carga del host no estaba controlada.

## 10. Análisis arquitectónico

**Desempeño.** Con esta carga, la tercera réplica **no mejoró** el desempeño de forma demostrable. Mediana y percentiles coinciden, los rangos de throughput se solapan, y la diferencia media se explica por el reintento de Nginx (estimación de la sección 9). Las razones son de arquitectura y de método, no de la táctica en sí:
1. **Carga de lazo cerrado.** `ab -c 10` mantiene 10 peticiones en vuelo. Por la ley de Little, el throughput ≈ 10 / 0,186 s ≈ 53,7 req/s, el valor medido. Lo limita el cliente, no la capacidad del sistema.
2. **El tiempo de servicio es casi todo un `sleep`.** No consume CPU, y Flask atiende en paralelo con hilos. Ninguna réplica se saturó: usaron un 3–8 % de CPU.
3. **Recursos compartidos.** Las réplicas corren en la misma VM y el mismo equipo físico que el generador. El beneficio *k × N* de la guía (§2.3) supone que una réplica individual se satura, o réplicas en nodos distintos. Ninguna de las dos condiciones se dio.

**Disponibilidad.** La redundancia activa sí cumplió su función: con una réplica caída, 0 peticiones fallidas y 0 respuestas no 2xx en 900 peticiones medidas. Sus límites, en esta arquitectura:
- **Detección pasiva sin health check activo**, con un coste de 3 a 60 s por petición afectada mientras no se detecta la caída (sección 8), y una petición lenta cada vez que vence `fail_timeout`.
- **Reincorporación demorada:** requiere que venza `fail_timeout`.
- **Punto único de fallo:** el balanceador es una sola instancia y la única entrada. Si cae, el servicio queda inaccesible aunque las réplicas estén sanas.
- **Resolución de nombres solo al arrancar:** Nginx resuelve `backend_N` una vez. Durante las pruebas, un contenedor nuevo recibió la IP de la réplica detenida y Nginx le envió el tráfico de esa réplica. Una réplica que vuelva con otra IP no sería alcanzable hasta recrear el balanceador.

**Estado y afinidad.** El escalado es posible porque el servicio no guarda estado. IP Hash introduce afinidad (*sticky sessions*), útil si hubiera estado de sesión local, pero puede desequilibrar la carga: aquí, un solo cliente envió el 100 % del tráfico a una réplica.

**Elasticidad.** El escalado es manual y estático. Una cuarta réplica exige declararla en Compose **y** añadirla a las tres configuraciones de Nginx. No hay descubrimiento de servicios ni autoescalado.

## 11. Limitaciones

- Todo se ejecutó en un único equipo físico, ya cargado (73 % de CPU), con el generador compartiendo recursos con el sistema.
- Prueba de carga corta: 3 corridas de ~5,6 s por escenario, con una sola concurrencia (10) y escenarios no intercalados. Sirve para comparar A con B en estas condiciones, no para caracterizar la capacidad. No se buscó el punto de saturación.
- Un único cliente: IP Hash no se puede observar entre clientes distintos, y el comportamiento de `least_conn` solo se estimó desde el cliente.
- La duración de la detección de una caída (3–60 s) dependió de condiciones del kernel y de la red que no se controlaron.

## 12. Conclusiones

1. Se desplegaron tres réplicas idénticas de un servicio *stateless* detrás de Nginx, accesibles solo a través del balanceador. Los tres algoritmos se observaron en la práctica: rotación estricta en Round Robin, preferencia (estimada) por la réplica menos ocupada en Least Connections y afinidad por cliente en IP Hash.
2. La redundancia mantuvo el servicio sin errores HTTP al perder una réplica, pero con una **recuperación demorada**. La detección pasiva de Nginx dejó peticiones esperando hasta 60 s y, en un caso, ~58 s sin respuestas.
3. Con la carga de la guía (300 peticiones, concurrencia 10), **3 réplicas no rinden mejor que 2**. La carga no satura ni una réplica y todas comparten el mismo hardware. Para evidenciar la ganancia de capacidad haría falta una carga que sature cada instancia y réplicas en nodos distintos.
4. El balanceador es el punto único de entrada y de fallo. Junto con la detección pasiva y el escalado manual, es la principal limitación para la disponibilidad en esta arquitectura.

---

**Anexo — evidencias** (en `docs/lab7-scalability/evidencias/`): `10`–`17` pruebas funcionales; `ab/A-run*.txt` y `ab/B-run*.txt` salidas originales de ApacheBench; `ab/*.meta` errores de Nginx y peticiones por réplica; `ab/01-entorno.txt` entorno; `ab/diagnostico-deteccion.txt` detección de la caída. El procedimiento completo de reproducción está en [`README.md`](README.md).

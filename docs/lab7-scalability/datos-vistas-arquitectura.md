# Lab 7: datos para las vistas arquitectónicas

Insumos para elaborar las vistas **C&C** y de **despliegue** del Laboratorio 7. No contiene diagramas. Los datos son los observados en el despliegue del 29-11-2026; las evidencias están en [`evidencias/`](evidencias/), sobre todo `10-estado-despliegue.txt`, `15-aislamiento.txt` y `ab/{A,B}-estado.txt`.

## Componentes en ejecución

| Componente | Tipo | Instancias | Responsabilidad |
|---|---|---|---|
| Cliente | Externo (curl, navegador, ApacheBench) | — | Envía `GET /api/hello` y `GET /api/status` a `http://localhost`. |
| `load-balancer` | Balanceador de carga / proxy inverso (Nginx 1.31.10) | 1 | Único punto de entrada. Recibe `/api/*` y lo reenvía a una réplica del `upstream backend_pool` según el algoritmo montado (Round Robin, `least_conn` o `ip_hash`). Detecta fallos solo de forma pasiva. No guarda estado de aplicación. |
| `backend` | Servicio *stateless* (Python 3.11 + Flask 3.1, servidor multihilo) | 3 réplicas idénticas: `backend_1`, `backend_2`, `backend_3` | `/api/hello`: espera 50–300 ms aleatorios y responde `{instance, message, processing_ms}`. `/api/status`: responde `{instance, status:"healthy"}`. `instance` es el hostname de la réplica. Sin sesión, base de datos ni estado compartido. |

## Conectores y protocolos

| Conector | De → a | Protocolo | Detalle |
|---|---|---|---|
| Petición del cliente | Cliente → `load-balancer` | HTTP/1.x sobre TCP 80 | Síncrono, petición/respuesta, JSON. Solo `location /api/` se reenvía. |
| Reenvío balanceado | `load-balancer` → `backend_N` | HTTP/1.1 sobre TCP 5000 | Síncrono. `proxy_pass http://backend_pool` con cabeceras `Host` y `X-Real-IP`. Una conexión nueva por petición (sin `keepalive`). El destino se elige según el algoritmo. |
| Resolución de nombres | `load-balancer` → DNS interno de Docker | DNS | `backend_1..3` se resuelven **una vez, al arrancar Nginx**. |

## Host y contenedores (despliegue)

| Nodo / entorno | Contenido |
|---|---|
| Equipo físico | Portátil Windows 11 Pro (Intel i5-12450H, 8 núcleos / 12 hilos, 15,7 GB) |
| Entorno de ejecución | Docker Desktop: VM Linux WSL 2 (12 vCPU, 7,6 GiB), Docker Engine 29.9.2, Docker Compose v5.6.1 |
| Proyecto Compose | `lab7-scalability`, en `scaling-patterns/docker-compose.yml` |

| Contenedor | Imagen | Hostname | IP | Puertos |
|---|---|---|---|---|
| `load-balancer` | `nginx:alpine` | ID del contenedor | 172.19.0.5 | publica `0.0.0.0:80→80` y `[::]:80→80` |
| `backend_1` | `lab7-scalability-backend_1` (build `./backend`) | `backend_1` | 172.19.0.4 | 5000 solo interno |
| `backend_2` | `lab7-scalability-backend_2` (build `./backend`) | `backend_2` | 172.19.0.2 | 5000 solo interno |
| `backend_3` | `lab7-scalability-backend_3` (build `./backend`) | `backend_3` | 172.19.0.3 | 5000 solo interno |

Las IPs son dinámicas: pueden cambiar en otro equipo o tras recrear contenedores. Las tres imágenes de backend salen del mismo `Dockerfile` y del mismo `app.py`.

## Red Docker y puertos

- **Red:** `lab7-scalability_backend-net`, driver `bridge`, subred 172.19.0.0/16, gateway 172.19.0.1. Sus únicos miembros son los 4 contenedores. No comparte redes ni volúmenes con el sistema Votaciones.
- **Puerto expuesto al host:** solo el **80**, por `load-balancer`.
- **Puerto 5000:** cada backend escucha en él dentro de la red. No está publicado, y `curl http://localhost:5000` desde el host falla con *Could not connect*.
- Nginx ve el tráfico del host con origen `172.19.0.1` (NAT de Docker Desktop).

## Relaciones

```
Cliente ──HTTP :80──▶ load-balancer ──HTTP :5000──▶ { backend_1 | backend_2 | backend_3 }
```

- Muchos a uno: todos los clientes entran por `load-balancer`.
- Uno a muchos: `load-balancer` elige **una** réplica por petición. Las réplicas no se comunican entre sí.
- Dependencia de arranque: `load-balancer` `depends_on` las 3 réplicas, porque necesita resolver sus nombres al iniciar.
- Algoritmos: Round Robin rota estrictamente (100/100/100 en 300 peticiones); `least_conn` elige según las conexiones activas; `ip_hash` fija cada cliente (los tres primeros octetos de su IP) a una réplica.

## Diferencias entre 3 y 2 réplicas

| Aspecto | 3 réplicas (escenario A) | 2 réplicas (escenario B: `docker compose stop backend_3`) |
|---|---|---|
| Contenedores en ejecución | 4 | 3. `backend_3` queda detenido (no se elimina) y sin IP en la red. |
| `upstream backend_pool` | 3 servidores, todos elegibles | **Los mismos 3 servidores en la configuración.** Nginx marca `backend_3` como no disponible tras el primer fallo de conexión. |
| Reparto Round Robin (300 peticiones) | 100 / 100 / 100 | 150 / 150 / 0 |
| Disponibilidad para el cliente | 0 fallos | Sin errores HTTP (Nginx reintenta en otra réplica), pero **con recuperación demorada**: antes de la detección hubo peticiones colgadas de 3 a 60 s y, en un diagnóstico, **~58 s sin ninguna respuesta**. Después, una petición de prueba hacia `backend_3` (~3,2 s) cada vez que vence `fail_timeout` (10 s). |
| Desempeño con `ab -c 10` | 53,7 req/s, p95 290 ms | 50,8 req/s, p95 291 ms (ver README: no hay diferencia de capacidad con esta carga) |
| Vuelta a 3 | — | `docker compose start backend_3`. Recibe tráfico de nuevo cuando vence `fail_timeout` (10 s). |

## Cómo funciona el escalamiento horizontal aquí

- **Escalar = añadir réplicas idénticas del mismo servicio *stateless*** detrás del balanceador; no se dan más recursos a una sola instancia. Como ninguna réplica guarda sesión, cualquiera puede atender cualquier petición.
- **El escalado es estático y manual:**
  - cada réplica es un servicio con nombre propio en el compose (`backend_1..3`);
  - para añadir una cuarta hay que declararla en `docker-compose.yml` **y** añadir `server backend_4:5000;` en las configuraciones de Nginx, y luego recrear el balanceador;
  - no hay autoescalado ni descubrimiento dinámico de servicios.
- **Reducir o recuperar capacidad** (`stop` / `start` de una réplica) no requiere tocar la configuración. Nginx deja de usar la réplica solo después de que falle una conexión real hacia ella (demora observada de 3 a 60 s). Además, la vuelve a probar con una petición cada vez que vence `fail_timeout`, aunque siga caída.
- **Cambiar de algoritmo** solo recrea `load-balancer`; las réplicas siguen en ejecución.
- **Toda la infraestructura está en un mismo equipo.** El beneficio de capacidad *k × N* (§2.3 de la guía) exigiría réplicas en nodos distintos o una réplica saturada. En la prueba §9.4 no se observó mejora de throughput con 3 réplicas frente a 2, porque la carga (`ab -c 10`) no satura ni una réplica.

## Punto único de entrada y limitaciones de disponibilidad

- **`load-balancer` es un punto único de fallo:**
  - hay una sola instancia y nada la reemplaza;
  - si cae, el servicio completo deja de estar disponible aunque las 3 réplicas sigan sanas, porque los backends no son accesibles desde fuera.
- **Detección de fallos solo pasiva** (`max_fails=1`, `fail_timeout=10s` y `proxy_connect_timeout=60s`, todos por defecto):
  - Nginx no comprueba la salud de las réplicas por su cuenta. Se entera de que una cayó cuando falla una petición real.
  - Hasta entonces, las peticiones enviadas a la réplica caída esperan hasta `Host is unreachable` (3–22 s observados) o hasta el timeout de conexión (60 s observados). Después se reintentan en otra réplica.
  - Con un cliente de concurrencia fija, eso dejó el throughput en **0 durante ~58 s** en el diagnóstico.
- **Nginx resuelve los nombres al arrancar.** Si una réplica vuelve con otra IP, o si otro contenedor ocupa la IP de una réplica caída (ocurrió con el generador de carga, ver intento 2 en el README), Nginx enviará tráfico a una dirección equivocada hasta que se recree.
- **La reincorporación no es inmediata:** hay que esperar a que venza `fail_timeout`.
- **Recursos compartidos:** las 3 réplicas corren en la misma VM y el mismo equipo físico. Un fallo del host, de Docker Desktop o de la red bridge afecta a todas a la vez.

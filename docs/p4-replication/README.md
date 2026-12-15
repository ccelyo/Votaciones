# Prototipo 4 · C1 Replication (Warm Spare): PostgreSQL de Auth y Census

Identity guarda sus datos en dos bases PostgreSQL: **Auth** (`postgres`: usuarios,
sesiones, retos MFA y elecciones) y **Census** (`postgres-census`: padrón y credenciales
emitidas). Hasta el Prototipo 3 cada una era un único contenedor: si se caía, nadie podía
iniciar sesión ni votar. Ahora cada base tiene una **réplica en *streaming replication*** que
recibe el WAL del primario en tiempo real y queda lista para tomar su lugar.

## Escenario

| Parte | Descripción |
|---|---|
| **Fuente** | Falla de infraestructura: el contenedor del primario muere (proceso caído, nodo apagado o disco dañado) |
| **Estímulo** | El primario de Auth (`postgres`) y el de Census (`postgres-census`) dejan de responder de forma abrupta (`docker compose kill`, sin apagado ordenado) durante una jornada electoral |
| **Artefacto** | Bases PostgreSQL de Auth y Census, sus réplicas `postgres-replica` y `postgres-census-replica`, e Identity (`identity-1..3`) |
| **Entorno** | Operación normal con usuarios autenticados y sesiones activas |
| **Respuesta** | El operador ejecuta el *failover*: el primario caído queda aislado, la réplica se registra como nuevo primario y se promueve. Identity se reconecta sola al nodo promovido, sin reiniciarse ni cambiar su configuración. Las sesiones abiertas antes de la falla siguen siendo válidas y el login vuelve a funcionar. El nodo caído, al volver, se reincorpora como réplica |
| **Medida** | **RTO < 10 s**: medido, **≈ 3 s** desde la caída hasta que Identity vuelve a responder 200 (`GET /api/auth/me`) y **≈ 5 s** hasta el primer login (la sonda de login es cada 4 s). El script de failover tarda **≈ 2 s** para los dos clústeres; el resto es lo que tarda el operador en reaccionar. **RPO = 0** para los commits confirmados antes de la caída (la fila testigo sigue en el nodo promovido). **0 cambios** de configuración o reinicios en Identity. **0 sesiones perdidas** |

Los números son de [`resultados.txt`](resultados.txt) (corrida de `demo_failover.py` del 13 de diciembre
de 2026: **19 OK, 0 FALLA**). Línea de tiempo de `GET /api/auth/me` (una llamada cada 0,5 s)
desde la caída: `200×2 → 502×5 → 200×6`, o sea, 5 respuestas con error. En dos corridas, una en cada sentido (failover y *switchback*), el RTO de `/me` fue de 3,1 y 3,6 s.

## Tácticas

| Táctica (Bass et al.) | Cómo se aplica |
|---|---|
| **Recuperarse: *spare* (repuesto en caliente/templado)** | Cada base tiene un nodo de repuesto que recibe el WAL por *streaming* y mantiene los datos al día. Acepta solo lecturas (*hot standby*) hasta que se promueve |
| **Recuperarse: redundancia pasiva** | Solo el primario procesa escrituras; la réplica las aplica. Ante la falla, se promueve |
| **Detectar: *ping/echo*** | Identity usa `pool_pre_ping`: antes de cada uso comprueba la conexión, descarta las muertas y abre otras contra el nodo que acepte escrituras |
| **Prevenir: retirar de servicio (*removal from service*) / aislamiento** | El script detiene el primario viejo antes de promover (*fencing*) y registra el nuevo primario en un volumen compartido. Si el nodo viejo vuelve, su *entrypoint* lo lee y arranca como réplica, nunca como un segundo primario (*split-brain*) |
| **Reintroducir: resincronización de estado** | El primario que vuelve se pone al día con `pg_rewind` (solo copia lo que divergió) o, si no se puede, con una copia completa (`pg_basebackup`) |

## Patrón: Replication (Warm Spare)

- **Warm Spare.** La réplica está encendida, conectada y con los datos al día, pero no
  atiende escrituras hasta que se promueve. La promoción la dispara el operador con un script
  (no hay elección automática de líder): por eso es *warm* y no *hot*. Pasar a *hot spare*
  exigiría un gestor de clúster (Patroni, repmgr) con detección y quórum.
- **Los dos nodos son simétricos.** Los cuatro contenedores usan la imagen
  [`postgres-ha`](../../postgres-ha/). Quién es primario no está en el `docker-compose.yml`,
  sino en `/ha/<clúster>.primary` (volumen `pg-ha-state`). Así la demo se puede repetir en
  los dos sentidos (*failover* y *switchback*) sin editar nada.
- **Clientes con varios hosts (en vez de cambiar el `DATABASE_URL`).** La URL de Identity
  lista los dos nodos:

  ```
  postgresql://votaciones:…@/votaciones?host=postgres:5432&host=postgres-replica:5432&target_session_attrs=read-write&connect_timeout=2
  ```

  libpq (psycopg 3) prueba los hosts en orden y se queda con el que acepta escrituras. Antes
  de la promoción, la réplica se rechaza; después, es la única opción. Cambiar el
  `DATABASE_URL` habría obligado a recrear `identity-1..3`, con más tiempo sin servicio.

## Componentes y conexiones

```
identity-1..3 ──(identity-data-net 10.89.50.0/24, SQL)──► postgres ◄─── primario de Auth
                                                    └──► postgres-replica (hot standby)
                                                    ├──► postgres-census ◄─── primario de Census
                                                    └──► postgres-census-replica (hot standby)

postgres ◄──(pg-repl-net 10.89.77.0/24, WAL streaming)──► postgres-replica
postgres-census ◄──(pg-census-repl-net 10.89.81.0/24)──► postgres-census-replica
```

- La replicación va por una red propia de cada clúster. Los nodos se llaman con alias que
  solo existen en esa red (`postgres-repl`, `postgres-replica-repl`, …).
- `pg_hba.conf` solo permite conexiones de replicación del rol `replicator` desde esa
  subred. Census y Auth no se ven entre sí por la red de replicación.
- Las réplicas también están en `identity-data-net` porque Identity las usa cuando se promueven.
- Ningún nodo se publica en el host.

## Archivos

| Archivo | Qué hace |
|---|---|
| `postgres-ha/Dockerfile` | Imagen `postgres:16-alpine` + entrypoint; `wal_log_hints=on`, `wal_keep_size=256MB` |
| `postgres-ha/entrypoint-ha.sh` | Decide el rol al arrancar, clona la réplica (`pg_basebackup`), reincorpora al primario viejo (`pg_rewind`) y crea el rol `replicator` y la regla de `pg_hba.conf` (también sobre volúmenes que ya existían) |
| `postgres-ha/failover.py` | `status`, `auth`, `census`, `all` (failover) y `rejoin` |
| `docker-compose.yml` | Anclas `x-postgres-ha`, `x-pg-auth-env`, `x-pg-census-env`; los 4 nodos; redes `pg-repl-net` y `pg-census-repl-net`; `DATABASE_URL` con dos hosts |
| `docs/p4-replication/demo_failover.py` | La demo con medición de RTO y RPO; deja la salida en `resultados.txt` |

## Cómo verificarlo en la sustentación

```bash
docker compose up -d --build
python postgres-ha/failover.py status               # primario → réplica, streaming, retraso 0 bytes
python docs/p4-replication/demo_failover.py         # cae el primario → se promueve → login sigue funcionando
```

Paso a paso a mano:

```bash
docker compose kill postgres postgres-census         # cae el primario
python postgres-ha/failover.py all                   # se promueven las réplicas
# login en https://localhost:3000 (votante1 / prueba123 / 123456) → funciona
python postgres-ha/failover.py rejoin all            # el nodo caído vuelve como réplica
docker compose logs postgres | grep -E "postgres-ha|pg_rewind"
```

## Limitaciones

- **La detección y la promoción no son automáticas** (es un *warm spare*): el RTO incluye el
  tiempo que tarda el operador en reaccionar. La demo lo ejecuta apenas ve fallar las sondas.
- **Replicación asíncrona.** Un commit confirmado en el primario y todavía no enviado a la
  réplica se pierde si el primario cae en ese instante. En la demo el retraso es de 0 bytes, pero
  el RPO teórico no es 0. Con `synchronous_standby_names` sería 0, a cambio de latencia en
  cada escritura y de que el primario se bloquee si cae la réplica.
- **El *fencing* depende de Docker** (`docker stop`). Si el primario quedara vivo pero
  aislado en la red, el script no podría detenerlo. En producción se usaría un mecanismo
  externo (STONITH o la API del proveedor).
- **La replicación no va cifrada con TLS**, igual que el tráfico Identity → PostgreSQL de
  hoy. Viaja por redes internas dedicadas. Cifrarla exige montar el certificado de
  `postgres-replica` (ya lo emite `security/dev-certs`) con permisos `0600`.
- **El estado de quién es primario vive en un volumen local** (`pg-ha-state`). Sirve porque
  todo corre en un solo host Docker; en varios hosts haría falta un almacén distribuido
  (etcd, Consul).
- El padrón (Census) se verifica por SQL: en la base de la demo no había elecciones, así que
  `GET /api/identity/elections/{id}/voters` no se pudo probar por HTTP. Login y sesiones
  (Auth) sí se prueban de punta a punta por HTTPS.
- Durante la falla el login responde error: el sistema no cambia de modo degradado (por
  ejemplo, a solo lectura) mientras no se promueva la réplica.

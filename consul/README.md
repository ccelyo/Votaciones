# Service Discovery con Consul (Prototipo 4, confiabilidad 2)

Cada réplica de Gateway e Identity se registra en Consul. Consul vigila su salud con un health check HTTPS. Los balanceadores `lb-gateway` y `lb-identity` solo envían tráfico a las instancias sanas.

```
                       registro (PUT /v1/agent/service/register, mTLS)
  gateway-N-reg ─────────────────────────────────────────────┐
  (sidecar en la red de gateway-N)                           ▼
                                                        ┌─────────┐
  gateway-N  ◀──── health check HTTPS GET /healthz ──── │ consul  │ 10.89.75.2
                   cada 2 s, cert. `consul`             └─────────┘
                                                             │ watch: service "gateway|passing"
  WAF / Platform ──▶ lb-gateway (nginx L4, least_conn) ◀─────┘ consul-template reescribe el
                         │                                     upstream y recarga nginx (SIGHUP)
                         └──▶ solo las réplicas en passing
```

| Pieza | Archivo | Qué hace |
|---|---|---|
| Servidor Consul | `consul/consul.hcl` | Un nodo servidor. Solo expone la API HTTPS 8501 con mTLS (HTTP, DNS y gRPC apagados). Ejecuta los health checks con su propio certificado (`enable_agent_tls_for_checks`) |
| Auto-registro | `consul/registrar/register.sh` | Sidecar `<réplica>-reg` en el espacio de red de la réplica. Registra la réplica con la IP de la red de su balanceador y un check `HTTPS` (cada 2 s, timeout 1 s, critical tras 2 fallos, baja automática tras 1 min en critical). Al detenerse la da de baja; si Consul pierde el registro, lo repone |
| Balanceador | `lb/` | nginx en modo `stream` (TCP, sin abrir el TLS) con `least_conn`. `consul-template` vigila `service "<x>\|passing"`, reescribe el upstream y recarga nginx. Si no hay instancias sanas, el upstream rechaza al instante |
| Gateway | `gateway/src/clientAccess.ts` | Acepta el certificado `consul` solo para `GET /healthz` (404 en cualquier otra ruta) |

## Uso

```bash
docker compose up -d --build
bash docs/entregables/P4/evidencias/c2-service-discovery/catalog.sh   # catálogo y upstream
docker compose logs -t lb-gateway | grep upstream-update              # cambios del upstream
python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py   # demo de falla
```

La UI de Consul solo se publica con un override de desarrollo, en `127.0.0.1`:

```bash
docker compose -f docker-compose.yml -f docker-compose.consul-ui.yml up -d
open http://127.0.0.1:8500/ui
```

## Segmentación

- `discovery-net` (10.89.75.0/24): la comparten Consul, los balanceadores y las réplicas (y por tanto sus sidecars de registro). Consul tiene la IP fija `10.89.75.2`, y las IP dinámicas se asignan en `.128/25`.
- La ACL de cada réplica solo admite su puerto desde `10.89.75.2/32` en esa red. Las réplicas no se alcanzan entre sí por `discovery-net`.
- `consul-fw` solo admite `tcp:8501` desde `discovery-net`.
- Los clientes ya no comparten red con las réplicas: WAF y Platform llegan a `lb-gateway` (alias `gateway`), y el Gateway llega a `lb-identity` (alias `identity`).

## Límites conocidos

- **Consul es un solo nodo.** Si cae, los balanceadores siguen con la última lista conocida, porque consul-template conserva el archivo y reintenta. Lo que se pierde es la reacción a nuevas fallas. En producción irían 3 servidores con Raft.
- **Sin ACL de Consul.** Cualquier cliente con un certificado de la CA local que esté en `discovery-net` puede registrar o dar de baja instancias. El siguiente paso sería activar ACL con un token por sidecar (permiso `service:write` solo para su servicio) y tokens de solo lectura para los balanceadores.
- **Ventana de detección.** Entre la falla y el critical pasan hasta ~2 intervalos de check. En esa ventana, nginx reintenta la conexión en otra réplica (`proxy_next_upstream`) si la réplica caída no acepta conexiones. Si la réplica está colgada pero acepta la conexión (`docker pause`), las peticiones que ya le llegaron esperan.
- `interop-adapter` sigue llegando a Identity por DNS round-robin (`interop-net`), sin pasar por `lb-identity`.

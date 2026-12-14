# Balanceadores de carga (Prototipo 4, escenario D1)

La imagen que construye `docker-compose.yml` es la de capa 4 alimentada por Consul
(`nginx.conf`, `upstream.ctmpl`, `consul-template.hcl`): no abre el TLS, así el mTLS
sigue siendo entre el cliente y la réplica. `gateway/` e `identity/` son la variante
de capa 7 (el balanceador termina el TLS y abre otro hacia la réplica) con la que se
midió la campaña de k6; Compose no la copia dentro de la imagen.

Dos instancias de nginx (una sola imagen, `lb/Dockerfile`) reparten el tráfico entre las réplicas del Gateway y de Identity:

```
Navegador/CLI ─▶ WAF ──mTLS─▶ lb-gateway :8088 ──mTLS─▶ gateway-1..3 :8088
Platform (SSR) ───mTLS─▶ lb-gateway                          │
                                                             └─mTLS─▶ lb-identity :8000 ──mTLS─▶ identity-1..3 :8000 ─▶ PostgreSQL
```

| | `lb-gateway` | `lb-identity` |
|---|---|---|
| Quién lo llama | WAF (`waf-lb-net`) y Platform (`frontend-net`) | `gateway-1..3` (`gw-lbid-net`) |
| A quién reparte | `gateway-1..3` por `lb-gw-net` | `identity-1..3` por `lbid-identity-net` |
| Puerto | 8088 | 8000 |
| CN de cliente aceptado | `waf`, `platform` | `gateway` |
| Sidecar ACL | `lb-gateway-fw`: `tcp:8088` desde `10.89.70.0/24` y `10.89.22.0/24` | `lb-identity-fw`: `tcp:8000` desde `10.89.72.0/24` |
| Certificado | `.dev-certs/lb-gateway` | `.dev-certs/lb-identity` |

Las réplicas ya no comparten red con sus clientes: el WAF no resuelve `gateway-1` ni el Gateway resuelve `identity-1`. Un cliente solo llega a ellas por el balanceador, que es el único punto donde se decide a qué réplica va cada petición.

## Decisiones de diseño

- **L7 con terminación TLS.** nginx termina el mTLS del cliente, comprueba el CN de su certificado y abre un mTLS nuevo hacia la réplica (`proxy_ssl_verify on`). Se verifica el nombre lógico (`gateway` / `identity`), que está en el SAN del certificado compartido por las tres réplicas (`security/dev-certs/main.go`).
- **`least_conn`.** Cada petición va a la réplica con menos conexiones activas. Con peticiones de duración desigual (login, MFA, lecturas con consulta a PostgreSQL) reparte mejor que round-robin. En el laboratorio 7 (`docs/lab7-scalability/`) se compararon los tres algoritmos de `scaling-patterns/`: `least_conn` envió entre el 91 % y el 96 % de las peticiones a una réplica con el mínimo de peticiones en curso, frente al 63–72 % de round-robin; `ip_hash` mandó 60/60 peticiones a una sola réplica porque solo ve una IP de cliente, y detrás del WAF todo el tráfico externo llega con la misma IP, así que no reparte.
- **Salud pasiva.** `max_fails=2 fail_timeout=5s`: una réplica que falla dos veces seguidas sale de rotación 5 s y se vuelve a probar sola. nginx abierto no tiene comprobaciones activas; si se necesitan, las aporta el servicio de descubrimiento (Consul) regenerando la lista de réplicas.
- **Reintento solo ante fallo de la réplica.** `proxy_next_upstream error timeout`: si una réplica no conecta o no responde, la petición pasa a otra. **No** se reintenta ante 502/503/504 del Gateway: esos códigos indican que el servicio de destino falla (lo trata el Circuit Breaker) y repetirlos solo multiplicaría la carga. nginx tampoco reintenta un `POST` ya enviado, así que un voto o un login no se duplican.
- **Sin estado.** El balanceador no usa afinidad de sesión: cualquier réplica del Gateway atiende cualquier petición porque valida el JWT con el JWKS de Identity y las sesiones se invalidan entre réplicas (`gw-peer-net`). Las réplicas de Identity firman con las mismas llaves (volumen `identity-keys`).
- **Cabecera `X-Forwarded-For`.** El Gateway usa la primera IP para el límite de tasa. El balanceador la deja pasar sin tocarla; si falta (Platform sin cabecera del navegador), pone la IP de quien llama, igual que cuando Platform llamaba directo.
- **Anonimato del voto.** `lb-gateway` está en el camino de la papeleta anónima. Su registro (`docker compose logs lb-gateway`) solo guarda método, estado, réplica, tiempos y hora: ni IP, ni ruta, ni cabeceras, ni cuerpo. No se añade ninguna cabecera que revele la réplica a los clientes.
- **Resolución DNS dinámica.** Los `server` del upstream llevan `resolve` (nginx ≥ 1.27.3): nginx vuelve a resolver el nombre de cada réplica por el DNS de Docker. Una réplica que aún no existe al arrancar no impide que el balanceador arranque, y una réplica recreada con otra IP se recupera sin recargar.

## Lista de réplicas y Service Discovery

nginx incluye `/etc/nginx/upstreams/gateway.conf` (o `identity.conf`). Al arrancar, `render-upstreams.sh` genera ese archivo desde `LB_BACKENDS` (variable del servicio en `docker-compose.yml`) **solo si no existe**. Contrato con el descubrimiento de servicios (Fabián):

1. consul-template puede montar o escribir su propio `gateway.conf` / `identity.conf` en `/etc/nginx/upstreams/` (por ejemplo con un volumen compartido). El balanceador lo respeta.
2. Debe definir el upstream con el mismo nombre (`gateway_pool` / `identity_pool`), con `zone` y `least_conn`, y recargar con `nginx -s reload` (los workers viejos terminan sus peticiones; no se pierde ninguna).
3. Los `server` pueden ser por nombre de réplica (`gateway-1:8088`) o por IP; el certificado se verifica por `proxy_ssl_name`, no por la dirección.

## Probar

```bash
docker compose up -d --build
bash lb/scripts/verify-lb.sh                  # aislamiento, mTLS, reparto y falla de réplicas (provoca y revierte fallas)
bash lb/scripts/set-replicas.sh 2 1           # 2 réplicas de Gateway y 1 de Identity (sin recrear contenedores)
docker compose logs -f lb-gateway             # una línea JSON por petición: réplica que respondió y tiempos
docker compose exec lb-gateway curl -s --cacert /run/ca/ca.crt --cert /run/certs/tls.crt --key /run/certs/tls.key https://localhost:8088/lb-status
```

Con `P=votaciones-perf` si el stack se levantó con el proyecto del laboratorio de rendimiento. Campaña de k6 con 1, 2 y 3 réplicas: `performance-tests/scripts/run-replicas-campaign.sh`; resultados y análisis en `docs/entregables/P4/evidencias/d1-load-balancer/`.

Para volver a la lista completa de `docker-compose.yml`: `docker compose up -d --force-recreate lb-gateway lb-gateway-fw lb-identity lb-identity-fw`.

## Impacto en la regresión de seguridad (para quien la mantiene)

Al poner los balanceadores desaparecen dos caminos directos, y eso cambia lo que afirman los scripts de segmentación y Secure Channel (no se modificaron aquí):

- `waf-api-net` y `gw-identity-net` ya no existen. El WAF no comparte red con `gateway-N`, y el Gateway no comparte red con `identity-N`.
- `waf -> https://gateway:8088`, `waf -> gateway-N`, `platform -> https://gateway:8088`: pasan a ser `-> https://lb-gateway:8088`; `gateway-N -> https://identity:8000` e `identity-N:8000`: pasan a `-> https://lb-identity:8000` (las llamadas directas a `identity-N` desde el Gateway ahora deben dar «nombre no resuelve»).
- Nuevas ACL: `lb-gateway` (`10.89.70.0/24`, `10.89.22.0/24`), `lb-identity` (`10.89.72.0/24`), `gateway-N` (`10.89.71.0/24`, `10.89.79.0/24`), `identity-N` (`10.89.73.0/24`, `10.89.78.0/24`).
- `verify-lb.sh` ya comprueba el aislamiento nuevo y el mTLS de los balanceadores.

## Límites

- Hay **un** balanceador por grupo: es un punto único de falla (nginx es muy estable y no guarda estado, pero si cae no hay tráfico). La alternativa es una pareja con IP virtual; no está en el alcance del prototipo.
- Sin comprobaciones activas de salud (ver arriba). Una réplica viva pero lenta recibe tráfico mientras responda dentro de los timeouts.
- `interop-adapter` sigue llamando a `identity` por su alias de red (`interop-net`), sin pasar por `lb-identity`; no es tráfico de usuario.

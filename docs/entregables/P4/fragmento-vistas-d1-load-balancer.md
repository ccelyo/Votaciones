# Fragmento de vistas: D1 Load Balancer (`lb-gateway`, `lb-identity`)

**Responsable:** Andrés Felipe Rosada Mosquera · Para que Cristhian lo integre en las estructuras C&C, de despliegue y por capas de `p4_2c.md`.

## Qué cambia en cada estructura

### Estructura de componentes y conectores (C&C)

**Componentes nuevos**

| Componente | Tipo | Puertos | Descripción |
|---|---|---|---|
| `lb-gateway` | Balanceador de carga (nginx, L7) | `https/8088` (mTLS) | Recibe del WAF y de Platform, reparte entre `gateway-1..3` con `least_conn`, no guarda estado |
| `lb-identity` | Balanceador de carga (nginx, L7) | `https/8000` (mTLS) | Recibe de las réplicas del Gateway, reparte entre `identity-1..3` con `least_conn` |

**Conectores que cambian**

| Antes (P3 y comienzo de P4) | Ahora |
|---|---|
| WAF → Gateway (`waf-api-net`) | WAF → **`lb-gateway`** (`waf-lb-net`) → `gateway-N` (`lb-gw-net`) |
| Platform → Gateway (`frontend-net`) | Platform → **`lb-gateway`** (`frontend-net`) → `gateway-N` (`lb-gw-net`) |
| Gateway → Identity (`gw-identity-net`) | `gateway-N` → **`lb-identity`** (`gw-lbid-net`) → `identity-N` (`lbid-identity-net`) |

Todos son HTTPS con mTLS. Cada salto de un balanceador es una conexión nueva: el balanceador termina el TLS del cliente, comprueba el CN de su certificado (`lb-gateway`: `waf` y `platform`; `lb-identity`: `gateway`) y presenta el suyo a la réplica.

Los puertos y conectores del resto no cambian (por ejemplo `gateway-N` → Ballot, Tally, Analytics, Notification, interop-adapter, Redis, RabbitMQ; `identity-N` → PostgreSQL, Ballot por gRPC, blind-signature; interop-adapter → Identity).

### Estructura de despliegue

| Contenedor | Imagen | Puerto interno | Redes | Sidecar ACL (`FW_ALLOW`) |
|---|---|---|---|---|
| `lb-gateway` | `espivota/lb:dev` (`lb/Dockerfile`, nginx 1.28) | 8088 | `waf-lb-net` (10.89.70.0/24), `frontend-net` (10.89.22.0/24), `lb-gw-net` (10.89.71.0/24) | `lb-gateway-fw`: `tcp:8088` desde `10.89.70.0/24` y `10.89.22.0/24` |
| `lb-identity` | `espivota/lb:dev` | 8000 | `gw-lbid-net` (10.89.72.0/24), `lbid-identity-net` (10.89.73.0/24) | `lb-identity-fw`: `tcp:8000` desde `10.89.72.0/24` |

Redes que cambian de miembros:

| Red | Antes | Ahora |
|---|---|---|
| `waf-api-net` (10.89.21.0/24) | `waf`, `gateway` | **se retira** |
| `gw-identity-net` (10.89.30.0/24) | `gateway`, `identity` | **se retira** |
| `waf-lb-net` (10.89.70.0/24) | — | `waf`, `lb-gateway` |
| `frontend-net` (10.89.22.0/24) | `platform`, `gateway` | `platform`, `lb-gateway` |
| `lb-gw-net` (10.89.71.0/24) | — | `lb-gateway`, `gateway-1..3` |
| `gw-lbid-net` (10.89.72.0/24) | — | `gateway-1..3`, `lb-identity` |
| `lbid-identity-net` (10.89.73.0/24) | — | `lb-identity`, `identity-1..3` |

ACL de las réplicas: `gateway-N-fw` acepta `tcp:8088` desde `10.89.71.0/24` (el balanceador) y `10.89.79.0/24` (las otras réplicas); `identity-N-fw` acepta `tcp:8000` desde `10.89.73.0/24` (el balanceador) y `10.89.78.0/24` (interop-adapter). Con este cambio se retiran 2 redes y se activan 4 ya declaradas: las redes en uso pasan de 29 a 31 (de 27 a 29 internas, `internal: true`), contadas con `docker compose config` sobre este repositorio.

Patrón de despliegue: **balanceo de carga horizontal con réplicas sin estado** (Identity comparte las llaves de firma por el volumen `identity-keys`; las sesiones del Gateway se invalidan entre réplicas por `gw-peer-net`).

### Estructura por capas

`lb-gateway` y `lb-identity` son **infraestructura de transporte**: no pertenecen a ninguna capa de la aplicación. Se ubican entre la capa de borde (WAF, Platform) y la capa de servicios de aplicación (Gateway, Identity), como parte del mismo estrato de «acceso a servicios» del Gateway. No tienen lógica de negocio, no persisten datos y no inspeccionan el contenido de las peticiones.

Dependencias permitidas (flechas «usa»): WAF y Platform → `lb-gateway` → Gateway; Gateway → `lb-identity` → Identity. Nadie salta el balanceador: las réplicas ya no comparten red con sus clientes, y el Gateway además rechaza en su servidor TLS cualquier certificado que no sea `lb-gateway` o de otra réplica.

## Patrón y tácticas para la tabla de patrones

| Patrón | Dónde se ve | Táctica | Efecto | Coste o límite |
|---|---|---|---|---|
| **Load Balancer** | `lb-gateway` delante de `gateway-1..3` y `lb-identity` delante de `identity-1..3` | Mantener múltiples copias de cómputo; introducir concurrencia; (disponibilidad) detectar y recuperar fallas de una réplica | Más throughput que una sola réplica y continuidad si una réplica cae | Un salto de red y un handshake mTLS adicionales por capa; el balanceador es un punto único de falla y la detección de fallas es pasiva |

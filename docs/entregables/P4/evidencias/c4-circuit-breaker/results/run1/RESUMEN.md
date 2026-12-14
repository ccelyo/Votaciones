# Resumen de la serie `run1`

Carga con Analytics en pausa: GET /api/analytics/summary, mismas peticiones, concurrencia,
réplicas y credencial en todas las corridas (ver `*.conditions.txt`).

| Corrida | Peticiones | Códigos | p50 | p95 | Duración | Intentos HTTP a Analytics | Peticiones que salieron | Rechazos del circuito (503, attempts 0, forwarded false) |
|---|---|---|---|---|---|---|---|---|
| `off-70s` — Sin patrón, timeout actual (70 s) | 60 | 502: 54, 504: 6 | 10485.0 ms | 70162.5 ms | 164.7 s | 60 | 60 | 0 (0 / 0 / 0) |
| `on-full` — Con patrón completo (3 s por intento, 2 reintentos) | 60 | 503: 39, 504: 21 | 53.5 ms | 9538.4 ms | 31.5 s | 57 | 21 | 39 (39 / 39 / 39) |
| `off-3s` — Control: sin patrón, timeout 3 s | 60 | 504: 60 | 3043.0 ms | 3139.5 ms | 30.6 s | 60 | 60 | 0 (0 / 0 / 0) |
| `on-3s-noretry` — Control: con patrón, timeout 3 s, sin reintentos | 60 | 503: 42, 504: 18 | 71.9 ms | 3150.5 ms | 9.8 s | 18 | 18 | 42 (42 / 42 / 42) |

## Latencia por código

| Corrida | Código | Cantidad | p50 | p95 |
|---|---|---|---|---|
| `off-70s` | 502 | 54 | 10472.9 ms | 10600.6 ms |
| `off-70s` | 504 | 6 | 70162.5 ms | 70194.7 ms |
| `on-full` | 503 | 39 | 41.5 ms | 66.8 ms |
| `on-full` | 504 | 21 | 9439.5 ms | 9593.6 ms |
| `off-3s` | 504 | 60 | 3043.0 ms | 3139.5 ms |
| `on-3s-noretry` | 503 | 42 | 63.4 ms | 118.2 ms |
| `on-3s-noretry` | 504 | 18 | 3083.8 ms | 3179.4 ms |

## Reparto por réplica

| Corrida | Réplica | Peticiones | Intentos | Códigos |
|---|---|---|---|---|
| `off-70s` | gateway-1 | 24 | 24 | 504: 2, 502: 22 |
| `off-70s` | gateway-2 | 15 | 15 | 504: 2, 502: 13 |
| `off-70s` | gateway-3 | 21 | 21 | 504: 2, 502: 19 |
| `on-full` | gateway-1 | 20 | 24 | 504: 8, 503: 12 |
| `on-full` | gateway-2 | 16 | 15 | 504: 5, 503: 11 |
| `on-full` | gateway-3 | 24 | 18 | 504: 8, 503: 16 |
| `off-3s` | gateway-1 | 18 | 18 | 504: 18 |
| `off-3s` | gateway-2 | 25 | 25 | 504: 25 |
| `off-3s` | gateway-3 | 17 | 17 | 504: 17 |
| `on-3s-noretry` | gateway-1 | 23 | 6 | 504: 6, 503: 17 |
| `on-3s-noretry` | gateway-2 | 19 | 6 | 504: 6, 503: 13 |
| `on-3s-noretry` | gateway-3 | 18 | 6 | 504: 6, 503: 12 |

## Apertura y recuperación (segundos)

Apertura: desde la primera petición de la carga. Recuperación: desde el `unpause`.

| Corrida | Apertura por réplica | Cierre por réplica tras el unpause | Primer sondeo | Primer 200 | Estable desde | Sondeos |
|---|---|---|---|---|---|---|
| `off-70s` | no aplica | no aplica | — | — | — | — |
| `on-full` | gateway-1: 28.47, gateway-2: 28.44, gateway-3: 19.02 | gateway-1: 7.53, gateway-2: 7.03, gateway-3: 1.54 | — | — | — | — |
| `off-3s` | no aplica | no aplica | — | — | — | — |
| `on-3s-noretry` | gateway-1: 6.23, gateway-2: 9.34, gateway-3: 9.35 | gateway-1: 6.27, gateway-2: 9.06, gateway-3: 9.26 | — | — | — | — |

## Transiciones del circuito de Analytics

| Corrida | Réplica | Transición | Motivo | s desde la carga | s desde el unpause |
|---|---|---|---|---|---|
| `on-full` | gateway-3 | closed → open | 5 consecutive failures | 19.02 | -12.7 |
| `on-full` | gateway-3 | open → half-open | open period elapsed | 33.21 | 1.48 |
| `on-full` | gateway-3 | half-open → closed | probe succeeded | 33.26 | 1.54 |
| `on-full` | gateway-2 | closed → open | 5 consecutive failures | 28.44 | -3.28 |
| `on-full` | gateway-1 | closed → open | 5 consecutive failures | 28.47 | -3.26 |
| `on-full` | gateway-1 | open → half-open | open period elapsed | 39.2 | 7.48 |
| `on-full` | gateway-1 | half-open → closed | probe succeeded | 39.25 | 7.53 |
| `on-full` | gateway-2 | open → half-open | open period elapsed | 38.7 | 6.98 |
| `on-full` | gateway-2 | half-open → closed | probe succeeded | 38.75 | 7.03 |
| `on-3s-noretry` | gateway-1 | closed → open | 5 consecutive failures | 6.23 | -4.11 |
| `on-3s-noretry` | gateway-3 | closed → open | 5 consecutive failures | 9.35 | -0.99 |
| `on-3s-noretry` | gateway-2 | closed → open | 5 consecutive failures | 9.34 | -1.01 |
| `on-3s-noretry` | gateway-1 | open → half-open | open period elapsed | 16.56 | 6.22 |
| `on-3s-noretry` | gateway-1 | half-open → closed | probe succeeded | 16.61 | 6.27 |
| `on-3s-noretry` | gateway-3 | open → half-open | open period elapsed | 19.55 | 9.21 |
| `on-3s-noretry` | gateway-3 | half-open → closed | probe succeeded | 19.6 | 9.26 |
| `on-3s-noretry` | gateway-2 | open → half-open | open period elapsed | 19.35 | 9.0 |
| `on-3s-noretry` | gateway-2 | half-open → closed | probe succeeded | 19.4 | 9.06 |

## Rutas no afectadas durante la falla y ruta con Analytics sano

| Corrida | Ruta | Peticiones | Códigos | p95 |
|---|---|---|---|---|
| `off-70s` (falla) | /api/elections/open | 147 | 200: 147 | 115.7 ms |
| `off-70s` (falla) | /api/auth/me | 147 | 200: 147 | 138.2 ms |
| `off-70s` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 289.2 ms |
| `on-full` (falla) | /api/elections/open | 28 | 200: 28 | 160.1 ms |
| `on-full` (falla) | /api/auth/me | 28 | 200: 28 | 94.2 ms |
| `on-full` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 274.0 ms |
| `off-3s` (falla) | /api/elections/open | 29 | 200: 29 | 49.9 ms |
| `off-3s` (falla) | /api/auth/me | 29 | 200: 29 | 58.9 ms |
| `off-3s` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 387.0 ms |
| `on-3s-noretry` (falla) | /api/elections/open | 9 | 200: 9 | 95.5 ms |
| `on-3s-noretry` (falla) | /api/auth/me | 9 | 200: 9 | 101.8 ms |
| `on-3s-noretry` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 624.7 ms |

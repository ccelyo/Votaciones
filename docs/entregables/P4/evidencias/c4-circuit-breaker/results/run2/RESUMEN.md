# Resumen de la serie `run2`

Carga con Analytics en pausa: GET /api/analytics/summary, mismas peticiones, concurrencia,
réplicas y credencial en todas las corridas (ver `*.conditions.txt`).

| Corrida | Peticiones | Códigos | p50 | p95 | Duración | Intentos HTTP a Analytics | Peticiones que salieron | Rechazos del circuito (503, attempts 0, forwarded false) |
|---|---|---|---|---|---|---|---|---|
| `off-70s` — Sin patrón, timeout actual (70 s) | 60 | 502: 54, 504: 6 | 10517.8 ms | 70103.2 ms | 164.7 s | 60 | 60 | 0 (0 / 0 / 0) |
| `on-full` — Con patrón completo (3 s por intento, 2 reintentos) | 60 | 503: 38, 504: 22 | 51.1 ms | 9742.5 ms | 32.2 s | 58 | 22 | 38 (38 / 38 / 38) |
| `off-3s` — Control: sin patrón, timeout 3 s | 60 | 504: 60 | 3041.5 ms | 3127.8 ms | 30.5 s | 60 | 60 | 0 (0 / 0 / 0) |
| `on-3s-noretry` — Control: con patrón, timeout 3 s, sin reintentos | 60 | 503: 42, 504: 18 | 33.3 ms | 3106.7 ms | 9.4 s | 18 | 18 | 42 (42 / 42 / 42) |

## Latencia por código

| Corrida | Código | Cantidad | p50 | p95 |
|---|---|---|---|---|
| `off-70s` | 502 | 54 | 10512.0 ms | 10570.5 ms |
| `off-70s` | 504 | 6 | 70103.2 ms | 70130.7 ms |
| `on-full` | 503 | 38 | 40.2 ms | 74.8 ms |
| `on-full` | 504 | 22 | 9472.1 ms | 9759.6 ms |
| `off-3s` | 504 | 60 | 3041.5 ms | 3127.8 ms |
| `on-3s-noretry` | 503 | 42 | 24.9 ms | 46.1 ms |
| `on-3s-noretry` | 504 | 18 | 3059.0 ms | 3143.8 ms |

## Reparto por réplica

| Corrida | Réplica | Peticiones | Intentos | Códigos |
|---|---|---|---|---|
| `off-70s` | gateway-1 | 16 | 16 | 504: 2, 502: 14 |
| `off-70s` | gateway-2 | 26 | 26 | 504: 3, 502: 23 |
| `off-70s` | gateway-3 | 18 | 18 | 504: 1, 502: 17 |
| `on-full` | gateway-1 | 19 | 20 | 504: 8, 503: 11 |
| `on-full` | gateway-2 | 22 | 21 | 504: 7, 503: 15 |
| `on-full` | gateway-3 | 19 | 17 | 504: 7, 503: 12 |
| `off-3s` | gateway-1 | 19 | 19 | 504: 19 |
| `off-3s` | gateway-2 | 19 | 19 | 504: 19 |
| `off-3s` | gateway-3 | 22 | 22 | 504: 22 |
| `on-3s-noretry` | gateway-1 | 22 | 5 | 504: 5, 503: 17 |
| `on-3s-noretry` | gateway-2 | 19 | 6 | 504: 6, 503: 13 |
| `on-3s-noretry` | gateway-3 | 19 | 7 | 504: 7, 503: 12 |

## Apertura y recuperación (segundos)

Apertura: desde la primera petición de la carga. Recuperación: desde el `unpause`.

| Corrida | Apertura por réplica | Cierre por réplica tras el unpause | Primer sondeo | Primer 200 | Estable desde | Sondeos |
|---|---|---|---|---|---|---|
| `off-70s` | no aplica | no aplica | 0.602 | ≤ 0.602 (el primer sondeo ya dio 200) | 0.602 | 200: 120 |
| `on-full` | gateway-1: 28.78, gateway-2: 28.4, gateway-3: 19.19 | gateway-1: 6.57, gateway-2: 5.56, gateway-3: 9.32 | 0.727 | 5.485 | 8.741 | 503: 24, 200: 96 |
| `off-3s` | no aplica | no aplica | 0.798 | ≤ 0.798 (el primer sondeo ya dio 200) | 0.798 | 200: 120 |
| `on-3s-noretry` | gateway-1: 9.22, gateway-2: 9.24, gateway-3: 9.2 | gateway-1: 9.4, gateway-2: 9.65, gateway-3: 9.14 | 0.549 | 9.067 | 9.067 | 503: 34, 200: 86 |

## Transiciones del circuito de Analytics

| Corrida | Réplica | Transición | Motivo | s desde la carga | s desde el unpause |
|---|---|---|---|---|---|
| `on-full` | gateway-3 | closed → open | 5 consecutive failures | 19.19 | -13.8 |
| `on-full` | gateway-3 | open → half-open | open period elapsed | 29.19 | -3.79 |
| `on-full` | gateway-1 | closed → open | 5 consecutive failures | 28.78 | -4.2 |
| `on-full` | gateway-3 | half-open → open | probe failed | 32.19 | -0.79 |
| `on-full` | gateway-3 | open → half-open | open period elapsed | 42.25 | 9.26 |
| `on-full` | gateway-3 | half-open → closed | probe succeeded | 42.3 | 9.32 |
| `on-full` | gateway-2 | closed → open | 5 consecutive failures | 28.4 | -4.58 |
| `on-full` | gateway-1 | open → half-open | open period elapsed | 39.5 | 6.52 |
| `on-full` | gateway-1 | half-open → closed | probe succeeded | 39.56 | 6.57 |
| `on-full` | gateway-2 | open → half-open | open period elapsed | 38.5 | 5.51 |
| `on-full` | gateway-2 | half-open → closed | probe succeeded | 38.55 | 5.56 |
| `on-3s-noretry` | gateway-1 | closed → open | 5 consecutive failures | 9.22 | -0.97 |
| `on-3s-noretry` | gateway-3 | closed → open | 5 consecutive failures | 9.2 | -0.99 |
| `on-3s-noretry` | gateway-2 | closed → open | 5 consecutive failures | 9.24 | -0.95 |
| `on-3s-noretry` | gateway-3 | open → half-open | open period elapsed | 19.28 | 9.09 |
| `on-3s-noretry` | gateway-3 | half-open → closed | probe succeeded | 19.33 | 9.14 |
| `on-3s-noretry` | gateway-1 | open → half-open | open period elapsed | 19.53 | 9.35 |
| `on-3s-noretry` | gateway-1 | half-open → closed | probe succeeded | 19.58 | 9.4 |
| `on-3s-noretry` | gateway-2 | open → half-open | open period elapsed | 19.78 | 9.6 |
| `on-3s-noretry` | gateway-2 | half-open → closed | probe succeeded | 19.83 | 9.65 |

## Rutas no afectadas durante la falla y ruta con Analytics sano

| Corrida | Ruta | Peticiones | Códigos | p95 |
|---|---|---|---|---|
| `off-70s` (falla) | /api/elections/open | 151 | 200: 151 | 67.1 ms |
| `off-70s` (falla) | /api/auth/me | 151 | 200: 151 | 79.2 ms |
| `off-70s` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 373.6 ms |
| `on-full` (falla) | /api/elections/open | 30 | 200: 30 | 63.7 ms |
| `on-full` (falla) | /api/auth/me | 30 | 200: 30 | 76.9 ms |
| `on-full` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 230.8 ms |
| `off-3s` (falla) | /api/elections/open | 29 | 200: 29 | 50.9 ms |
| `off-3s` (falla) | /api/auth/me | 29 | 200: 29 | 58.0 ms |
| `off-3s` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 280.7 ms |
| `on-3s-noretry` (falla) | /api/elections/open | 9 | 200: 9 | 106.9 ms |
| `on-3s-noretry` (falla) | /api/auth/me | 9 | 200: 9 | 66.1 ms |
| `on-3s-noretry` (Analytics sano) | /api/analytics/summary | 30 | 200: 30 | 348.0 ms |

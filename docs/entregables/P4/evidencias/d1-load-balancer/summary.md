## Entrada directo a lb-gateway con el certificado del WAF (sin WAF)

### Gateway ×1 · Identity ×1

| VUs | reps | req/s útiles (mín–máx) | p50 | p95 | p99 | errores | speedup | CPU WAF | CPU Gateway/réplica | CPU Identity/réplica | CPU PostgreSQL |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 25 | 1 | 356 | 65 ms | 111 ms | 147 ms | 0,0 % | ×1,00 | 1 % | 33 % | 144 % | 29 % |
| 50 | 1 | 337 | 136 ms | 262 ms | 349 ms | 0,0 % | ×1,00 | 1 % | 33 % | 137 % | 26 % |
| 100 | 1 | 0 | 11 ms | 21 ms | 36 ms | 100,0 % | — | 1 % | 96 % | 2 % | 1 % |
| 200 | 1 | 0 | 24 ms | 45 ms | 72 ms | 100,0 % | — | 1 % | 106 % | 6 % | 2 % |

### Resumen (lb-gateway)

| Gateway | Identity | pico req/s útiles | VUs del pico | knee (aumento ≥ 10 %) | primer nivel con error > 1 % |
|---:|---:|---:|---:|---:|---:|
| ×1 | ×1 | 356 | 25 | 25 | 100 |

Pico respecto a 1:1: 1:1 ×1,00.

## Entrada por el WAF (camino real: WAF → lb-gateway → Gateway → lb-identity → Identity)

### Gateway ×1 · Identity ×1

| VUs | reps | req/s útiles (mín–máx) | p50 | p95 | p99 | errores | speedup | CPU WAF | CPU Gateway/réplica | CPU Identity/réplica | CPU PostgreSQL |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 299 | 31 ms | 56 ms | 77 ms | 0,0 % | ×1,00 | — | — | — | — |
| 25 | 1 | 322 | 73 ms | 117 ms | 190 ms | 0,0 % | ×1,00 | — | — | — | — |
| 50 | 1 | 316 | 146 ms | 273 ms | 356 ms | 0,0 % | ×1,00 | — | — | — | — |
| 100 | 1 | 0 | 70 ms | 157 ms | 251 ms | 100,0 % | — | — | — | — | — |
| 200 | 1 | 0 | 122 ms | 351 ms | 625 ms | 100,0 % | — | — | — | — | — |
| 400 | 1 | 0 | 289 ms | 630 ms | 874 ms | 100,0 % | — | — | — | — | — |

### Gateway ×2 · Identity ×2

| VUs | reps | req/s útiles (mín–máx) | p50 | p95 | p99 | errores | speedup | CPU WAF | CPU Gateway/réplica | CPU Identity/réplica | CPU PostgreSQL |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 449 | 21 ms | 36 ms | 48 ms | 0,0 % | ×1,50 | — | — | — | — |
| 25 | 1 | 401 | 57 ms | 109 ms | 153 ms | 0,0 % | ×1,25 | — | — | — | — |
| 50 | 1 | 432 | 106 ms | 193 ms | 287 ms | 0,0 % | ×1,37 | — | — | — | — |
| 100 | 1 | 437 | 212 ms | 389 ms | 514 ms | 0,0 % | — | — | — | — | — |
| 200 | 1 | 0 | 137 ms | 352 ms | 526 ms | 100,0 % | — | — | — | — | — |
| 400 | 1 | 0 | 319 ms | 757 ms | 1 094 ms | 100,0 % | — | — | — | — | — |

### Gateway ×3 · Identity ×3

| VUs | reps | req/s útiles (mín–máx) | p50 | p95 | p99 | errores | speedup | CPU WAF | CPU Gateway/réplica | CPU Identity/réplica | CPU PostgreSQL |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 499 | 18 ms | 33 ms | 47 ms | 0,0 % | ×1,67 | — | — | — | — |
| 25 | 1 | 533 | 42 ms | 82 ms | 116 ms | 0,0 % | ×1,66 | — | — | — | — |
| 50 | 1 | 281 | 139 ms | 384 ms | 870 ms | 0,0 % | ×0,89 | — | — | — | — |
| 100 | 1 | 410 | 216 ms | 397 ms | 760 ms | 0,0 % | — | — | — | — | — |
| 200 | 1 | 442 | 418 ms | 766 ms | 944 ms | 0,0 % | — | — | — | — | — |
| 400 | 1 | 0 | 304 ms | 731 ms | 1 023 ms | 100,0 % | — | — | — | — | — |

### Resumen (waf)

| Gateway | Identity | pico req/s útiles | VUs del pico | knee (aumento ≥ 10 %) | primer nivel con error > 1 % |
|---:|---:|---:|---:|---:|---:|
| ×1 | ×1 | 322 | 25 | 10 | 100 |
| ×2 | ×2 | 449 | 10 | 10 | 200 |
| ×3 | ×3 | 533 | 25 | 10 | 400 |

Pico respecto a 1:1: 1:1 ×1,00, 2:2 ×1,40, 3:3 ×1,66.


# Evidencia C2: Service Discovery (Consul)

Análisis completo: [`../../escenario-c2-service-discovery-fabian.md`](../../escenario-c2-service-discovery-fabian.md).

| Archivo | Qué es |
|---|---|
| `catalog.sh` | Muestra las instancias de `gateway` e `identity` en Consul, con su health check, y el upstream que generó consul-template en cada LB |
| `scenario.py` | Demo de falla con carga: `FAULT=stop` (caída) o `FAULT=pause` (colgada) de `TARGET=gateway-2`. Mide la detección, la salida del upstream, el efecto en los clientes y la reincorporación |
| `results/run1-stop/`, `results/run1-pause/` | Corridas del 2026-12-14: `result.json` (tiempos y fases), `timeline.txt`, `lb-gateway.log` (a qué réplica fue cada conexión y cuándo cambió el upstream) |
| `results/verify-segmentation.txt` | `docs/p3-network-segmentation/verify-segmentation.sh` con la topología nueva: 301/301 |

```bash
docker compose up -d --build
bash docs/entregables/P4/evidencias/c2-service-discovery/catalog.sh
python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py
FAULT=pause python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py
```

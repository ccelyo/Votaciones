#!/usr/bin/env bash
# Las cuatro corridas comparables de la demo C4 y la restauración de la configuración.
# Misma carga en todas: 60 GET /api/analytics/summary, concurrencia 6, 3 réplicas,
# token de votante1, falla `docker compose pause analytics`.
#
#   off-70s        sin el patrón, timeout actual de 70 s (referencia real)
#   on-full        con el patrón: timeout de 3 s por intento y 2 reintentos en GET
#   off-3s         control: sin el patrón, con el mismo timeout de 3 s
#   on-3s-noretry  control: con el patrón, timeout de 3 s y SIN reintentos
#
# Las dos últimas aíslan el efecto del Circuit Breaker del timeout corto y de los reintentos.
set -euo pipefail
DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)

restore() {
  # Vuelve a la configuración por defecto de docker-compose.yml. Si falla, el script
  # termina con error: una restauración incompleta no debe pasar en silencio.
  local status=$?
  cd "$ROOT"
  docker compose unpause analytics >/dev/null 2>&1 || true
  if ! env -u GATEWAY_CIRCUIT_BREAKER -u GATEWAY_UPSTREAM_TIMEOUT_MS -u GATEWAY_CB_READ_TIMEOUT_MS \
       -u GATEWAY_CB_READ_RETRIES bash "$DIR/reconfigure-gateways.sh"; then
    echo "ERROR: no se pudo restaurar la configuración por defecto del Gateway" >&2
    exit 1
  fi
  echo "== restaurada la configuración por defecto"
  exit "$status"
}
trap restore EXIT

bash "$DIR/run-scenario.sh" off-70s        off 70000 3000 2
bash "$DIR/run-scenario.sh" on-full        on  70000 3000 2
bash "$DIR/run-scenario.sh" off-3s         off 3000  3000 0
bash "$DIR/run-scenario.sh" on-3s-noretry  on  3000  3000 0

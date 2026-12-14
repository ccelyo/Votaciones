#!/usr/bin/env bash
# Demo C4 (Circuit Breaker) con una falla controlada de Analytics.
#
# Uso (desde cualquier carpeta, con el stack levantado):
#   bash run-scenario.sh <etiqueta> <on|off> [upstream_timeout_ms] [read_timeout_ms] [read_retries]
# Variables opcionales: REQUESTS (60), CONCURRENCY (6), CLIENT_TIMEOUT (120 s),
#                       RECOVERY_SECONDS (30), HEALTHY_REQUESTS (30).
#
# Pasos:
#   1. Recrea gateway-1..3 (y sus sidecars) con la configuración pedida y reinicia el
#      WAF: nginx resuelve el alias `gateway` solo al arrancar.
#   2. Carga con Analytics sano (la ruta funciona).
#   3. `docker compose pause analytics` (el servicio se cuelga: acepta la conexión TCP
#      pero no responde) y la misma carga, más sondeo de otras rutas.
#   4. `docker compose unpause analytics` y sondeo de la recuperación.
#   5. Logs de las 3 réplicas y análisis por X-Request-Id.
# Analytics se reactiva SIEMPRE al salir, también si un paso falla.
set -euo pipefail

LABEL=${1:?etiqueta}
MODE=${2:?on|off}
UPSTREAM_TIMEOUT=${3:-70000}
READ_TIMEOUT=${4:-3000}
READ_RETRIES=${5:-2}
REQUESTS=${REQUESTS:-60}
CONCURRENCY=${CONCURRENCY:-6}
CLIENT_TIMEOUT=${CLIENT_TIMEOUT:-120}
RECOVERY_SECONDS=${RECOVERY_SECONDS:-30}
HEALTHY_REQUESTS=${HEALTHY_REQUESTS:-30}

DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)
OUT=${RESULTS_DIR:-"$DIR/results"}
PY=${PYTHON:-python}
mkdir -p "$OUT"
cd "$ROOT"

trap 'docker compose unpause analytics >/dev/null 2>&1 || true' EXIT

health() { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$(docker compose ps -q "$1")" 2>/dev/null || echo missing; }

echo "== [$LABEL] 1. Configuración: CB=$MODE upstream=${UPSTREAM_TIMEOUT}ms read=${READ_TIMEOUT}ms retries=$READ_RETRIES"
GATEWAY_CIRCUIT_BREAKER=$MODE GATEWAY_UPSTREAM_TIMEOUT_MS=$UPSTREAM_TIMEOUT \
GATEWAY_CB_READ_TIMEOUT_MS=$READ_TIMEOUT GATEWAY_CB_READ_RETRIES=$READ_RETRIES \
  bash "$DIR/reconfigure-gateways.sh"
sleep 3

{
  echo "etiqueta: $LABEL"
  echo "fecha_utc: $(date -u +%FT%TZ)"
  echo "commit: $(git rev-parse --short HEAD)"
  echo "carga: $REQUESTS peticiones GET /api/analytics/summary, concurrencia $CONCURRENCY, timeout del cliente ${CLIENT_TIMEOUT}s"
  echo "falla: docker compose pause analytics (servicio colgado)"
  echo "credencial: votante1 (un solo token para toda la corrida)"
  for n in 1 2 3; do
    echo "gateway-$n: $(docker compose exec -T gateway-$n sh -c 'echo CB=$GATEWAY_CIRCUIT_BREAKER UPSTREAM_TIMEOUT_MS=$GATEWAY_UPSTREAM_TIMEOUT_MS CB_READ_TIMEOUT_MS=$GATEWAY_CB_READ_TIMEOUT_MS CB_READ_RETRIES=$GATEWAY_CB_READ_RETRIES CB_FAILURE_THRESHOLD=$GATEWAY_CB_FAILURE_THRESHOLD CB_OPEN_MS=$GATEWAY_CB_OPEN_MS') ($(health gateway-$n))"
  done
  echo "analytics: $(health analytics) · waf: $(health waf)"
} | tee "$OUT/$LABEL.conditions.txt"

SINCE=$(date -u +%FT%TZ)

echo "== [$LABEL] 2. Analytics sano"
"$PY" "$DIR/measure.py" --label "$LABEL-sano" --requests "$HEALTHY_REQUESTS" --concurrency "$CONCURRENCY" \
  --client-timeout "$CLIENT_TIMEOUT" --out "$OUT" > /dev/null
"$PY" -c "import json,sys; s=json.load(open(sys.argv[1])); print(s['result']['status'], 'p50', s['result']['p50_ms'], 'p95', s['result']['p95_ms'])" "$OUT/$LABEL-sano.summary.json"

echo "== [$LABEL] 3. Falla: pause analytics"
docker compose pause analytics
"$PY" "$DIR/measure.py" --label "$LABEL" --requests "$REQUESTS" --concurrency "$CONCURRENCY" \
  --client-timeout "$CLIENT_TIMEOUT" --out "$OUT" > /dev/null
"$PY" -c "import json,sys; s=json.load(open(sys.argv[1])); print(s['elapsed_s'],'s', s['result']['status'], 'p50', s['result']['p50_ms'], 'p95', s['result']['p95_ms'])" "$OUT/$LABEL.summary.json"

echo "== [$LABEL] 4. unpause analytics y recuperación"
docker compose unpause analytics
# Marca tomada justo después de que el unpause terminó: los tiempos de recuperación se miden desde aquí.
UNPAUSE=$("$PY" -c "import time; print(round(time.time(),3))")
echo "$UNPAUSE" > "$OUT/$LABEL.unpause-epoch.txt"
"$PY" "$DIR/recovery.py" --label "$LABEL" --duration "$RECOVERY_SECONDS" --unpause-epoch "$UNPAUSE" --out "$OUT" > /dev/null
"$PY" -c "import json,sys; s=json.load(open(sys.argv[1])); print('desde el unpause: primer sondeo', s['poll_started_after_unpause_s'],'s · primer 200', s['first_200_after_unpause_s'],'s · estable desde', s['stable_200_after_unpause_s'],'s', s['status'])" "$OUT/$LABEL.recovery.json"

echo "== [$LABEL] 5. Logs y análisis"
sleep 2
docker compose logs --timestamps --no-color --since "$SINCE" gateway-1 gateway-2 gateway-3 > "$OUT/$LABEL.gateway.log"
"$PY" "$DIR/analyze_logs.py" --label "$LABEL" --out "$OUT" --logs "$OUT/$LABEL.gateway.log" --unpause-epoch "$UNPAUSE" > /dev/null
"$PY" "$DIR/analyze_logs.py" --label "$LABEL-sano" --out "$OUT" --logs "$OUT/$LABEL.gateway.log" > /dev/null
echo "== [$LABEL] listo: $OUT/$LABEL.*"

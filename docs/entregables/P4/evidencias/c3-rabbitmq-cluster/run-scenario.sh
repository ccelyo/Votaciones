#!/usr/bin/env bash
# Una corrida de la evidencia C3 (clúster RabbitMQ).
#
# Uso (desde cualquier carpeta, con el stack levantado):
#   bash run-scenario.sh <baseline|one-down|two-down> [etiqueta]
#
# Variables opcionales:
#   VOTES (40), CONCURRENCY (4), MEASURE_TIMEOUT (90), PYTHON (python)
#
# Pasos:
#   1. Verifica que los tres nodos estén en línea y registra las condiciones.
#   2. Prepara urna, usuarios y padrón (antes de la falla).
#   3. Aplica la falla: ninguna (baseline), un nodo (one-down) o dos (two-down).
#   4. Emite VOTES papeletas reales por el WAF/Gateway y guarda el CSV.
#   5. Restaura los nodos, espera a que vuelvan y mide lo que Analytics contó.
#   6. Guarda estado del clúster, logs de Ballot y resumen de la corrida.
#
# Los nodos se restauran SIEMPRE al salir, también si un paso falla.
set -uo pipefail

MODE=${1:?baseline|one-down|two-down}
LABEL=${2:-$MODE}
VOTES=${VOTES:-40}
CONCURRENCY=${CONCURRENCY:-4}
MEASURE_TIMEOUT=${MEASURE_TIMEOUT:-90}
PY=${PYTHON:-python}

DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)
OUT=${RESULTS_DIR:-"$DIR/results/$LABEL"}
mkdir -p "$OUT"
cd "$ROOT"

restore() {
  local status=$?
  docker compose start rabbitmq-2 rabbitmq-3 >/dev/null 2>&1 || true
  if [ "$MODE" != "baseline" ]; then
    echo "== esperando a que vuelvan los tres nodos"
    docker compose exec -T rabbitmq-1 timeout 180 rabbitmqctl -q await_online_nodes 3 \
      || echo "aviso: el clúster no volvió a tres nodos en 180 s" >&2
  fi
  exit "$status"
}
trap restore EXIT

nodes_online() {
  docker compose exec -T rabbitmq-1 rabbitmqctl -q cluster_status 2>/dev/null \
    | python -c "import sys,re; t=sys.stdin.read(); print(len(set(re.findall(r'rabbit@rabbitmq-[123]', t))))" 2>/dev/null || echo 0
}

echo "== [$LABEL] 1. Condiciones"
if [ "$MODE" = "baseline" ]; then
  echo "falla: ninguna (referencia)"
elif [ "$MODE" = "one-down" ]; then
  echo "falla: docker compose kill rabbitmq-2"
else
  echo "falla: docker compose kill rabbitmq-2 rabbitmq-3 (sin mayoría)"
fi
echo "carga: $VOTES papeletas por el flujo real, concurrencia $CONCURRENCY"

if [ "$(nodes_online)" != "3" ]; then
  echo "ERROR: se esperaban tres nodos en línea antes de la corrida" >&2
  docker compose exec -T rabbitmq-1 rabbitmqctl cluster_status >&2 || true
  exit 1
fi

{
  echo "etiqueta: $LABEL"
  echo "modo: $MODE"
  echo "fecha_utc: $(date -u +%FT%TZ)"
  echo "commit: $(git rev-parse --short HEAD)"
  echo "carga: $VOTES papeletas, concurrencia $CONCURRENCY"
  echo "gateway: ${C3_GATEWAY:-https://localhost:8088}"
  for n in 1 2 3; do
    echo "rabbitmq-$n: $(docker inspect -f '{{.State.Status}}' "$(docker compose ps -q "rabbitmq-$n")" 2>/dev/null || echo missing)"
  done
  echo "versión: $(docker compose exec -T rabbitmq-1 rabbitmqctl -q version 2>/dev/null || echo desconocida)"
} | tee "$OUT/$LABEL.conditions.txt"

echo "== [$LABEL] 2. Preparar urna y votantes"
"$PY" "$DIR/cast-votes.py" --prepare --label "$LABEL" --votes "$VOTES" --out "$OUT"

FAILURE_START=$(date -u +%FT%TZ)
echo "== [$LABEL] 3. Aplicar falla"
case "$MODE" in
  baseline) ;;
  one-down) docker compose kill rabbitmq-2 ;;
  two-down) docker compose kill rabbitmq-2 rabbitmq-3 ;;
esac
if [ "$MODE" != "baseline" ]; then
  sleep 5
  docker compose exec -T rabbitmq-1 rabbitmqctl -q cluster_status || true
fi

echo "== [$LABEL] 4. Emitir votos"
"$PY" "$DIR/cast-votes.py" --cast --label "$LABEL" --out "$OUT" --concurrency "$CONCURRENCY"

docker compose logs --timestamps --no-color --since "$FAILURE_START" ballot > "$OUT/$LABEL.ballot.log" 2>&1 || true
errors=$(grep -cE "votes.cast was not published|publish votes.cast" "$OUT/$LABEL.ballot.log" 2>/dev/null || true)
echo "publicaciones fallidas registradas por Ballot: ${errors:-0}"

echo "== [$LABEL] 5. Restaurar y medir"
case "$MODE" in
  baseline) ;;
  one-down) docker compose start rabbitmq-2 ;;
  two-down) docker compose start rabbitmq-2 rabbitmq-3 ;;
esac
if [ "$MODE" != "baseline" ]; then
  docker compose exec -T rabbitmq-1 timeout 180 rabbitmqctl -q await_online_nodes 3
fi
"$PY" "$DIR/cast-votes.py" --measure --label "$LABEL" --out "$OUT" --timeout "$MEASURE_TIMEOUT"

echo "== [$LABEL] 6. Estado del clúster"
bash "$DIR/inspect-cluster.sh" "$OUT/$LABEL"

echo "== [$LABEL] listo: $OUT/$LABEL.*"

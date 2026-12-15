#!/usr/bin/env bash
# Las tres corridas de la evidencia C3 y la restauración del clúster.
#
#   RESULTS_DIR="$PWD/docs/entregables/P4/evidencias/c3-rabbitmq-cluster/results/runN" \
#     bash docs/entregables/P4/evidencias/c3-rabbitmq-cluster/run-all.sh
#
#   baseline   tres nodos: referencia de publicaciones confirmadas
#   one-down   rabbitmq-2 caído: no se pierde ningún votes.cast
#   two-down   rabbitmq-2 y rabbitmq-3 caídos: sin mayoría, fallo explícito
#
# Al terminar restaura los tres nodos y escribe RESUMEN.md con summarize.py.
set -uo pipefail

DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)
OUT=${RESULTS_DIR:-"$DIR/results"}
PY=${PYTHON:-python}
mkdir -p "$OUT"
cd "$ROOT"

restore() {
  local status=$?
  docker compose start rabbitmq-2 rabbitmq-3 >/dev/null 2>&1 || true
  docker compose exec -T rabbitmq-1 timeout 180 rabbitmqctl -q await_online_nodes 3 \
    || echo "ERROR: el clúster no volvió a tres nodos" >&2
  if [ "$status" -ne 0 ]; then
    echo "ERROR: una corrida falló; revisa $OUT" >&2
    exit "$status"
  fi
}
trap restore EXIT

bash "$DIR/verify-segmentation.sh" > "$OUT/segmentation.txt" 2>&1 || true

RESULTS_DIR="$OUT" bash "$DIR/run-scenario.sh" baseline  baseline
RESULTS_DIR="$OUT" bash "$DIR/run-scenario.sh" one-down  one-down
RESULTS_DIR="$OUT" bash "$DIR/run-scenario.sh" two-down  two-down

"$PY" "$DIR/summarize.py" "$OUT" > "$OUT/RESUMEN.md"
echo "== listo: $OUT/RESUMEN.md"

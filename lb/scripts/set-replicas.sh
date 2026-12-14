#!/usr/bin/env bash
# Cambia cuántas réplicas reciben tráfico en cada balanceador, sin recrear nada:
# reescribe /etc/nginx/upstreams/<grupo>.conf dentro del contenedor y recarga nginx
# (`nginx -s reload`: los workers viejos terminan sus peticiones y no se pierde ninguna).
#
#   bash lb/scripts/set-replicas.sh <gateways> [<identities>]     p. ej. 2   o   3 1
#
# Las réplicas que quedan fuera de la lista siguen en ejecución, solo que ya no
# reciben tráfico. Es lo que usa la campaña de k6 (1, 2 y 3 réplicas). Al recrear
# un balanceador vuelve a la lista completa de docker-compose.yml.
#
# Variables: P = nombre del proyecto de Compose (por defecto votaciones; la campaña
# de rendimiento usa votaciones-perf).
set -euo pipefail

cd "$(dirname "$0")/../.."
GW="${1:?Uso: set-replicas.sh <gateways 1-3> [<identities 1-3>]}"
ID="${2:-$GW}"
P="${P:-votaciones}"

for n in "$GW" "$ID"; do
  case "$n" in 1|2|3) ;; *) echo "El número de réplicas debe ser 1, 2 o 3 (recibido: $n)" >&2; exit 2 ;; esac
done

backends() { # <prefijo> <puerto> <n>
  local out=() i
  for i in $(seq 1 "$3"); do out+=("$1-$i:$2"); done
  echo "${out[*]}"
}

apply() { # <servicio lb> <archivo> <upstream> <backends>
  docker compose -p "$P" exec -T \
    -e LB_POOL_FILE="$2" -e LB_POOL_NAME="$3" -e LB_BACKENDS="$4" "$1" \
    sh -c 'render-upstreams --force && nginx -t 2>/dev/null && nginx -s reload'
}

apply lb-gateway  gateway  gateway_pool  "$(backends gateway  8088 "$GW")"
apply lb-identity identity identity_pool "$(backends identity 8000 "$ID")"
sleep 2
echo "Réplicas activas: gateway=$GW identity=$ID"

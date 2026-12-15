#!/usr/bin/env bash
# Nodo B: ejecuta UN nivel de carga (un proceso k6) y guarda su resumen.
# Uso: bash performance-tests/scripts/run-level.sh <vus> [repeticion] [campaña]
#   o: MODE=warmup bash performance-tests/scripts/run-level.sh
#
# Variables: BASE_URL, LAB_PASSWORD, LAB_MFA_CODE (obligatorias); RAMP_S, HOLD_S,
# TOKENS_PER_USER, TIMEOUT (opcionales).
set -euo pipefail

cd "$(dirname "$0")/../.."
MODE="${MODE:-level}"
VUS="${1:-}"
REP="${2:-1}"
CAMPAIGN="${3:-${CAMPAIGN:-$(date +%Y%m%dT%H%M%S)}}"

: "${BASE_URL:?Define BASE_URL, p. ej. http://<IP_NODO_A>:8088}"
: "${LAB_PASSWORD:?Define LAB_PASSWORD (ver encabezado de docker-compose.yml)}"
: "${LAB_MFA_CODE:?Define LAB_MFA_CODE (ver encabezado de docker-compose.yml)}"
# k6 local o, si no está instalado, la imagen oficial en Docker (Prototipo 4, D1).
# K6_DOCKER_NETWORK: red de Docker a la que se une el contenedor de k6 (p. ej. la
# edge-net del despliegue, para llamar a https://waf:8444 sin salir de Docker).
if command -v k6 >/dev/null; then
  K6_RUNNER=local
elif command -v docker >/dev/null; then
  K6_RUNNER=docker
else
  echo "Ni k6 ni docker están instalados en este nodo" >&2; exit 1
fi

# El generador debe ser un equipo distinto del SUT. Para pruebas en un solo equipo
# (p. ej. un portátil) hay que declararlo: el resultado queda etiquetado como
# `generator_colocated: true` y no es una medición de capacidad.
export GENERATOR_COLOCATED="${GENERATOR_COLOCATED:-false}"
if [ "$K6_RUNNER" = docker ] || [ "$GENERATOR_COLOCATED" = true ]; then
  GENERATOR_COLOCATED=true
else
  case "$BASE_URL" in
    *localhost*|*127.0.0.1*|*://[[]::1[]]*)
      echo "BASE_URL apunta a este mismo equipo: el lab exige un nodo independiente." >&2
      echo "(Si es una prueba exploratoria en un solo equipo: GENERATOR_COLOCATED=true)" >&2; exit 1 ;;
  esac
fi

# RESULTS_DIR separa campañas ajenas al Lab 6 (p. ej. las de D1) del análisis de analyze.py.
RESULTS_DIR="${RESULTS_DIR:-performance-tests/results/summary/runs}"
if [ "$MODE" = warmup ]; then
  NAME="warmup"
  SUMMARY="performance-tests/results/raw/${CAMPAIGN}-warmup.json"   # se descarta
else
  : "${VUS:?Uso: run-level.sh <vus> [repeticion] [campaña]}"
  NAME="vus$(printf '%04d' "$VUS")-rep${REP}"
  SUMMARY="${RESULTS_DIR}/${CAMPAIGN}-${NAME}.json"
  export VUS
fi
mkdir -p "$(dirname "$SUMMARY")" performance-tests/results/raw

# Carga del propio generador (para comprobar que no se saturó). Solo Linux.
HOSTLOG="performance-tests/results/raw/${CAMPAIGN}-${NAME}-hostB.txt"
if command -v vmstat >/dev/null; then
  vmstat -n 5 > "$HOSTLOG" &
  VMSTAT_PID=$!
  trap 'kill "$VMSTAT_PID" 2>/dev/null || true' EXIT
fi

echo ">>> ${NAME} (modo ${MODE}) -> ${SUMMARY}"
# k6 expone el entorno del proceso como __ENV; las variables vacías usan el valor por defecto.
export MODE BASE_URL LAB_PASSWORD LAB_MFA_CODE
export SUMMARY_FILE="$SUMMARY"
K6_ARGS=(run --quiet)
if [ "${K6_INSECURE_SKIP_TLS_VERIFY:-false}" = true ]; then
  K6_ARGS+=(--insecure-skip-tls-verify)
fi

if [ "$K6_RUNNER" = local ]; then
  k6 "${K6_ARGS[@]}" performance-tests/k6/auth_me.js
else
  # Variables que lee k6 (config.js); solo se pasan las que están definidas.
  ENV_ARGS=()
  for var in MODE BASE_URL LAB_PASSWORD LAB_MFA_CODE VUS RAMP_S HOLD_S TARGET_PATH \
             TOKENS_PER_USER TIMEOUT SUMMARY_FILE CACHE_MODE REPLICAS_GATEWAY \
             REPLICAS_IDENTITY ENTRY GENERATOR_COLOCATED CLIENT_CERT_FILE CLIENT_KEY_FILE; do
    [ -n "${!var:-}" ] && ENV_ARGS+=(-e "$var=${!var}")
  done
  NET_ARGS=()
  [ -n "${K6_DOCKER_NETWORK:-}" ] && NET_ARGS+=(--network "$K6_DOCKER_NETWORK")
  docker run --rm "${NET_ARGS[@]}" -v "$PWD:/work" -w /work "${ENV_ARGS[@]}" \
    "${K6_IMAGE:-grafana/k6:latest}" "${K6_ARGS[@]}" performance-tests/k6/auth_me.js
fi

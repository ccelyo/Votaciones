#!/usr/bin/env bash
# Campaña del escenario D1 (Load Balancer): mide el mismo escenario con 1, 2 y 3
# réplicas detrás de lb-gateway y lb-identity. Reutiliza k6/auth_me.js y run-level.sh.
#
# Ruta medida: GET /api/auth/me. Cada petición pasa por el Gateway (JWT RS256) y por
# Identity (sesión + PostgreSQL), así que ejercita los dos balanceadores y toca el
# cuello de botella conocido (Identity). No es cacheable ni está mediada dos veces.
#
# Uso (desde la raíz del repo, con el stack arriba y el override de rendimiento):
#   export LAB_PASSWORD=prueba123 LAB_MFA_CODE=123456      # usuarios de desarrollo
#   bash performance-tests/scripts/run-replicas-campaign.sh
#
# Opciones:
#   --configs 1:1,2:2,3:3   pares gateways:identities (p. ej. añadir 3:1 y 1:3 para
#                           ver qué capa limita)
#   --levels 10,50,100,200,400   VUs por nivel
#   --reps N               repeticiones de cada punto (se intercalan las configuraciones)
#   --ramp S --hold S      fases de cada corrida (por defecto 10 y 30 s)
#   --cooldown S           pausa entre corridas (por defecto 20)
#   --entry waf|lb-gateway punto de entrada: el WAF (camino real) o lb-gateway con el
#                           certificado del WAF (aísla los balanceadores y las réplicas)
#   --campaign ID          prefijo de los resultados
#   --no-warmup
#
# Variables: P (proyecto de Compose, por defecto votaciones-perf), TIMEOUT (por defecto
# 10s: una réplica saturada no debe alargar la corrida 30 s por petición),
# RESULTS_DIR (por defecto docs/entregables/P4/evidencias/d1-load-balancer/runs).
#
# k6 corre en un contenedor unido a la red de Docker del despliegue: el generador y el
# sistema comparten equipo, así que los resultados quedan etiquetados con
# `generator_colocated: true` (ver el análisis).
set -euo pipefail

cd "$(dirname "$0")/../.."
P="${P:-votaciones-perf}"
CONFIGS="1:1,2:2,3:3"
LEVELS="10,50,100,200,400"
REPS=1
RAMP_S=10
HOLD_S=30
COOLDOWN=20
ENTRY=waf
WARMUP=1
CAMPAIGN="d1-$(date +%Y%m%dT%H%M%S)"

while [ $# -gt 0 ]; do
  case "$1" in
    --configs) CONFIGS="$2"; shift 2 ;;
    --levels) LEVELS="$2"; shift 2 ;;
    --reps) REPS="$2"; shift 2 ;;
    --ramp) RAMP_S="$2"; shift 2 ;;
    --hold) HOLD_S="$2"; shift 2 ;;
    --cooldown) COOLDOWN="$2"; shift 2 ;;
    --entry) ENTRY="$2"; shift 2 ;;
    --campaign) CAMPAIGN="$2"; shift 2 ;;
    --no-warmup) WARMUP=0; shift ;;
    *) echo "Opción desconocida: $1" >&2; exit 2 ;;
  esac
done

: "${LAB_PASSWORD:?Define LAB_PASSWORD (ver encabezado de docker-compose.yml)}"
: "${LAB_MFA_CODE:?Define LAB_MFA_CODE (ver encabezado de docker-compose.yml)}"

export TIMEOUT="${TIMEOUT:-10s}"
export RESULTS_DIR="${RESULTS_DIR:-docs/entregables/P4/evidencias/d1-load-balancer/runs}"
export GENERATOR_COLOCATED=true
export K6_INSECURE_SKIP_TLS_VERIFY=true
export ENTRY
export RAMP_S HOLD_S
export TARGET_PATH="${TARGET_PATH:-/api/auth/me}"
export CACHE_MODE=not-applicable

case "$ENTRY" in
  waf)
    export K6_DOCKER_NETWORK="${K6_DOCKER_NETWORK:-${P}_edge-net}"
    export BASE_URL="${BASE_URL:-https://waf:8444}" ;;
  lb-gateway)
    export K6_DOCKER_NETWORK="${K6_DOCKER_NETWORK:-${P}_waf-lb-net}"
    export BASE_URL="${BASE_URL:-https://lb-gateway:8088}"
    export CLIENT_CERT_FILE=/work/.dev-certs/waf/tls.crt
    export CLIENT_KEY_FILE=/work/.dev-certs/waf/tls.key ;;
  *) echo "--entry debe ser waf o lb-gateway" >&2; exit 2 ;;
esac

RUN="bash performance-tests/scripts/run-level.sh"
IFS=',' read -r -a CFG_LIST <<< "$CONFIGS"
IFS=',' read -r -a LEVEL_LIST <<< "$LEVELS"

last_error_pct() { # <archivo json> -> % de error (100 si la corrida no pudo ni iniciar)
  python3 -c 'import json,sys; print(round(100*json.load(open(sys.argv[1]))["sustain"]["error_rate"],1))' "$1" 2>/dev/null || echo 100
}

# Tras una saturación Identity puede quedar con el pool de conexiones lleno y el Gateway
# con los circuitos abiertos: el siguiente nivel mediría la recuperación y no su propia
# carga. Se reinician las réplicas (los balanceadores siguen en pie) y se espera /readyz.
reset_stack() {
  echo ">>> reinicio de réplicas tras saturación"
  docker compose -p "$P" restart gateway-1 gateway-2 gateway-3 identity-1 identity-2 identity-3 >/dev/null 2>&1
  local i
  for i in $(seq 1 60); do
    curl -fsS --cacert .dev-certs/ca-public/ca.crt "https://localhost:${GATEWAY_PORT:-8088}/readyz" >/dev/null 2>&1 && break
    sleep 3
  done
  sleep 15   # los sidecars *-fw se reinician solos y los balanceadores vuelven a probar las réplicas
}

# Muestreo de CPU por contenedor (cada ~3 s) en <resultados>/../stats/<campaña>.csv:
# época,contenedor,CPU %. analyze_replicas.py lo alinea con la fase sostenida de cada
# corrida. Docker Desktop reporta % de un núcleo (puede pasar de 100).
STATS_FILE="${RESULTS_DIR%/runs}/stats/${CAMPAIGN}.csv"
mkdir -p "$(dirname "$STATS_FILE")"
WATCH=("${P}-waf-1" "${P}-lb-gateway-1" "${P}-lb-identity-1" "${P}-postgres-1")
for i in 1 2 3; do WATCH+=("${P}-gateway-${i}-1" "${P}-identity-${i}-1"); done
(
  while true; do
    ts=$(date +%s)
    docker stats --no-stream --format '{{.Name}},{{.CPUPerc}}' "${WATCH[@]}" 2>/dev/null | sed "s/^/${ts},/" | tr -d '%' >> "$STATS_FILE"
    sleep 1
  done
) &
SAMPLER_PID=$!
trap 'kill "$SAMPLER_PID" 2>/dev/null || true' EXIT

echo "Campaña ${CAMPAIGN}: configs=${CONFIGS} niveles=${LEVELS} reps=${REPS} entrada=${ENTRY}"
reset_stack   # partir de un estado limpio (pool de Identity, circuitos del Gateway)

for rep in $(seq 1 "$REPS"); do
  for cfg in "${CFG_LIST[@]}"; do
    gw="${cfg%%:*}"; id="${cfg##*:}"
    P="$P" bash lb/scripts/set-replicas.sh "$gw" "$id"
    export REPLICAS_GATEWAY="$gw" REPLICAS_IDENTITY="$id"
    run_campaign="${CAMPAIGN}-gw${gw}-id${id}"

    if [ "$WARMUP" = 1 ] && [ "$rep" = 1 ]; then
      echo ">>> calentamiento gw=${gw} id=${id}"
      MODE=warmup RAMP_S=5 HOLD_S=15 CAMPAIGN="$run_campaign" $RUN >/dev/null || true
      sleep "$COOLDOWN"
    fi

    for level in "${LEVEL_LIST[@]}"; do
      echo ">>> rep ${rep} gw=${gw} id=${id} VUs=${level}"
      file="${RESULTS_DIR}/${run_campaign}-vus$(printf '%04d' "$level")-rep${rep}.json"
      rm -f "$file"
      $RUN "$level" "$rep" "$run_campaign" || echo "!!! rep ${rep} gw=${gw} id=${id} VUs=${level}: k6 no pudo completar la corrida"
      if [ "$(python3 -c "print(1 if $(last_error_pct "$file") > 1 else 0)")" = 1 ]; then
        reset_stack
      else
        sleep "$COOLDOWN"
      fi
    done
  done
done

echo "Listo. Análisis: python3 performance-tests/analysis/analyze_replicas.py"

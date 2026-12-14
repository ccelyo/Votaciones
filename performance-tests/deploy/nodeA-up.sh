#!/usr/bin/env bash
# Nodo A: levanta el SUT de rendimiento y sus tres réplicas del Gateway.
# Uso: bash performance-tests/deploy/nodeA-up.sh   (desde la raíz del repo)
set -euo pipefail

cd "$(dirname "$0")/../.."
P="${P:-votaciones-perf}"
GATEWAY_PORT="${GATEWAY_PORT:-8088}"
WEB_PORT="${WEB_PORT:-3000}"
export COMPOSE_PARALLEL_LIMIT="${COMPOSE_PARALLEL_LIMIT:-1}"

COMPOSE=(docker compose -f docker-compose.yml -f performance-tests/deploy/docker-compose.perf.yml -p "$P")

"${COMPOSE[@]}" config --quiet
# El WAF publica la API; las réplicas adicionales y el interop-adapter completan
# los upstreams que comprueba /readyz.
"${COMPOSE[@]}" up -d --build platform waf gateway-1 gateway-2 gateway-3 interop-adapter

echo "Esperando a que el Gateway responda ready (todos los servicios en ok; hasta 5 min)..."
for _ in $(seq 1 60); do
  if curl --cacert .dev-certs/ca-public/ca.crt -fsS "https://localhost:${GATEWAY_PORT}/readyz" >/dev/null 2>&1; then
    echo "Gateway listo:"; curl --cacert .dev-certs/ca-public/ca.crt -fsS "https://localhost:${GATEWAY_PORT}/readyz"; echo
    echo "Frontend:"; curl --cacert .dev-certs/ca-public/ca.crt -fsSI "https://localhost:${WEB_PORT}" | head -1
    exit 0
  fi
  sleep 5
done
echo "El Gateway no quedó listo. Revisa: ${COMPOSE[*]} ps / logs" >&2
exit 1

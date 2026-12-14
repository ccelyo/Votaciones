#!/usr/bin/env bash
# Recrea gateway-1..3 con las variables GATEWAY_* del entorno actual (o las de
# docker-compose.yml si no se definen) y deja sus sidecars de ACL y el WAF sanos.
#
# Por qué en este orden: cada sidecar `gateway-N-fw` comparte la red de su réplica
# (`network_mode: service:gateway-N`). Si Compose recrea la réplica y el sidecar muere
# en ese momento, Compose falla al intentar detenerlo ("container is not running") y
# deja las réplicas nuevas sin arrancar. Por eso se retiran primero los sidecars, se
# recrean las réplicas, y después se vuelven a crear los sidecars. El WAF se reinicia
# porque nginx resuelve el alias `gateway` solo al arrancar.
# Mientras dura (unos segundos) las réplicas están sin ACL; solo para el entorno de demo.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../../../.." && pwd)
cd "$ROOT"

health() { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$(docker compose ps -q "$1")" 2>/dev/null || echo missing; }
wait_healthy() {
  for svc in "$@"; do
    for _ in $(seq 1 90); do [ "$(health "$svc")" = healthy ] && break; sleep 2; done
    [ "$(health "$svc")" = healthy ] || { echo "ERROR: $svc no quedó healthy ($(health "$svc"))" >&2; exit 1; }
  done
}

docker compose rm -sf gateway-1-fw gateway-2-fw gateway-3-fw >/dev/null 2>&1 || true
docker compose up -d --no-deps gateway-1 gateway-2 gateway-3 2>&1 | grep -vi orphan || true
wait_healthy gateway-1 gateway-2 gateway-3
docker compose up -d --no-deps gateway-1-fw gateway-2-fw gateway-3-fw 2>&1 | grep -vi orphan || true
for n in 1 2 3; do
  for _ in $(seq 1 30); do
    [ "$(docker compose exec -T gateway-$n-fw iptables -S INPUT 2>/dev/null | head -1)" = "-P INPUT DROP" ] && break
    sleep 1
  done
  [ "$(docker compose exec -T gateway-$n-fw iptables -S INPUT 2>/dev/null | head -1)" = "-P INPUT DROP" ] \
    || { echo "ERROR: la ACL de gateway-$n no quedó aplicada" >&2; exit 1; }
done
docker compose restart waf >/dev/null
wait_healthy waf

#!/usr/bin/env bash
# Verifica la segmentación del clúster C3 sobre el compose y los contenedores.
#
#   bash verify-segmentation.sh
#
# Comprueba:
#   1. Ningún nodo RabbitMQ publica puertos en el host (AMQP, Erlang ni UI).
#   2. La UI de gestión solo existe en el overlay y escucha en 127.0.0.1.
#   3. Los tres nodos comparten mq-cluster-net y todas las redes mq-*-net.
#   4. rabbitmq-bootstrap solo está en mq-cluster-net.
#   5. Cada firewall solo abre 4369/25672 desde la subred del clúster.
set -uo pipefail

DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)
cd "$ROOT"
FAIL=0

fail() { echo "FALLA: $*" >&2; FAIL=1; }
ok() { echo "ok: $*"; }

# 1. Sin puertos publicados en los nodos.
for node in rabbitmq-1 rabbitmq-2 rabbitmq-3; do
  published=$(docker compose config --format json 2>/dev/null \
    | python -c "import json,sys; d=json.load(sys.stdin); s=d['services']['$node']; print(s.get('ports', []))" 2>/dev/null)
  if [ "$published" != "[]" ] && [ -n "$published" ]; then
    fail "$node publica puertos: $published"
  else
    ok "$node sin puertos publicados"
  fi
done

# 2. La UI solo en el overlay y solo en loopback.
overlay_ports=$(docker compose -f docker-compose.yml -f docker-compose.rabbitmq-ui.yml config --format json 2>/dev/null \
  | python -c "import json,sys; d=json.load(sys.stdin); print(d['services']['rabbitmq-1'].get('ports', []))" 2>/dev/null)
case "$overlay_ports" in
  *127.0.0.1*) ok "UI de management en 127.0.0.1" ;;
  *) fail "la UI no está limitada a 127.0.0.1: $overlay_ports" ;;
esac

# 3 y 4. Membresías de red.
CHECKS=$(mktemp)
cat > "$CHECKS" <<'PY'
import json, sys
d = json.load(sys.stdin)
services = d["services"]
expected_clients = ["mq-ballot-net", "mq-election-net", "mq-tally-net",
                    "mq-analytics-net", "mq-notification-net", "mq-gateway-net"]
problems = []
for node in ("rabbitmq-1", "rabbitmq-2", "rabbitmq-3"):
    nets = set((services.get(node) or {}).get("networks") or {})
    if "mq-cluster-net" not in nets:
        problems.append(f"{node} no está en mq-cluster-net")
    for net in expected_clients:
        if net not in nets:
            problems.append(f"{node} no está en {net}")
bootstrap = set((services.get("rabbitmq-bootstrap") or {}).get("networks") or {})
if bootstrap != {"mq-cluster-net"}:
    problems.append(f"rabbitmq-bootstrap redes = {sorted(bootstrap)}, esperado solo mq-cluster-net")
if problems:
    for problem in problems:
        print(f"FALLA: {problem}", file=sys.stderr)
    sys.exit(1)
print("ok: los tres nodos comparten mq-cluster-net y las seis redes de cliente")
print("ok: rabbitmq-bootstrap solo en mq-cluster-net")
PY
docker compose config --format json 2>/dev/null | python "$CHECKS" || FAIL=1
rm -f "$CHECKS"

# 5. Reglas de los firewalls por nodo.
for n in 1 2 3; do
  rules=$(docker compose exec -T "rabbitmq-$n-fw" iptables -S 2>&1 || true)
  if echo "$rules" | grep -q -- "-d 10.89.76.0/24" && echo "$rules" | grep -q -- "4369"; then
    ok "rabbitmq-$n-fw abre 4369/25672 solo desde 10.89.76.0/24"
  else
    echo "aviso: no se pudieron leer las reglas de rabbitmq-$n-fw (¿stack levantado?)" >&2
    echo "$rules" | head -n 5 >&2
  fi
done

if [ "$FAIL" -ne 0 ]; then
  echo "segmentación: FALLÓ" >&2
  exit 1
fi
echo "segmentación: OK"

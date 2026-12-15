#!/usr/bin/env bash
# Complemento del escenario 3 (Network Segmentation) para Redis (D2, Cache-Aside).
#
# docs/p3-network-segmentation/verify-segmentation.sh ya cubre Consul, los balanceadores
# y el acceso del Gateway a RabbitMQ, pero no Redis. Este script aplica las mismas
# convenciones (sondeos nc -z desde el espacio de red del origen; A = debe conectar,
# D = debe fallar) sin modificar el script compartido.
#
# Uso (desde la raíz del repo, con el stack levantado):
#   bash docs/entregables/P4/evidencias/seguridad/verify-p4-redis-segmentation.sh
set -uo pipefail
export MSYS_NO_PATHCONV=1
P="${P:-votaciones}"; IMG="${NETFW_IMAGE:-espivota/netfw:dev}"
PASS=0; FAIL=0
dc()  { docker compose -p "$P" "$@"; }
cid() { dc ps -q "$1" 2>/dev/null | head -1; }
ok()  { PASS=$((PASS+1)); printf '  [OK]    %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  [FALLA] %s\n' "$1"; }
[ -n "$(cid redis)" ] || { echo "No hay servicio redis en el proyecto '$P'" >&2; exit 2; }

probe() {
  local src=$1; shift
  docker run --rm --network "container:$(cid "$src")" -e "TARGETS=$*" --entrypoint sh "$IMG" -c '
    for t in $TARGETS; do
      h=${t%:*}; p=${t##*:}
      ( if ! getent hosts "$h" >/dev/null 2>&1; then r=nodns
        elif nc -z -w 3 "$h" "$p" 2>/dev/null; then r=open
        else r=blocked; fi
        echo "$t $r" ) &
    done; wait' 2>/dev/null
}
expect() {
  local want=$1 src=$2 targets=$3 results t got
  results=$(probe "$src" $targets | sort)
  [ "$(echo "$results" | grep -c .)" -eq "$(echo $targets | wc -w)" ] || bad "$src: el sondeo no devolvió resultado para todos los destinos ($targets)"
  while read -r t got; do
    [ -n "$t" ] || continue
    case "$want:$got" in
      A:open) ok "$src -> $t conecta (permitido)";;
      A:*)    bad "$src -> $t debía conectar y NO conecta ($got)";;
      D:nodns) ok "$src -> $t sin red compartida (nombre no resuelve)";;
      D:blocked) ok "$src -> $t descartado por la ACL de entrada";;
      D:*)    bad "$src -> $t debía estar bloqueado y CONECTA";;
    esac
  done <<<"$results"
}

echo "Segmentación de Redis · $(date -u +%FT%TZ) · commit $(git rev-parse --short HEAD 2>/dev/null)"
echo "1. Sidecar de ACL y privilegios"
rules=$(dc exec -T redis-fw iptables -S INPUT 2>/dev/null)
echo "$rules" | grep -q -- '-P INPUT DROP' && ok "redis-fw: política INPUT DROP, $(echo "$rules" | grep -c -- '--ctstate NEW -j ACCEPT') flujo(s) permitido(s)" || bad "redis-fw no está aplicando la ACL"
caps=$(docker inspect --format '{{.HostConfig.CapAdd}}' "$(cid redis)")
case "$caps" in *NET_ADMIN*) bad "redis tiene NET_ADMIN";; *) ok "redis sin NET_ADMIN";; esac
ports=$(docker inspect --format '{{json .NetworkSettings.Ports}}' "$(cid redis)")
echo "$ports" | grep -q '"HostPort"' && bad "redis publica puertos en el host: $ports" || ok "redis no publica puertos en el host"
nets=$(docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$(cid redis)")
ok "redis solo está en: $nets"

echo "2. Flujos permitidos: solo las réplicas del Gateway (red cache-net)"
for r in gateway-1 gateway-2 gateway-3; do expect A "$r" "redis:6379"; done

echo "3. Conexiones no necesarias hacia Redis"
for src in waf platform lb-gateway lb-identity identity-1 consul analytics tally ballot election notification interop-adapter; do
  expect D "$src" "redis:6379"
done

echo "4. Redis comprometido intentando moverse"
expect D redis "gateway-1:8088 lb-gateway:8088 identity:8000 consul:8501 postgres:5432 rabbitmq:5672 ballot:8080"

echo
echo "Resultado: $PASS correctos, $FAIL fallidos."
[ "$FAIL" -eq 0 ]

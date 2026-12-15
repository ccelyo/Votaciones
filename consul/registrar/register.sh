#!/bin/sh
# Auto-registro de una instancia en Consul (Prototipo 4, Service Discovery).
#
# Corre como sidecar en el espacio de red de la instancia (`network_mode:
# service:<x>`), igual que los `*-fw`. Así la instancia se registra con su propia
# dirección sin cambiar el código del servicio, y el sidecar vive y muere con ella.
#
#   1. Toma la IP de la instancia en la red por la que la llama el balanceador
#      (REG_NET_PREFIX, p. ej. 10.89.71. = lb-gw-net).
#   2. La registra en Consul (PUT /v1/agent/service/register, mTLS) con un health
#      check HTTPS que ejecuta Consul contra REG_CHECK_URL. Consul es quien decide
#      si la instancia está sana; el sidecar no informa salud.
#   3. Cada 10 s comprueba que el registro sigue ahí (p. ej. si Consul se reinició
#      sin datos) y lo repone. No re-registra si ya existe: eso reiniciaría el check.
#   4. Al detenerse (SIGTERM) da de baja la instancia. Si la instancia muere de
#      golpe, el check pasa a critical y Consul la borra tras
#      REG_DEREGISTER_AFTER; mientras tanto el balanceador ya no la usa.
#
# Variables: REG_SERVICE (nombre lógico), REG_ID (réplica), REG_PORT, REG_NET_PREFIX,
# REG_CHECK_URL, CONSUL_URL, REG_CHECK_INTERVAL, REG_CHECK_TIMEOUT, REG_DEREGISTER_AFTER.
set -eu

: "${REG_SERVICE:?}" "${REG_ID:?}" "${REG_PORT:?}" "${REG_NET_PREFIX:?}" "${REG_CHECK_URL:?}"
CONSUL_URL="${CONSUL_URL:-https://consul:8501}"
INTERVAL="${REG_CHECK_INTERVAL:-2s}"
TIMEOUT="${REG_CHECK_TIMEOUT:-1s}"
DEREGISTER_AFTER="${REG_DEREGISTER_AFTER:-1m}"

consul() {
  curl -sS --fail -m 5 --cacert /run/ca/ca.crt --cert /run/certs/tls.crt --key /run/certs/tls.key "$@"
}

addr=""
for _ in $(seq 1 30); do
  addr=$(ip -4 -o addr show | awk '{split($4, a, "/"); print a[1]}' | grep "^${REG_NET_PREFIX}" | head -1 || true)
  [ -n "$addr" ] && break
  sleep 1
done
[ -n "$addr" ] || { echo "$REG_ID: sin dirección en ${REG_NET_PREFIX}0/24"; exit 1; }

payload=$(cat <<EOF
{
  "ID": "$REG_ID",
  "Name": "$REG_SERVICE",
  "Address": "$addr",
  "Port": $REG_PORT,
  "Tags": ["replica"],
  "Meta": { "replica": "$REG_ID" },
  "Check": {
    "CheckID": "$REG_ID-https",
    "Name": "HTTPS $REG_CHECK_URL",
    "HTTP": "$REG_CHECK_URL",
    "Method": "GET",
    "Interval": "$INTERVAL",
    "Timeout": "$TIMEOUT",
    "SuccessBeforePassing": 1,
    "FailuresBeforeCritical": 2,
    "DeregisterCriticalServiceAfter": "$DEREGISTER_AFTER"
  }
}
EOF
)

register() {
  consul -X PUT --data "$payload" "$CONSUL_URL/v1/agent/service/register?replace-existing-checks=true" >/dev/null
}

deregister() {
  consul -X PUT "$CONSUL_URL/v1/agent/service/deregister/$REG_ID" >/dev/null 2>&1 \
    && echo "$REG_ID dado de baja en Consul" || echo "$REG_ID: no se pudo dar de baja (Consul la borrará al fallar el check)"
}

registered() {
  consul -o /dev/null "$CONSUL_URL/v1/agent/service/$REG_ID" 2>/dev/null
}

# Consul puede tardar en elegir líder tras arrancar.
ok=""
for _ in $(seq 1 60); do
  if register 2>/dev/null; then ok=1; break; fi
  sleep 1
done
[ -n "$ok" ] || { echo "$REG_ID: Consul no responde en $CONSUL_URL"; exit 1; }
echo "$REG_ID registrado en Consul como '$REG_SERVICE' en $addr:$REG_PORT (check $REG_CHECK_URL cada $INTERVAL)"

trap 'deregister; exit 0' TERM INT

while :; do
  sleep 10 &
  wait $! || true
  # Si la instancia se reinicia, Docker le crea un espacio de red nuevo y este
  # sidecar queda en el viejo: sale con error y `restart: unless-stopped` lo
  # vuelve a unir al actual (mismo mecanismo que security/netfw/acl.sh).
  if ! grep -qE '^ *eth[0-9]+:' /proc/net/dev; then
    echo "El espacio de red de $REG_ID cambió (instancia reiniciada): se vuelve a registrar"; exit 1
  fi
  if ! registered; then
    register && echo "$REG_ID no estaba en el catálogo: registrado de nuevo" || echo "$REG_ID: Consul no responde, se reintenta"
  fi
done

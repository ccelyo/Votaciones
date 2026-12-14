#!/usr/bin/env bash
# Muestra el catálogo de Consul (instancias de gateway e identity con su health
# check) y el upstream que consul-template generó en cada balanceador.
#
#   bash docs/entregables/P4/evidencias/c2-service-discovery/catalog.sh
#
# Consulta la API HTTPS de Consul desde lb-gateway, con su certificado mTLS.
set -euo pipefail
P="${P:-votaciones}"
dc() { docker compose -p "$P" "$@"; }

consul_get() {
  dc exec -T lb-gateway curl -sS --fail -m 5 --cacert /run/ca/ca.crt \
    --cert /run/certs/tls.crt --key /run/certs/tls.key "https://consul:8501$1"
}

for svc in gateway identity; do
  echo "== Consul: servicio '$svc' (/v1/health/service/$svc)"
  consul_get "/v1/health/service/$svc" | python3 -c '
import json, sys
rows = json.load(sys.stdin)
if not rows:
    print("   (sin instancias registradas)")
for r in sorted(rows, key=lambda r: r["Service"]["ID"]):
    s = r["Service"]
    checks = [c for c in r["Checks"] if c["ServiceID"]]
    status = checks[0]["Status"] if checks else "?"
    out = (checks[0].get("Output") or "").strip().splitlines()
    first = out[0][:70] if out else ""
    print("   %-11s %-17s %-9s %s" % (s["ID"], "%s:%s" % (s["Address"], s["Port"]), status, first))
'
done

for lb in lb-gateway lb-identity; do
  echo "== Upstream de $lb (generado por consul-template)"
  dc exec -T "$lb" sh -c "grep -E '^ *server [0-9]' /etc/nginx/stream.d/backend.conf" | sed 's/^ */   /'
done

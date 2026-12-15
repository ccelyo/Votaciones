#!/usr/bin/env bash
# Verificación del escenario D1 (Load Balancer): aislamiento, mTLS, reparto y falla de réplicas.
#
#   docker compose up -d --build            # stack completo, sin el override de rendimiento
#   bash lb/scripts/verify-lb.sh            # P=<proyecto> si no es "votaciones"
#
# Provoca fallas reales (docker compose kill gateway-2 / identity-2) y las revierte al
# terminar. Sale con código 1 si alguna comprobación falla.
#
# Entorno: curl y python3 en el equipo; WAF publicado en https://localhost:${GATEWAY_PORT:-8088}.
# Usuarios de desarrollo (docker-compose.yml): votante1 / prueba123, MFA 123456.
set -u

cd "$(dirname "$0")/../.."
P="${P:-votaciones}"
PORT="${GATEWAY_PORT:-8088}"
CA=".dev-certs/ca-public/ca.crt"
API="https://localhost:${PORT}"
DC=(docker compose -p "$P")
FAILS=0

pass() { printf '  PASS  %s\n' "$1"; }
fail() { printf '  FAIL  %s\n' "$1"; FAILS=$((FAILS + 1)); }
check() { # <descripción> <comando...>
  local msg="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$msg"; else fail "$msg"; fi
}
section() { printf '\n== %s ==\n' "$1"; }
http_code() { curl --silent --output /dev/null --write-out '%{http_code}' --cacert "$CA" "$@"; }

# IP de cada réplica en la red de su balanceador -> nombre (para leer los logs de nginx).
replica_ips() { # <servicio> <red>
  local svc="$1" net="$2" i cid ip
  for i in 1 2 3; do
    cid="$("${DC[@]}" ps -q "$svc-$i" 2>/dev/null)"
    [ -n "$cid" ] || continue
    ip="$(docker inspect -f "{{(index .NetworkSettings.Networks \"${P}_${net}\").IPAddress}}" "$cid" 2>/dev/null)"
    [ -n "$ip" ] && echo "$ip $svc-$i"
  done
}

# Reparto: cuenta, en los logs de un balanceador desde $2, cuántas peticiones fue a cada réplica.
distribution() { # <lb> <desde> <servicio> <red>
  local map; map="$(replica_ips "$3" "$4")"
  "${DC[@]}" logs --no-log-prefix --since "$2" "$1" 2>/dev/null | python3 -c '
import json, sys
names = dict(l.split() for l in """'"$map"'""".splitlines() if l.strip())
counts = {}
for line in sys.stdin:
    line = line.strip()
    if not line.startswith("{"):
        continue
    try:
        entry = json.loads(line)
    except ValueError:
        continue
    # Con reintentos nginx lista varias direcciones ("a, b"): cuenta la última, la que respondió.
    last = entry.get("upstream", "").split(",")[-1].strip().rsplit(":", 1)[0]
    counts[names.get(last, last or "-")] = counts.get(names.get(last, last or "-"), 0) + 1
print(" ".join(f"{k}={v}" for k, v in sorted(counts.items())) or "(sin tráfico)")
'
}

restore() {
  "${DC[@]}" start gateway-2 gateway-2-fw identity-2 identity-2-fw >/dev/null 2>&1
}
trap restore EXIT

section "1. Configuración de nginx"
check "lb-gateway: nginx -t"  "${DC[@]}" exec -T lb-gateway  nginx -t
check "lb-identity: nginx -t" "${DC[@]}" exec -T lb-identity nginx -t
for lb in lb-gateway lb-identity; do
  if "${DC[@]}" exec -T "$lb" cat /etc/nginx/upstreams/${lb#lb-}.conf | grep -q 'least_conn'; then
    pass "$lb usa least_conn"
  else fail "$lb usa least_conn"; fi
done

section "2. Aislamiento: solo se llega a las réplicas por su balanceador"
check "WAF resuelve lb-gateway"                  "${DC[@]}" exec -T waf getent hosts lb-gateway
check "WAF NO resuelve gateway-1 (sin red común)" bash -c "! ${DC[*]} exec -T waf getent hosts gateway-1"
check "WAF NO resuelve identity-1"                bash -c "! ${DC[*]} exec -T waf getent hosts identity-1"
check "Gateway resuelve lb-identity"             "${DC[@]}" exec -T gateway-1 getent hosts lb-identity
check "Gateway NO resuelve identity-1 (sin red común)" bash -c "! ${DC[*]} exec -T gateway-1 getent hosts identity-1"

section "3. mTLS y lista de clientes"
code_nocert="$("${DC[@]}" exec -T waf curl -s -o /dev/null -w '%{http_code}' --cacert /run/ca/ca.crt https://lb-gateway:8088/healthz 2>/dev/null)"
[ "$code_nocert" != "200" ] && pass "lb-gateway rechaza al cliente sin certificado (HTTP $code_nocert)" || fail "lb-gateway aceptó una conexión sin certificado"
code_waf="$("${DC[@]}" exec -T waf curl -s -o /dev/null -w '%{http_code}' --cacert /run/ca/ca.crt --cert /run/certs/tls.crt --key /run/certs/tls.key https://lb-gateway:8088/healthz)"
[ "$code_waf" = "200" ] && pass "WAF (CN=waf) llega al Gateway a través de lb-gateway: HTTP $code_waf" || fail "WAF no llegó al Gateway: HTTP $code_waf"
code_other="$("${DC[@]}" exec -T lb-gateway curl -s -o /dev/null -w '%{http_code}' --cacert /run/ca/ca.crt --cert /run/certs/tls.crt --key /run/certs/tls.key https://localhost:8088/healthz)"
[ "$code_other" = "403" ] && pass "cliente válido pero fuera de la lista (CN=lb-gateway): HTTP 403" || fail "CN no permitido devolvió HTTP $code_other (se esperaba 403)"
code_direct="$("${DC[@]}" exec -T lb-identity curl -s -o /dev/null -w '%{http_code}' --cacert /run/ca/ca.crt --cert /run/certs/tls.crt --key /run/certs/tls.key https://localhost:8000/.well-known/jwks.json)"
[ "$code_direct" = "403" ] && pass "lb-identity solo admite CN=gateway: HTTP 403 para CN=lb-identity" || fail "lb-identity devolvió HTTP $code_direct (se esperaba 403)"
jwks="$(http_code "${API}/api/auth/me")"
[ "$jwks" = "401" ] && pass "camino completo WAF -> lb-gateway -> gateway -> lb-identity -> identity: /api/auth/me sin token = 401" || fail "/api/auth/me sin token devolvió HTTP $jwks"

section "4. Reparto least_conn (60 peticiones)"
T0="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
sleep 1
bad=0
for _ in $(seq 1 60); do [ "$(http_code "${API}/healthz")" = "200" ] || bad=$((bad + 1)); done
sleep 1
dist="$(distribution lb-gateway "$T0" gateway lb-gw-net)"
echo "  lb-gateway -> $dist"
[ "$bad" = 0 ] && pass "60/60 respuestas 200" || fail "$bad respuestas distintas de 200"
n="$(echo "$dist" | tr ' ' '\n' | grep -c '^gateway-')"
[ "$n" = 3 ] && pass "las tres réplicas del Gateway reciben tráfico" || fail "solo $n réplicas del Gateway recibieron tráfico"
if "${DC[@]}" logs --no-log-prefix --since "$T0" lb-gateway | grep -q '/healthz\|/api'; then
  fail "los logs del balanceador contienen rutas (no deben incluirlas)"
else pass "los logs del balanceador no incluyen rutas, IP ni cabeceras"; fi

section "5. Falla de una réplica del Gateway (kill gateway-2)"
"${DC[@]}" kill gateway-2 >/dev/null 2>&1
sleep 1
T1="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
bad=0
for _ in $(seq 1 60); do [ "$(http_code "${API}/healthz")" = "200" ] || bad=$((bad + 1)); done
sleep 1
dist="$(distribution lb-gateway "$T1" gateway lb-gw-net)"
echo "  lb-gateway -> $dist"
[ "$bad" = 0 ] && pass "con gateway-2 caída: 60/60 respuestas 200 (el balanceador reintenta y la saca de rotación)" || fail "con gateway-2 caída hubo $bad respuestas distintas de 200"
echo "$dist" | grep -q 'gateway-2=' && fail "gateway-2 siguió recibiendo respuestas estando caída" || pass "gateway-2 no atiende peticiones mientras está caída"
"${DC[@]}" start gateway-2 gateway-2-fw >/dev/null 2>&1
for _ in $(seq 1 30); do
  [ "$("${DC[@]}" ps --format '{{.Health}}' gateway-2 2>/dev/null)" = "healthy" ] && break; sleep 2
done
sleep 7   # fail_timeout=5 s: nginx vuelve a probar la réplica
T2="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
for _ in $(seq 1 60); do http_code "${API}/healthz" >/dev/null; done
sleep 1
dist="$(distribution lb-gateway "$T2" gateway lb-gw-net)"
echo "  lb-gateway tras recuperarla -> $dist"
echo "$dist" | grep -q 'gateway-2=' && pass "gateway-2 vuelve a recibir tráfico sin recargar nginx" || fail "gateway-2 no volvió a recibir tráfico"

section "6. Falla de una réplica de Identity (kill identity-2), con sesión real"
challenge="$(curl -s --cacert "$CA" -H 'Content-Type: application/json' -d '{"username":"votante1","password":"prueba123"}' "${API}/api/auth/login" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("challenge_id",""))' 2>/dev/null)"
token="$(curl -s --cacert "$CA" -H 'Content-Type: application/json' -d "{\"challenge_id\":\"${challenge}\",\"code\":\"123456\"}" "${API}/api/auth/login/mfa" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("access_token",""))' 2>/dev/null)"
if [ -z "$token" ]; then
  fail "no se pudo iniciar sesión como votante1 (¿stack sano? ¿límite de tasa?)"
else
  pass "login + MFA por WAF -> lb-gateway -> gateway -> lb-identity"
  "${DC[@]}" kill identity-2 >/dev/null 2>&1
  sleep 1
  T3="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  bad=0
  for _ in $(seq 1 40); do [ "$(http_code -H "Authorization: Bearer $token" "${API}/api/auth/me")" = "200" ] || bad=$((bad + 1)); done
  sleep 1
  echo "  lb-identity -> $(distribution lb-identity "$T3" identity lbid-identity-net)"
  [ "$bad" = 0 ] && pass "con identity-2 caída: 40/40 GET /api/auth/me = 200" || fail "con identity-2 caída hubo $bad respuestas distintas de 200"
  "${DC[@]}" start identity-2 identity-2-fw >/dev/null 2>&1
fi

printf '\n'
if [ "$FAILS" = 0 ]; then echo "Resultado: todas las comprobaciones pasaron."; else echo "Resultado: $FAILS comprobación(es) fallaron."; exit 1; fi

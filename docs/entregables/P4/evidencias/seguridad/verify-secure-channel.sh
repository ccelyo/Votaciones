#!/usr/bin/env bash
# Escenario de seguridad 1 (Secure Channel: TLS y mTLS) sobre la topología integrada del
# Prototipo 4: réplicas gateway-1..3 / identity-1..3 detrás de los balanceadores de capa 4
# lb-gateway / lb-identity (D1, alimentados por Consul, C2), Redis para la caché de lectura
# (D2), canal entre réplicas del Gateway e interoperabilidad SOAP.
#
# Versión anterior (topología sin D1/D2/C2): la usó run3; su salida está en results/run3.
# Cambios de topología que obligan a cambiar las sondas:
#   - El WAF y Platform solo llegan a lb-gateway (alias "gateway"): las réplicas se sondean
#     desde el espacio de red del balanceador, por su red propia (lb-gw-net).
#   - Las réplicas del Gateway solo llegan a Identity por lb-identity (alias "identity"):
#     identity-1..3 se sondean desde lb-identity, por lbid-identity-net.
#   - Los balanceadores son de capa 4 (nginx stream): el mTLS sigue siendo extremo a extremo
#     y el certificado que recibe el cliente es el del servicio, no el del balanceador.
#
# SOLO LECTURA salvo un aviso de invalidación con un hash inexistente (no afecta a ninguna
# sesión). Las sondas internas corren en contenedores efímeros (espivota/netfw:dev) que
# comparten el espacio de red del origen, con el certificado que se indica.
#
# Uso (desde la raíz del repo, con el stack levantado):
#   bash docs/entregables/P4/evidencias/seguridad/verify-secure-channel.sh
# Variables: P (proyecto Compose, "votaciones"), GATEWAY_PORT (8088), WEB_PORT (3000).
# Sale con 1 si alguna comprobación falla. Lo que no se puede ejecutar o queda fuera del
# alcance se informa como NO EJECUTADO y no cuenta como correcto.
set -uo pipefail
# Git Bash (Windows) reescribe los argumentos que empiezan por "/" (p. ej. /ca/ca.crt)
# antes de pasarlos a docker.exe. Las rutas del host de este script son relativas.
export MSYS_NO_PATHCONV=1

P="${P:-votaciones}"
GW="${GATEWAY_PORT:-8088}"; WEB="${WEB_PORT:-3000}"
CERTS=".dev-certs"; CA="$CERTS/ca-public/ca.crt"
IMG="${NETFW_IMAGE:-espivota/netfw:dev}"
PASS=0; FAIL=0; SKIP=0

dc()  { docker compose -p "$P" "$@"; }
cid() { dc ps -q "$1" 2>/dev/null | head -1; }
# netip <servicio> <red>: IP del servicio en esa red del proyecto.
netip() { docker inspect --format '{{with index .NetworkSettings.Networks "'"${P}_$2"'"}}{{.IPAddress}}{{end}}' "$(cid "$1")"; }
ok()  { PASS=$((PASS+1)); printf '  [OK]    %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  [FALLA] %s\n' "$1"; }
skip(){ SKIP=$((SKIP+1)); printf '  [NO EJECUTADO] %s\n' "$1"; }

[ -f "$CA" ] || { echo "No se encuentra $CA (¿se levantó el stack?)" >&2; exit 2; }
[ -n "$(cid waf)" ] || { echo "El proyecto '$P' no tiene el WAF levantado" >&2; exit 2; }
[ -n "$(cid lb-gateway)" ] || { echo "No hay lb-gateway: esta versión es para la topología con D1/C2" >&2; exit 2; }
CERTS_ABS=$(cd "$CERTS" && pwd)

# sh_from <origen> <dir-certificado|-> <script sh> [args]: ejecuta un script en el espacio de
# red del origen con la CA en /ca y, si se indica, el certificado de cliente en /c.
sh_from() {
  local src=$1 cert=$2 script=$3; shift 3
  local mounts=(-v "$CERTS_ABS/ca-public:/ca:ro")
  [ "$cert" != "-" ] && mounts+=(-v "$CERTS_ABS/$cert:/c:ro")
  docker run --rm --network "container:$(cid "$src")" "${mounts[@]}" --entrypoint sh "$IMG" -c "$script" sh "$@" 2>/dev/null
}

# curl_from <origen> <dir-certificado|-> <url> [opciones curl...] -> "<código_http> <exit_curl>"
#   Opción especial --no-ca: no confiar en la CA local.
curl_from() {
  local src=$1 cert=$2 url=$3; shift 3
  local args=() trust=(--cacert /ca/ca.crt)
  [ "$cert" != "-" ] && args+=(--cert /c/tls.crt --key /c/tls.key)
  local extra=()
  for a in "$@"; do if [ "$a" = --no-ca ]; then trust=(); else extra+=("$a"); fi; done
  sh_from "$src" "$cert" 'code=$(curl -s -o /dev/null -m 8 -w "%{http_code}" "$@"); echo "$code $?"' \
    "${trust[@]}" "${args[@]}" "${extra[@]}" "$url"
}

expect_ok() {
  local desc=$1; shift; local r; r=$(curl_from "$@")
  case "${r%% *}" in 2??|3??) ok "$desc → HTTP ${r%% *}";; *) bad "$desc → esperado 2xx, obtenido HTTP ${r%% *} (curl exit ${r##* })";; esac
}
expect_reject() {
  local desc=$1; shift; local r; r=$(curl_from "$@")
  if [ "${r%% *}" = 000 ] && [ "${r##* }" != 0 ]; then ok "$desc → rechazado (sin respuesta HTTP, curl exit ${r##* })"
  else bad "$desc → debía rechazarse y respondió HTTP ${r%% *} (curl exit ${r##* })"; fi
}
expect_plain_reject() {
  local desc=$1; shift; local r; r=$(curl_from "$@")
  [ "${r%% *}" = 000 ] && ok "$desc → rechazado (curl exit ${r##* })" || bad "$desc → HTTP ${r%% *}"
}
expect_untrusted() {
  local desc=$1; shift; local r; r=$(curl_from "$@" --no-ca)
  [ "${r##* }" = 60 ] && ok "$desc → certificado no verificado (curl exit 60)" || bad "$desc → curl exit ${r##* } (esperado 60)"
}
# served_san <origen> <host:puerto> <sni> <dir-certificado>: SAN del certificado que presenta el servidor.
served_san() {
  sh_from "$1" "$4" 'openssl s_client -connect "$1" -servername "$2" -CAfile /ca/ca.crt -cert /c/tls.crt -key /c/tls.key </dev/null 2>/dev/null \
    | openssl x509 -noout -ext subjectAltName 2>/dev/null | tail -1' "$2" "$3" | sed 's/^ *//'
}

echo "Secure Channel (topología integrada) · $(date -u +%FT%TZ) · commit $(git rev-parse --short HEAD 2>/dev/null)"

# --- 1. Borde: cliente -> WAF ---------------------------------------------------
echo "1. Cliente -> WAF (puertos publicados)"
for port in "$GW" "$WEB"; do
  out=$(openssl s_client -connect "localhost:$port" -servername localhost -CAfile "$CA" </dev/null 2>&1)
  proto=$(echo "$out" | grep -oE 'New, TLSv1\.[0-9]' | head -1 | sed 's/New, //')
  if echo "$out" | grep -q 'Verify return code: 0 (ok)' && [ "$proto" = TLSv1.3 ]; then
    ok "localhost:$port: $proto, certificado verificado con la CA local (Verify return code: 0)"
  else bad "localhost:$port: protocolo '${proto:-?}', verificación: $(echo "$out" | grep -m1 'Verify return code' || echo 'sin resultado')"; fi
done
out=$(openssl s_client -connect "localhost:$GW" -servername localhost -CAfile "$CA" -tls1_2 </dev/null 2>&1)
echo "$out" | grep -q 'Verify return code: 0 (ok)' && ok "localhost:$GW acepta TLS 1.2 (mínimo configurado)" || bad "localhost:$GW no acepta TLS 1.2"
out=$(openssl s_client -connect "localhost:$GW" -servername localhost -tls1_1 -cipher 'DEFAULT:@SECLEVEL=0' </dev/null 2>&1)
if echo "$out" | grep -qiE 'no protocols available|unsupported protocol.*client|wrong version number.*client'; then
  skip "localhost:$GW con TLS 1.1: el cliente openssl local no puede ofrecer TLS 1.1"
# openssl imprime "Protocol: TLSv1.1" aunque el handshake falle (es la versión intentada);
# solo hay negociación si hay suite: "New, TLSv1.x, Cipher is <algo distinto de (NONE)>".
elif echo "$out" | grep -qE 'New, TLSv1(\.1)?, Cipher is [A-Z0-9]'; then bad "localhost:$GW negoció TLS 1.1"
else ok "localhost:$GW rechaza TLS 1.1 ($(echo "$out" | grep -m1 -oiE 'alert [a-z ]+|handshake failure|no cipher|protocol version' || echo 'sin handshake'))"; fi
c=$(curl -s -o /dev/null -m 8 -w '%{http_code}' "http://localhost:$GW/healthz")
[ "$c" = 400 ] && ok "HTTP plano a localhost:$GW → 400 (no se sirve sin TLS)" || bad "HTTP plano a localhost:$GW → $c (esperado 400)"
curl -s -o /dev/null -m 8 "https://localhost:$GW/healthz" 2>/dev/null; e=$?
[ "$e" = 60 ] && ok "sin confiar en la CA local, el cliente no acepta el certificado del WAF (curl exit 60)" \
  || bad "sin la CA local, curl exit $e (esperado 60: certificado no confiable)"

# --- 2. WAF -> Gateway a través de lb-gateway -----------------------------------------
echo "2. WAF -> gateway (alias de lb-gateway, capa 4; el Gateway solo admite los SAN waf, platform y gateway)"
url="https://gateway:8088/healthz"
expect_ok          "waf -> gateway con certificado de cliente del WAF" waf waf "$url"
expect_reject      "waf -> gateway SIN certificado de cliente" waf - "$url"
expect_plain_reject "waf -> gateway por HTTP plano" waf waf "http://gateway:8088/healthz"
expect_untrusted   "waf -> gateway sin confiar en la CA" waf waf "$url"
expect_reject      "waf -> gateway con un certificado válido de OTRO servicio (ballot)" waf ballot "$url"
san=$(served_san waf gateway:8088 gateway waf)
if echo "$san" | grep -q 'DNS:gateway,' && ! echo "$san" | grep -q 'lb-gateway'; then
  ok "el certificado que recibe el WAF es el del Gateway ($san): lb-gateway no termina TLS, el mTLS es extremo a extremo"
else bad "certificado recibido por el WAF en gateway:8088: '${san:-sin certificado}' (esperado el del Gateway)"; fi
expect_ok "platform -> gateway con certificado de Platform" platform platform "$url"

echo "3. lb-gateway -> gateway-1..3 (red lb-gw-net; el balanceador reenvía el mTLS del cliente)"
for r in gateway-1 gateway-2 gateway-3; do
  ip=$(netip "$r" lb-gw-net); to=(--connect-to "$r:8088:$ip:8088"); rurl="https://$r:8088/healthz"
  [ -n "$ip" ] || { bad "$r sin IP en lb-gw-net"; continue; }
  expect_ok     "$r ($ip) con certificado del WAF" lb-gateway waf "$rurl" "${to[@]}"
  expect_reject "$r SIN certificado de cliente" lb-gateway - "$rurl" "${to[@]}"
  expect_reject "$r con un certificado válido de OTRO servicio (ballot)" lb-gateway ballot "$rurl" "${to[@]}"
  expect_plain_reject "$r por HTTP plano" lb-gateway waf "http://$r:8088/healthz" "${to[@]}"
done

# --- 4. WAF -> Platform -------------------------------------------------------------
echo "4. WAF -> Platform (mTLS)"
expect_ok     "waf -> platform con certificado de cliente" waf waf "https://platform:3000/"
expect_reject "waf -> platform SIN certificado de cliente" waf - "https://platform:3000/"

# --- 5. Gateway -> servicios ----------------------------------------------------------
echo "5. Gateway -> servicios internos (mTLS desde gateway-1; identity es el alias de lb-identity)"
for url in https://identity:8000/health https://ballot:8080/healthz https://tally:8092/healthz \
           https://analytics:8090/healthz https://notification:3000/healthz https://interop-adapter:8000/health; do
  expect_ok     "gateway-1 -> $url con certificado del Gateway" gateway-1 gateway "$url"
  expect_reject "gateway-1 -> $url SIN certificado de cliente" gateway-1 - "$url"
done
san=$(served_san gateway-1 identity:8000 identity gateway)
if echo "$san" | grep -q 'DNS:identity,' && ! echo "$san" | grep -q 'lb-identity'; then
  ok "el certificado que recibe gateway-1 en identity:8000 es el de Identity ($san): lb-identity no termina TLS"
else bad "certificado recibido en identity:8000: '${san:-sin certificado}' (esperado el de Identity)"; fi

echo "6. lb-identity -> identity-1..3 (red lbid-identity-net)"
for r in identity-1 identity-2 identity-3; do
  ip=$(netip "$r" lbid-identity-net); to=(--connect-to "$r:8000:$ip:8000"); rurl="https://$r:8000/health"
  [ -n "$ip" ] || { bad "$r sin IP en lbid-identity-net"; continue; }
  expect_ok     "$r ($ip) con certificado del Gateway" lb-identity gateway "$rurl" "${to[@]}"
  expect_reject "$r SIN certificado de cliente" lb-identity - "$rurl" "${to[@]}"
done

# --- 7. Canal entre réplicas del Gateway ----------------------------------------------
echo "7. Canal entre réplicas del Gateway (gw-peer-net)"
r=$(curl_from gateway-2 gateway "https://gateway:8088/healthz" --connect-to gateway:8088:gateway-3-peer:8088)
case "${r%% *}" in 200) ok "gateway-2 -> gateway-3-peer con certificado del Gateway → 200";; *) bad "gateway-2 -> gateway-3-peer → HTTP ${r%% *} (exit ${r##* })";; esac
expect_reject "gateway-2 -> gateway-3-peer SIN certificado de cliente" gateway-2 - "https://gateway:8088/healthz" --connect-to gateway:8088:gateway-3-peer:8088
HASH=$(printf '0%.0s' $(seq 1 64))
r=$(curl_from gateway-2 gateway "https://gateway:8088/internal/sessions/invalidate" --connect-to gateway:8088:gateway-3-peer:8088 \
     -X POST -H 'content-type: application/json' --data "{\"tokenHash\":\"$HASH\"}")
[ "${r%% *}" = 204 ] && ok "aviso de invalidación de otra réplica (certificado DNS:gateway) → 204" || bad "aviso de invalidación entre réplicas → HTTP ${r%% *}"
ip=$(netip gateway-1 lb-gw-net)
r=$(curl_from lb-gateway waf "https://gateway-1:8088/internal/sessions/invalidate" --connect-to "gateway-1:8088:$ip:8088" \
     -X POST -H 'content-type: application/json' --data "{\"tokenHash\":\"$HASH\"}")
[ "${r%% *}" = 404 ] && ok "el mismo aviso con el certificado del WAF → 404 (solo lo acepta otra réplica)" || bad "aviso de invalidación con el certificado del WAF → HTTP ${r%% *} (esperado 404)"

# --- 8. Interoperabilidad ----------------------------------------------------------
echo "8. interop-adapter -> soap-registry e identity (mTLS)"
expect_ok     "interop-adapter -> soap-registry (WSDL) con certificado del adaptador" interop-adapter interop-adapter "https://soap-registry:8443/soap?wsdl"
expect_reject "interop-adapter -> soap-registry SIN certificado de cliente" interop-adapter - "https://soap-registry:8443/soap?wsdl"
expect_ok     "interop-adapter -> identity con certificado del adaptador" interop-adapter interop-adapter "https://identity:8000/health"

# --- 9. Consul (C2) ---------------------------------------------------------------
echo "9. Consul: API solo por HTTPS 8501 con certificado de cliente (verify_incoming)"
curl_url="https://consul:8501/v1/status/leader"
expect_ok     "gateway-1 (registrador) -> consul:8501 con certificado del Gateway" gateway-1 gateway "$curl_url"
expect_reject "gateway-1 -> consul:8501 SIN certificado de cliente" gateway-1 - "$curl_url"
expect_untrusted "gateway-1 -> consul:8501 sin confiar en la CA" gateway-1 gateway "$curl_url"
expect_plain_reject "gateway-1 -> consul:8500 (HTTP sin TLS, deshabilitado)" gateway-1 gateway "http://consul:8500/v1/status/leader"
expect_ok     "lb-gateway (consul-template) -> consul:8501 con certificado de lb-gateway" lb-gateway lb-gateway "$curl_url"

# --- 10. Redis (D2) ----------------------------------------------------------------
echo "10. Redis: solo TLS en 6379 con certificado de cliente (tls-auth-clients yes)"
redis_tls() {  # <dir-certificado|-> -> primera respuesta de Redis a PING por TLS
  local certargs='-cert /c/tls.crt -key /c/tls.key'; [ "$1" = - ] && certargs=''
  sh_from gateway-1 "$1" "printf 'PING\r\n' | timeout 6 openssl s_client -quiet -verify_return_error -connect redis:6379 -servername redis -CAfile /ca/ca.crt $certargs 2>/dev/null | head -c 64"
}
out=$(redis_tls gateway); echo "$out" | grep -q '+PONG' && ok "gateway-1 -> redis:6379 por TLS con certificado del Gateway → +PONG" || bad "gateway-1 -> redis por TLS con certificado → '$(echo "$out" | tr -d '\r\n')'"
out=$(redis_tls -);       echo "$out" | grep -q '+PONG' && bad "gateway-1 -> redis por TLS SIN certificado respondió +PONG" || ok "gateway-1 -> redis:6379 por TLS SIN certificado de cliente → rechazado (sin respuesta)"
out=$(sh_from gateway-1 - "printf 'PING\r\n' | timeout 4 nc redis 6379 | head -c 64")
echo "$out" | grep -q '+PONG' && bad "gateway-1 -> redis:6379 en texto plano respondió +PONG" || ok "gateway-1 -> redis:6379 en texto plano → sin respuesta de Redis"

# --- 11. Certificados --------------------------------------------------------------
echo "11. Certificados de desarrollo"
for svc in gateway identity; do
  san=$(openssl x509 -in "$CERTS/$svc/tls.crt" -noout -ext subjectAltName 2>/dev/null | tail -1)
  missing=""; for n in "$svc" "$svc-1" "$svc-2" "$svc-3"; do echo "$san" | grep -q "DNS:$n\b" || missing="$missing $n"; done
  [ -z "$missing" ] && ok "SAN de $svc incluye el nombre lógico y las 3 réplicas:$(echo "$san" | sed 's/^ *//')" || bad "SAN de $svc sin:$missing"
done
for svc in consul redis lb-gateway lb-identity; do
  san=$(openssl x509 -in "$CERTS/$svc/tls.crt" -noout -ext subjectAltName 2>/dev/null | tail -1)
  echo "$san" | grep -q "DNS:$svc\b" && ok "SAN de $svc:$(echo "$san" | sed 's/^ *//')" || bad "SAN de $svc sin DNS:$svc"
done
for d in "$CERTS"/*/; do
  name=$(basename "$d"); [ -f "$d/tls.crt" ] || continue
  if openssl verify -CAfile "$CA" "$d/tls.crt" >/dev/null 2>&1 && openssl x509 -in "$d/tls.crt" -noout -checkend $((30*24*3600)) >/dev/null 2>&1; then
    ok "$name: firmado por la CA local y vigente por más de 30 días"
  else bad "$name: certificado no verificable con la CA o vence en menos de 30 días"; fi
done
mounts=$(dc config --format json 2>/dev/null | python3 -c '
import json, sys
cfg = json.load(sys.stdin)
for name, svc in cfg["services"].items():
    for v in svc.get("volumes", []):
        src = str(v.get("source", "")).replace("\\", "/")
        if "ca-private" in src or src.rstrip("/").endswith(".dev-certs"):
            print(name, src)
')
others=$(echo "$mounts" | grep -v '^dev-certificates ' | grep . || true)
[ -z "$others" ] && ok "solo dev-certificates monta la llave privada de la CA (.dev-certs completo); los servicios montan solo su carpeta" \
  || bad "servicios con acceso a la llave privada de la CA: $others"

# --- 12. Fuera del alcance de las sondas -------------------------------------------
echo "12. Canales no sondeados por este script"
skip "Identity -> Ballot (gRPC con mTLS): lo cubre el flujo E2E de voto (docs/demo/e2e_vote.py), que emite la papeleta por ese canal"
amqp=$(dc config --format json 2>/dev/null | python3 -c '
import json, sys
s = json.load(sys.stdin)["services"]
print(" ".join(sorted(n for n, v in s.items() if any(str(x).startswith("amqp://") for x in (v.get("environment") or {}).values()))))')
skip "AMQP hacia RabbitMQ sin TLS (amqp://, fuera del alcance de Secure Channel desde P3; aislado por redes mq-*-net). Clientes: ${amqp:-ninguno}"

echo
echo "Resultado: $PASS correctos, $FAIL fallidos, $SKIP no ejecutados."
[ "$FAIL" -eq 0 ]

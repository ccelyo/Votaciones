#!/usr/bin/env bash
# Escenario de seguridad 1 (Secure Channel: TLS y mTLS) sobre la topología del Prototipo 4.
#
# Repite como script las sondas que en el Prototipo 3 se hicieron a mano
# (docs/entregables/P3/evidencias/escenario1-secure-channel.txt) y las extiende a las
# réplicas gateway-1..3 / identity-1..3 y a los componentes nuevos (interop-adapter,
# soap-registry, canal entre réplicas del Gateway).
#
# SOLO LECTURA salvo un aviso de invalidación con un hash inexistente (no afecta a
# ninguna sesión). Las sondas internas corren en contenedores efímeros
# (espivota/netfw:dev) que comparten el espacio de red del origen, con el certificado
# que se indica, como en docs/p3-network-segmentation/verify-segmentation.sh.
#
# Uso (desde la raíz del repo, con el stack levantado):
#   bash docs/entregables/P4/evidencias/seguridad/verify-secure-channel.sh
# Variables: P (proyecto Compose, "votaciones"), GATEWAY_PORT (8088), WEB_PORT (3000).
# Sale con 1 si alguna comprobación falla. Lo que no se puede ejecutar se informa como
# NO EJECUTADO y no cuenta como correcto.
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
ok()  { PASS=$((PASS+1)); printf '  [OK]    %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  [FALLA] %s\n' "$1"; }
skip(){ SKIP=$((SKIP+1)); printf '  [NO EJECUTADO] %s\n' "$1"; }

[ -f "$CA" ] || { echo "No se encuentra $CA (¿se levantó el stack?)" >&2; exit 2; }
[ -n "$(cid waf)" ] || { echo "El proyecto '$P' no tiene el WAF levantado" >&2; exit 2; }
CERTS_ABS=$(cd "$CERTS" && pwd)

# curl_from <origen> <dir-certificado|-> <url> [opciones curl...] -> "<código_http> <exit_curl>"
#   dir-certificado: carpeta de .dev-certs cuyo tls.crt/tls.key se presenta como cliente;
#   "-" = sin certificado de cliente. Opción especial --no-ca: no confiar en la CA local.
curl_from() {
  local src=$1 cert=$2 url=$3; shift 3
  local mounts=(-v "$CERTS_ABS/ca-public:/ca:ro") args=() trust=(--cacert /ca/ca.crt)
  [ "$cert" != "-" ] && { mounts+=(-v "$CERTS_ABS/$cert:/c:ro"); args+=(--cert /c/tls.crt --key /c/tls.key); }
  local extra=()
  for a in "$@"; do if [ "$a" = --no-ca ]; then trust=(); else extra+=("$a"); fi; done
  docker run --rm --network "container:$(cid "$src")" "${mounts[@]}" --entrypoint sh "$IMG" -c \
    'code=$(curl -s -o /dev/null -m 8 -w "%{http_code}" "$@"); echo "$code $?"' \
    sh "${trust[@]}" "${args[@]}" "${extra[@]}" "$url" 2>/dev/null
}

# expect_ok / expect_reject <descripción> <origen> <cert> <url> [opciones]
expect_ok() {
  local desc=$1; shift; local r; r=$(curl_from "$@")
  case "${r%% *}" in 2??|3??) ok "$desc → HTTP ${r%% *}";; *) bad "$desc → esperado 2xx, obtenido HTTP ${r%% *} (curl exit ${r##* })";; esac
}
expect_reject() {
  local desc=$1; shift; local r; r=$(curl_from "$@")
  if [ "${r%% *}" = 000 ] && [ "${r##* }" != 0 ]; then ok "$desc → rechazado (sin respuesta HTTP, curl exit ${r##* })"
  else bad "$desc → debía rechazarse y respondió HTTP ${r%% *} (curl exit ${r##* })"; fi
}

echo "Secure Channel · $(date -u +%FT%TZ) · commit $(git rev-parse --short HEAD 2>/dev/null)"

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

# --- 2. WAF -> Gateway (cada réplica y el alias) ------------------------------------
echo "2. WAF -> Gateway (mTLS; el Gateway solo admite los SAN waf, platform y gateway)"
for host in gateway gateway-1 gateway-2 gateway-3; do
  url="https://$host:8088/healthz"
  expect_ok     "waf -> $host con certificado de cliente del WAF" waf waf "$url"
  expect_reject "waf -> $host SIN certificado de cliente" waf - "$url"
  r=$(curl_from waf waf "http://$host:8088/healthz")
  [ "${r%% *}" = 000 ] && ok "waf -> $host por HTTP plano → rechazado (curl exit ${r##* })" || bad "waf -> $host por HTTP plano → HTTP ${r%% *}"
  r=$(curl_from waf waf "$url" --no-ca)
  [ "${r##* }" = 60 ] && ok "waf -> $host sin confiar en la CA → certificado no verificado (curl exit 60)" || bad "waf -> $host sin la CA → curl exit ${r##* } (esperado 60)"
  expect_reject "waf -> $host con un certificado válido de OTRO servicio (ballot, firmado por la CA)" waf ballot "$url"
done
expect_ok "platform -> gateway con certificado de Platform" platform platform "https://gateway:8088/healthz"

# --- 3. WAF -> Platform -------------------------------------------------------------
echo "3. WAF -> Platform (mTLS)"
expect_ok     "waf -> platform con certificado de cliente" waf waf "https://platform:3000/"
expect_reject "waf -> platform SIN certificado de cliente" waf - "https://platform:3000/"

# --- 4. Gateway -> servicios ----------------------------------------------------------
echo "4. Gateway -> servicios internos (mTLS desde gateway-1)"
for url in https://identity:8000/health https://identity-1:8000/health https://identity-2:8000/health \
           https://identity-3:8000/health https://ballot:8080/healthz https://tally:8092/healthz \
           https://analytics:8090/healthz https://notification:3000/healthz https://interop-adapter:8000/health; do
  expect_ok     "gateway-1 -> $url con certificado del Gateway" gateway-1 gateway "$url"
  expect_reject "gateway-1 -> $url SIN certificado de cliente" gateway-1 - "$url"
done

# --- 5. Canal entre réplicas del Gateway (Prototipo 4) ---------------------------------
echo "5. Canal entre réplicas del Gateway (gw-peer-net)"
r=$(curl_from gateway-2 gateway "https://gateway:8088/healthz" --connect-to gateway:8088:gateway-3-peer:8088)
case "${r%% *}" in 200) ok "gateway-2 -> gateway-3-peer con certificado del Gateway (identidad verificada como 'gateway') → 200";; *) bad "gateway-2 -> gateway-3-peer → HTTP ${r%% *} (exit ${r##* })";; esac
expect_reject "gateway-2 -> gateway-3-peer SIN certificado de cliente" gateway-2 - "https://gateway:8088/healthz" --connect-to gateway:8088:gateway-3-peer:8088
HASH=$(printf '0%.0s' $(seq 1 64))
r=$(curl_from gateway-2 gateway "https://gateway:8088/internal/sessions/invalidate" --connect-to gateway:8088:gateway-3-peer:8088 \
     -X POST -H 'content-type: application/json' --data "{\"tokenHash\":\"$HASH\"}")
[ "${r%% *}" = 204 ] && ok "aviso de invalidación de otra réplica (certificado DNS:gateway) → 204" || bad "aviso de invalidación entre réplicas → HTTP ${r%% *}"
r=$(curl_from waf waf "https://gateway-1:8088/internal/sessions/invalidate" -X POST -H 'content-type: application/json' --data "{\"tokenHash\":\"$HASH\"}")
[ "${r%% *}" = 404 ] && ok "el mismo aviso con el certificado del WAF → 404 (solo lo acepta otra réplica)" || bad "aviso de invalidación con el certificado del WAF → HTTP ${r%% *} (esperado 404)"

# --- 6. Interoperabilidad (Prototipo 4) ---------------------------------------------
echo "6. interop-adapter -> soap-registry e identity (mTLS)"
expect_ok     "interop-adapter -> soap-registry (WSDL) con certificado del adaptador" interop-adapter interop-adapter "https://soap-registry:8443/soap?wsdl"
expect_reject "interop-adapter -> soap-registry SIN certificado de cliente" interop-adapter - "https://soap-registry:8443/soap?wsdl"
expect_ok     "interop-adapter -> identity con certificado del adaptador" interop-adapter interop-adapter "https://identity:8000/health"

# --- 7. Certificados --------------------------------------------------------------
echo "7. Certificados de desarrollo"
for svc in gateway identity; do
  san=$(openssl x509 -in "$CERTS/$svc/tls.crt" -noout -ext subjectAltName 2>/dev/null | tail -1)
  missing=""; for n in "$svc" "$svc-1" "$svc-2" "$svc-3"; do echo "$san" | grep -q "DNS:$n\b" || missing="$missing $n"; done
  [ -z "$missing" ] && ok "SAN de $svc incluye el nombre lógico y las 3 réplicas:$(echo "$san" | sed 's/^ *//')" || bad "SAN de $svc sin:$missing"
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

echo "8. Identity -> Ballot (gRPC con mTLS)"
skip "no se sondea con curl (gRPC); lo cubre el flujo E2E de voto (docs/demo/e2e_vote.py), que emite la papeleta por ese canal"

echo
echo "Resultado: $PASS correctos, $FAIL fallidos, $SKIP no ejecutados."
[ "$FAIL" -eq 0 ]

#!/usr/bin/env bash
# Regresión de los 5 escenarios de seguridad del Prototipo 3 sobre la arquitectura del
# Prototipo 4. Ejecuta cada verificación, guarda su salida y su código de salida y registra
# las condiciones (fecha, commit, configuración del Circuit Breaker, contenedores).
#
# Uso (desde la raíz del repo, con el stack levantado con la configuración por defecto):
#   bash docs/entregables/P4/evidencias/seguridad/run-all.sh [nombre-de-la-corrida]
#   ONLY=<regex> limita los pasos a los que coinciden (p. ej. ONLY='reverse-proxy|e2e').
#
# Adaptaciones de entorno para Git Bash en Windows (no cambian lo que se comprueba):
#   - python3: en Windows es el alias de Microsoft Store; si no funciona, se usa un shim
#     temporal que llama a "python".
#   - MSYS_NO_PATHCONV=1 solo para los scripts que pasan rutas de contenedor a docker run
#     (segmentación y Secure Channel); los demás pasan rutas absolutas del host a curl.
# Varias verificaciones crean o desactivan usuarios de prueba: el flujo E2E se ejecuta al final.
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../../../../.." && pwd); cd "$ROOT"
HERE=docs/entregables/P4/evidencias/seguridad
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
OUT="$HERE/results/$RUN"; mkdir -p "$OUT"
CA=.dev-certs/ca-public/ca.crt
PY=python; VENV_PY=identity/.venv/Scripts/python.exe; [ -x "$VENV_PY" ] || VENV_PY=identity/.venv/bin/python

case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*)
    # 1) python3 es el alias de Microsoft Store y Python escribe "\r\n": los scripts de P3
    #    leen su salida con `read` y comparan "identity\r" con "identity". El shim llama a
    #    python, quita los \r y conserva el código de salida.
    SHIM=$(mktemp -d)
    printf '#!/bin/bash\nset -o pipefail\npython "$@" | tr -d "\\r"\n' > "$SHIM/python3"; chmod +x "$SHIM/python3"
    export PATH="$SHIM:$PATH"
    # 2) El curl de Git for Windows solo trae Schannel, que además de validar la cadena con
    #    --cacert consulta la revocación; la CA local no publica CRL y toda petición termina
    #    en "revocation status is unknown" (exit 60). ssl-no-revoke desactiva solo esa
    #    consulta, como curl con OpenSSL en Linux/macOS (que no consulta revocación por
    #    defecto). La cadena se sigue validando: sin --cacert la conexión falla igual.
    printf 'ssl-no-revoke\n' > "$SHIM/.curlrc"
    # Ruta Windows: con MSYS_NO_PATHCONV=1 (segmentación) Git Bash ya no traduce /tmp/... para curl.exe.
    export CURL_HOME=$(cygpath -m "$SHIM")
    # 3) Consola cp1252: los scripts de Python imprimen ✔/✘.
    export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
    echo "Adaptaciones de entorno Windows activas: shim python3 (sin \\r), curl ssl-no-revoke, Python UTF-8 ($SHIM)"
    ;;
esac

{
  echo "Fecha (UTC):    $(date -u +%FT%TZ)"
  echo "Commit:         $(git rev-parse HEAD) ($(git rev-parse --abbrev-ref HEAD))"
  echo "Árbol de trabajo:"; git status --short | sed 's/^/  /'
  echo "origin/main:    $(git rev-parse origin/main 2>/dev/null)"
  echo "Docker:         $(docker version --format '{{.Server.Version}}' 2>/dev/null) · $(docker compose version --short 2>/dev/null)"
  echo "Node:           $(node --version 2>/dev/null) · Python: $($PY --version 2>&1) · $(curl -V | head -1)"
  echo "Adaptaciones:   CURL_HOME=${CURL_HOME:-ninguna} PYTHONUTF8=${PYTHONUTF8:-0} python3=$(command -v python3)"
  echo "Circuit Breaker por réplica:"
  for r in gateway-1 gateway-2 gateway-3; do
    printf '  %s: ' "$r"
    docker exec "$(docker compose -p votaciones ps -q "$r")" sh -c 'echo "CB=$GATEWAY_CIRCUIT_BREAKER umbral=$GATEWAY_CB_FAILURE_THRESHOLD abierto=${GATEWAY_CB_OPEN_MS}ms lectura=${GATEWAY_CB_READ_TIMEOUT_MS}ms reintentos=$GATEWAY_CB_READ_RETRIES sesión=$GATEWAY_SESSION_CHECK ttl=${GATEWAY_SESSION_CACHE_TTL_MS}ms"' 2>&1
  done
  echo "Componentes integrados (D1, D2, C2):"
  for lb in lb-gateway lb-identity; do
    printf '  %s -> ' "$lb"
    docker exec "$(docker compose -p votaciones ps -q "$lb")" sh -c 'grep -hoE "server [0-9.]+:[0-9]+" /etc/nginx/stream.d/*.conf 2>/dev/null | tr "\n" " "' 2>&1; echo
  done
  printf '  consul: '; docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$(docker compose -p votaciones ps -q consul)" 2>&1
  printf '  redis:  '; docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$(docker compose -p votaciones ps -q redis)" 2>&1
  printf '  rabbitmq (nodos): '; docker compose -p votaciones ps --format '{{.Service}}' | grep -c '^rabbitmq[0-9-]*$'
  echo "  No integrados en esta corrida: C1 (PostgreSQL en espera) y C3 (clúster de RabbitMQ)."
  echo "Contenedores del proyecto:"
  docker compose -p votaciones ps --format '  {{.Name}}\t{{.Status}}'
} > "$OUT/00-condiciones.txt" 2>&1
cat "$OUT/00-condiciones.txt"

printf 'paso\tescenario\tcódigo_salida\tduración_s\n' > "$OUT/codigos.tsv"
# step <archivo> <escenario> <comando...>
step() {
  local file=$1 scen=$2; shift 2
  if [ -n "${ONLY:-}" ] && ! [[ $file =~ $ONLY ]]; then return 0; fi
  local t0=$SECONDS
  echo; echo "=== $file ($scen) ==="
  "$@" > "$OUT/$file.txt" 2>&1; local code=$?
  tail -n 3 "$OUT/$file.txt"
  printf '%s\t%s\t%s\t%s\n' "$file" "$scen" "$code" "$((SECONDS - t0))" >> "$OUT/codigos.tsv"
}
rbac_live() {  # rbac_live.py siempre sale con 0: el código se deriva de su resumen.
  CA="$CA" $PY docs/entregables/P3/evidencias/rbac_live.py | tee /dev/stderr | grep -q ' 0 fallidos'
}

step 01-secure-channel     "1 Secure Channel"       bash "$HERE/verify-secure-channel.sh"
step 02-reverse-proxy-static "2 Reverse Proxy"      bash docs/p3-reverse-proxy/verify-reverse-proxy.sh --static
step 03-reverse-proxy-live "2 Reverse Proxy"        bash docs/p3-reverse-proxy/verify-reverse-proxy.sh
step 04-segmentation       "3 Network Segmentation" env MSYS_NO_PATHCONV=1 bash docs/p3-network-segmentation/verify-segmentation.sh
step 04b-redis-segmentation "3 Network Segmentation" bash "$HERE/verify-p4-redis-segmentation.sh"
step 05-waf                "4 WAF"                  bash docs/p3-waf/verify-waf.sh
step 06-rbac-live          "5 RBAC"                 rbac_live
step 07-rbac-unit-identity "5 RBAC"                 "$VENV_PY" -m pytest -q identity/tests/test_rbac.py
step 08-gateway-unit       "2/5 Gateway"            bash -c 'cd gateway && node --test test/*.test.ts'
step 09-p4-sessions-cb     "2/5 + C4"               $PY "$HERE/verify-p4-sessions-cb.py" "$OUT"
step 10-e2e                "flujo de voto (gRPC mTLS identity->ballot)" env VOTACIONES_TLS_CA_FILE="$CA" "$VENV_PY" docs/demo/e2e_vote.py

echo; echo "Códigos de salida:"; column -t -s $'\t' "$OUT/codigos.tsv" 2>/dev/null || cat "$OUT/codigos.tsv"

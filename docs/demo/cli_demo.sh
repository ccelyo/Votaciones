#!/usr/bin/env bash
# Demostración de la CLI de administración (Java, admin-cli/).
#
# Recorre el ciclo completo de una urna desde la consola: sesión con MFA,
# usuarios, creación en borrador, apertura, padrón, estado, escrutinio y
# los errores esperados (urna cerrada, votante sin permisos, sin sesión).
#
# Uso (desde la raíz del repo, con el stack levantado):
#   bash docs/demo/cli_demo.sh            # corre todo seguido
#   bash docs/demo/cli_demo.sh --pausa    # espera Enter entre pasos (para grabar)
#
# La CLI habla con Identity directamente (:8000): hoy sus rutas no coinciden
# con las del Gateway (/api/...).

set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JAR="$ROOT/admin-cli/target/votaciones-admin.jar"
export VOTACIONES_API_URL="${VOTACIONES_API_URL:-http://localhost:8000}"
export VOTACIONES_BALLOT_URL="${VOTACIONES_BALLOT_URL:-http://localhost:8080}"
PAUSA=false
[[ "${1:-}" == "--pausa" ]] && PAUSA=true

BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[32m'; RED=$'\033[31m'; CYAN=$'\033[36m'; RESET=$'\033[0m'
PASO=0; FALLOS=0

# Ejecuta la CLI sin los avisos de la JVM.
va() { java -jar "$JAR" "$@" 2> >(grep -v '^WARNING' >&2); }

paso() {
  PASO=$((PASO + 1))
  echo
  echo "${BOLD}${CYAN}[$PASO] $1${RESET}"
  if $PAUSA; then read -r -p "${DIM}(Enter para continuar)${RESET}" _; fi
}

# Muestra el comando, lo ejecuta y comprueba el código de salida esperado.
corre() {
  local esperado="$1"; shift
  echo "${DIM}\$ votaciones-admin $*${RESET}"
  va "$@"
  local codigo=$?
  if [[ "$esperado" == "ok" && $codigo -eq 0 ]] || [[ "$esperado" != "ok" && $codigo -ne 0 ]]; then
    [[ "$esperado" == "ok" ]] && echo "${GREEN}✔ correcto${RESET}" || echo "${GREEN}✔ error esperado (código $codigo)${RESET}"
  else
    echo "${RED}✘ se esperaba ${esperado}, salió código $codigo${RESET}"; FALLOS=$((FALLOS + 1))
  fi
}

# --- Preparación ---------------------------------------------------------------

if [[ ! -f "$JAR" ]]; then
  echo "Compilando la CLI (solo la primera vez)..."
  (cd "$ROOT/admin-cli" && sh ./mvnw -q package -DskipTests) || { echo "No se pudo compilar admin-cli"; exit 1; }
fi
if ! curl -sf "$VOTACIONES_API_URL/health" >/dev/null && ! curl -sf "$VOTACIONES_API_URL/.well-known/jwks.json" >/dev/null; then
  echo "Identity no responde en $VOTACIONES_API_URL. Levanta el stack: docker compose up -d"; exit 1
fi

# Llave pública real de la urna (RSA-2048, SPKI DER en base64url), como haría un admin.
LLAVE="$(openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 2>/dev/null \
  | openssl pkey -pubout -outform DER 2>/dev/null | base64 | tr '+/' '-_' | tr -d '=\n')"
SUFIJO="$(date +%H%M%S)"
NOMBRE="Demo CLI $SUFIJO"
NUEVO_USUARIO="demo-cli-$SUFIJO"

echo "${BOLD}Demostración de la CLI de administración${RESET}  (API: $VOTACIONES_API_URL)"
va logout >/dev/null 2>&1

# --- Sesión --------------------------------------------------------------------

paso "Sin sesión, la CLI no deja operar"
corre error whoami

paso "Inicio de sesión con contraseña y código MFA"
echo "${DIM}\$ echo prueba123 | votaciones-admin login -u admin1 --password-stdin --mfa-code 123456${RESET}"
echo prueba123 | va login -u admin1 --password-stdin --mfa-code 123456 && echo "${GREEN}✔ correcto${RESET}" || { echo "${RED}✘ login falló${RESET}"; exit 1; }

paso "La sesión se valida contra el servidor"
corre ok whoami

# --- Usuarios ------------------------------------------------------------------

paso "Usuarios del sistema"
corre ok users list

paso "Crear un votante nuevo: $NUEVO_USUARIO"
echo "${DIM}\$ echo prueba123 | votaciones-admin users create $NUEVO_USUARIO --role voter --password-stdin${RESET}"
echo prueba123 | va users create "$NUEVO_USUARIO" --role voter --password-stdin && echo "${GREEN}✔ correcto${RESET}" || FALLOS=$((FALLOS + 1))

# IDs de votantes por nombre de usuario (los asigna la base de datos).
IDS_JSON="$(va --json users list)"
id_de() { python3 -c 'import json,sys; print(next(u["id"] for u in json.load(sys.stdin) if u["username"]==sys.argv[1]))' "$1" <<<"$IDS_JSON"; }
V1="$(id_de votante1)"; V2="$(id_de votante2)"; V3="$(id_de votante3)"; VN="$(id_de "$NUEVO_USUARIO")"

paso "Desactivar y reactivar al usuario $NUEVO_USUARIO (id $VN)"
corre ok users disable "$VN"
corre ok users enable "$VN"

# --- Urna ----------------------------------------------------------------------

paso "Crear la urna \"$NOMBRE\" en borrador, con su llave pública de cifrado"
echo "${DIM}\$ votaciones-admin elections create --name \"$NOMBRE\" --option Alpha --option Beta --option \"Voto en blanco\" --duration 8h --encryption-key <llave RSA> --draft${RESET}"
CREADA="$(va --json elections create --name "$NOMBRE" --option Alpha --option Beta --option "Voto en blanco" \
  --duration 8h --encryption-key "$LLAVE" --draft)"
echo "$CREADA"
URNA="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["election_id"])' <<<"$CREADA" 2>/dev/null)"
[[ -n "$URNA" ]] && echo "${GREEN}✔ urna $URNA creada${RESET}" || { echo "${RED}✘ no se creó la urna${RESET}"; exit 1; }

paso "La urna aparece en el listado"
echo "${DIM}\$ votaciones-admin elections list | head -4${RESET}"
va elections list | head -4

paso "En borrador, Ballot todavía no conoce la urna"
corre error elections status "$URNA"

paso "Abrir la urna: se publica en Ballot por gRPC"
corre ok elections open "$URNA"

# --- Padrón --------------------------------------------------------------------

paso "Inscribir votantes en el padrón (votante1, votante2, votante3, $NUEVO_USUARIO)"
corre ok voters add "$URNA" "$V1" "$V2" "$V3" "$VN"

paso "Marcar a votante3 como no elegible"
corre ok voters set "$URNA" "$V3" --ineligible

paso "Padrón de la urna"
corre ok voters list "$URNA"

paso "Estado con la urna abierta"
corre ok elections status "$URNA"

paso "Los resultados no se publican mientras la urna está abierta"
corre error elections results "$URNA"

# --- Escrutinio ----------------------------------------------------------------

paso "Escrutinio: cierra la urna y muestra el conteo"
corre ok elections tally "$URNA" --yes

paso "Resultados de la urna cerrada"
corre ok elections results "$URNA"

paso "Una urna cerrada no se puede reabrir"
corre error elections open "$URNA"

# --- Permisos ------------------------------------------------------------------

paso "Un votante puede iniciar sesión, pero no administrar"
va logout >/dev/null 2>&1
echo prueba123 | va login -u votante1 --password-stdin --mfa-code 123456
corre error users list

paso "Cerrar sesión revoca el token en Identity"
corre ok logout
corre error whoami

echo
if [[ $FALLOS -eq 0 ]]; then
  echo "${BOLD}${GREEN}Demostración completa: $PASO pasos, todo funcionó como se esperaba.${RESET}"
else
  echo "${BOLD}${RED}Demostración con $FALLOS fallo(s) en $PASO pasos.${RESET}"; exit 1
fi

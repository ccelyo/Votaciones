#!/usr/bin/env bash
# Laboratorio 7 – §9.4 (opcional): Apache Bench con 3 réplicas (A) y con 2 (B).
# Requisitos: bash, docker compose y el stack del laboratorio levantado.
# Uso (desde la raíz del repositorio):  bash docs/lab7-scalability/run-ab-comparison.sh
#
# - ab se ejecuta en un contenedor temporal (--rm) de la imagen oficial
#   httpd:2.4-alpine. No se instala nada en el host.
# - Destino: http://load-balancer/api/hello. El contenedor de ab se une a la red
#   lab7-scalability_backend-net solo mientras dura cada corrida (--rm) y siempre
#   pasa por Nginx; nunca va directo a los backends.
# - Generador: UN contenedor (lab7-ab-generator) creado al inicio, con las 3
#   réplicas activas, al que se le pasan las corridas con docker exec y que se
#   elimina al final. No se lanza un contenedor por corrida porque, con
#   backend_3 detenido, el nuevo contenedor recibiría la IP liberada (Nginx
#   resolvió backend_3 al arrancar) y falsearía el escenario B
#   (evidencias/ab/intento-2-ip-reutilizada).
#   La alternativa equivalente a http://localhost del host,
#   AB_NET=bridge AB_TARGET=http://host.docker.internal/api/hello, cruza el
#   reenvío de puertos de Docker Desktop. En este equipo dejó corridas colgadas
#   (evidencias/ab/intento-1-host-docker-internal).
# - ab -l: el JSON mide 87 u 88 bytes según processing_ms. Sin -l, ab cuenta como
#   "Failed (Length)" toda respuesta cuya longitud difiera de la primera.
# - Algoritmo: Round Robin. Al terminar se restaura backend_3 y Round Robin.
set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SP="$ROOT/scaling-patterns"
OUT="$ROOT/docs/lab7-scalability/evidencias/ab"
IMG="httpd:2.4-alpine"
NET="${AB_NET:-lab7-scalability_backend-net}"
TARGET="${AB_TARGET:-http://load-balancer/api/hello}"
N=300; C=10; WARM_N=50; REPS=3; PAUSE=5
mkdir -p "$OUT"
cd "$SP"
unset NGINX_CONF

GEN=lab7-ab-generator
ab_run() { docker exec "$GEN" ab ${AB_EXTRA:-} -l -n "$1" -c "$C" "$TARGET" 2>&1; }
cleanup() { docker rm -f "$GEN" >/dev/null 2>&1; }
trap cleanup EXIT

# Ejecuta una corrida y guarda la salida original de ab en <nombre>.txt y los
# datos complementarios de los logs en <nombre>.meta.
measured_run() { # $1 = nombre de la corrida, $2 = número de peticiones
  local since; since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  echo "  $1"
  ab_run "$2" > "$OUT/$1.txt"
  sleep 1
  {
    echo "inicio_utc=$since"
    echo "nginx_errores=$(docker logs --since "$since" load-balancer 2>&1 | grep -c '\[error\]')"
    for b in backend_1 backend_2 backend_3; do
      echo "$b=$(docker logs --since "$since" $b 2>&1 | grep -c 'GET /api/hello')"
    done
    docker logs --since "$since" load-balancer 2>&1 | grep '\[error\]' | sed 's/, client.*//; s/^/nginx: /'
  } > "$OUT/$1.meta"
}

resources() { # $1 = escenario. Corrida extra, no contabilizada: docker stats durante la carga
  echo "  $1-recursos (no contabilizada)"
  ab_run "$N" > /dev/null & local pid=$!
  sleep 3
  docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}' \
    backend_1 backend_2 backend_3 load-balancer > "$OUT/$1-recursos.txt" 2>&1
  wait $pid
}

assert_rr() {
  if docker exec load-balancer nginx -T 2>/dev/null | grep -qE 'least_conn|ip_hash'; then
    echo "ERROR: el balanceador no está en Round Robin"; exit 1
  fi
}

echo "== entorno"
{
  echo "# Entorno de ejecución – $(date -Iseconds)"
  echo; echo "## Host"
  if command -v powershell.exe >/dev/null; then
    powershell.exe -NoProfile -Command '[Console]::OutputEncoding=[Text.Encoding]::UTF8;
      $c=Get-CimInstance Win32_Processor; $s=Get-CimInstance Win32_ComputerSystem; $o=Get-CimInstance Win32_OperatingSystem; $b=Get-CimInstance Win32_Battery -EA SilentlyContinue
      "CPU: $($c.Name.Trim()) ($($c.NumberOfCores) núcleos / $($c.NumberOfLogicalProcessors) hilos)"
      "Equipo: $($s.Manufacturer) $($s.Model), RAM $([math]::Round($s.TotalPhysicalMemory/1GB,1)) GB (libre $([math]::Round($o.FreePhysicalMemory/1MB,1)) GB)"
      "SO: $($o.Caption) $($o.Version)"
      if ($b) { "Batería: $($b.EstimatedChargeRemaining)%, BatteryStatus=$($b.BatteryStatus) (2 = conectado a corriente)" }
      "Plan de energía: $((powercfg /getactivescheme) -replace ".*\((.*)\).*","`$1")"
      "Carga CPU media del host al iniciar: $((Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average)%"' 2>&1 | tr -d '\r'
  else
    uname -a; nproc; free -h 2>/dev/null | head -2
  fi
  echo; echo "## Docker"
  docker version --format 'Docker Engine {{.Server.Version}} ({{.Server.Os}}/{{.Server.Arch}}), cliente {{.Client.Version}}'
  docker compose version
  docker info --format 'VM: {{.OperatingSystem}}, kernel {{.KernelVersion}}, {{.NCPU}} CPUs, {{.MemTotal}} bytes de memoria'
  echo; echo "## Imágenes y versiones"
  docker image inspect "$IMG" -f "$IMG {{index .RepoDigests 0}}"
  docker run --rm "$IMG" ab -V 2>&1 | head -1
  docker exec load-balancer nginx -v 2>&1
  docker exec backend_1 python -c "import sys, importlib.metadata as m; print('Python', sys.version.split()[0], '/ Flask', m.version('flask'))"
  echo; echo "## Contenedores en ejecución (todo el host Docker)"
  docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}'
  echo; echo "## Condiciones"
  echo "Generador (ab en contenedor temporal en la red $NET) y los 4 contenedores del laboratorio comparten el mismo equipo físico y la misma VM de Docker Desktop (WSL 2)."
  echo "Comando: ab -l -n $N -c $C $TARGET | calentamiento: ab -l -n $WARM_N -c $C | $REPS repeticiones por escenario | pausa ${PAUSE}s entre corridas"
} > "$OUT/01-entorno.txt" 2>&1

echo "== Escenario A: 3 réplicas, Round Robin"
docker compose start backend_1 backend_2 backend_3 >/dev/null 2>&1
docker compose up -d --no-deps --force-recreate load-balancer >/dev/null 2>&1   # RR, sin estado de fallos previo
sleep 3; assert_rr
docker rm -f "$GEN" >/dev/null 2>&1
docker run -d --rm --name "$GEN" --network "$NET" "$IMG" sleep 3600 >/dev/null
ips() { for c in backend_1 backend_2 backend_3 load-balancer "$GEN"; do
  echo "$c $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $c)"; done; }
{ docker compose ps --format '{{.Name}} {{.Status}}'; echo; echo "IPs:"; ips; } > "$OUT/A-estado.txt"
measured_run A-calentamiento "$WARM_N"; sleep "$PAUSE"
for r in $(seq 1 "$REPS"); do measured_run "A-run$r" "$N"; sleep "$PAUSE"; done
resources A; sleep "$PAUSE"

echo "== Escenario B: 2 réplicas (backend_3 detenido), Round Robin"
docker compose stop backend_3 >/dev/null 2>&1
{ docker compose ps --format '{{.Name}} {{.Status}}'; echo; echo "IPs (backend_3 detenido: sin IP; nadie ocupa la suya):"; ips; } > "$OUT/B-estado.txt"
# Fase de detección (no contabilizada). Hasta que Nginx registra el primer
# connect() fallido, Round Robin sigue enviando 1 de cada 3 peticiones a
# backend_3, y cada una queda colgada hasta que el kernel devuelve "Host is
# unreachable" (3–22 s observados) o vence proxy_connect_timeout (60 s por
# defecto). AB_EXTRA="-s 120" amplía el timeout de ab (30 s por defecto) para
# que la fase termine; las corridas medidas usan el comando de la guía sin -s.
AB_EXTRA="-s 120" measured_run B-deteccion "$WARM_N"
if grep -q 'nginx_errores=[1-9]' "$OUT/B-deteccion.meta"; then
  echo "  Nginx registró la caída de backend_3 ($(grep -c '^nginx:' "$OUT/B-deteccion.meta") errores)"
else
  echo "  ERROR: Nginx no registró la caída; no se mide el escenario B"; exit 1
fi
sleep "$PAUSE"
measured_run B-calentamiento "$WARM_N"; sleep "$PAUSE"
for r in $(seq 1 "$REPS"); do measured_run "B-run$r" "$N"; sleep "$PAUSE"; done
resources B

echo "== Restauración: 3 réplicas y Round Robin"
docker compose start backend_3 >/dev/null 2>&1
docker compose up -d --no-deps --force-recreate load-balancer >/dev/null 2>&1   # RR, sin estado de fallos previo
sleep 3; assert_rr
{ echo "# Estado tras restaurar – $(date -Iseconds)"; docker compose ps --format '{{.Name}} {{.Status}}'
  echo; echo "9 peticiones secuenciales:"
  for i in $(seq 1 9); do curl -s http://localhost/api/hello | sed -n 's/.*"instance":"\([^"]*\)".*/\1/p'; done
} > "$OUT/99-restauracion.txt"
cat "$OUT/99-restauracion.txt"

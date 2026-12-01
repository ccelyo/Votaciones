#!/usr/bin/env bash
# Laboratorio 7 – Scalability: pruebas funcionales (guía §8 y §9).
# Requisitos: bash (Linux, WSL o Git Bash), curl, docker compose.
# Uso, desde la raíz del repositorio y con el stack levantado:
#   bash docs/lab7-scalability/run-functional-tests.sh
# Cada prueba escribe su salida en docs/lab7-scalability/evidencias/.
# Al terminar deja el balanceador en Round Robin y los tres backends arriba.
set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SP="$ROOT/scaling-patterns"
EV="$ROOT/docs/lab7-scalability/evidencias"
URL="http://localhost"
mkdir -p "$EV"
cd "$SP"

# Igual que el one-liner de la guía con python3, pero sin depender de Python
# (en Windows `python3` suele ser el alias vacío de Microsoft Store).
instance() { sed -n 's/.*"instance":"\([^"]*\)".*/\1/p'; }
ms()       { sed -n 's/.*"processing_ms":\([0-9.]*\).*/\1/p'; }
hdr()      { echo "# $1"; echo "# $(date -Iseconds)"; echo; }

switch_algo() { # guía §8.3: recrear solo el balanceador
  NGINX_CONF="nginx.$1.conf" docker compose up -d --no-deps load-balancer 2>&1
  sleep 2
  echo "--- docker logs load-balancer (tail)"; docker logs load-balancer 2>&1 | tail -4
  echo "--- configuración activa:"
  docker exec load-balancer nginx -T 2>/dev/null | grep -E '^\s*(least_conn|ip_hash|server backend|# Round Robin)'
}

seq_requests() { # $1 = número de peticiones secuenciales
  for i in $(seq 1 "$1"); do curl -s "$URL/api/hello" | instance; done
}

concurrent() { # $1 = total, $2 = concurrencia → líneas "instancia processing_ms"
  seq 1 "$1" | xargs -P "$2" -I{} sh -c "curl -s $URL/api/hello; echo" \
    | sed -n 's/.*"instance":"\([^"]*\)".*"processing_ms":\([0-9.]*\).*/\1 \2/p'
}

summary() { # agrega "instancia ms" → peticiones y ms medio por instancia
  awk '{n[$1]++; s[$1]+=$2; t++} END {for (k in n) printf "%-10s %4d peticiones (%5.1f %%)  ms medio %6.1f\n", k, n[k], 100*n[k]/t, s[k]/n[k]; printf "total      %4d\n", t}' | sort
}

echo "== 10 estado del despliegue"
{ hdr "docker compose ps + puertos + redes"
  docker compose ps
  echo; echo "--- puertos publicados por contenedor"
  for c in backend_1 backend_2 backend_3 load-balancer; do printf "%-14s %s\n" "$c" "$(docker port $c | tr '\n' ' ')"; done
  echo; echo "--- redes e IP por contenedor"
  for c in backend_1 backend_2 backend_3 load-balancer; do
    docker inspect -f '{{.Name}} hostname={{.Config.Hostname}} {{range $k,$v := .NetworkSettings.Networks}}red={{$k}} ip={{$v.IPAddress}}{{end}}' $c
  done
  echo; echo "--- red del laboratorio"
  docker network inspect lab7-scalability_backend-net -f 'nombre={{.Name}} driver={{.Driver}} subred={{range .IPAM.Config}}{{.Subnet}} gw={{.Gateway}}{{end}}'
} > "$EV/10-estado-despliegue.txt" 2>&1

echo "== 11 Nginx -> backends y endpoints"
{ hdr "Comunicación Nginx -> backends (desde dentro de load-balancer) y endpoints vía balanceador"
  for b in backend_1 backend_2 backend_3; do
    printf "%s: " $b; docker exec load-balancer wget -qO- "http://$b:5000/api/status"; echo
  done
  echo; echo "--- §9.1 GET /api/hello (vía :80)"; curl -s -i "$URL/api/hello"; echo
  echo; echo "--- GET /api/status (vía :80)"; curl -s -i "$URL/api/status"; echo
  echo; echo "--- §9.6 upstreams en la configuración activa"
  docker exec load-balancer nginx -T 2>/dev/null | grep server
} > "$EV/11-nginx-backends-endpoints.txt" 2>&1

echo "== 12 Round Robin"
{ hdr "Round Robin (§9.2): 9 peticiones secuenciales"
  switch_algo round-robin; echo
  seq_requests 9
  echo; echo "--- 300 peticiones, concurrencia 10 (referencia para comparar con least_conn)"
  concurrent 300 10 | summary
} > "$EV/12-round-robin.txt" 2>&1

echo "== 13 Least Connections"
{ hdr "Least Connections (§6.2/§8.3)"
  switch_algo least-conn; echo
  echo "--- 9 peticiones secuenciales (sin concurrencia todas tienen 0 conexiones activas)"
  seq_requests 9
  echo; echo "--- 300 peticiones, concurrencia 10"
  concurrent 300 10 | summary
} > "$EV/13-least-conn.txt" 2>&1

echo "== 14 IP Hash"
{ hdr "IP Hash (§9.3): mismo cliente"
  switch_algo ip-hash; echo
  echo "--- 6 peticiones secuenciales desde el host"
  seq_requests 6
  echo; echo "--- 60 peticiones, concurrencia 10, mismo cliente"
  concurrent 60 10 | summary
  echo; echo "--- IP de cliente vista por Nginx (últimas líneas del access log)"
  docker logs load-balancer 2>/dev/null | tail -3
} > "$EV/14-ip-hash.txt" 2>&1

echo "== 15 Aislamiento"
{ hdr "Aislamiento de backends (§9.5)"
  echo "--- curl http://localhost:5000/api/status"
  curl -sS -m 5 http://localhost:5000/api/status; echo "exit=$?"
  echo; echo "--- puertos publicados por backend (vacío = ninguno)"
  for b in backend_1 backend_2 backend_3; do printf "%s: [%s]\n" $b "$(docker port $b)"; done
  echo; echo "--- red del backend_1 (solo backend-net)"
  docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}' backend_1
  echo; echo "--- contenedores conectados a lab7-scalability_backend-net"
  docker network inspect lab7-scalability_backend-net -f '{{range .Containers}}{{.Name}} {{.IPv4Address}}{{println}}{{end}}'
} > "$EV/15-aislamiento.txt" 2>&1

echo "== 16 Tolerancia a fallos"
{ hdr "Caída y recuperación de backend_3 (§8.1, §8.2) con Round Robin"
  switch_algo round-robin; echo
  echo "--- IP de backend_3 antes: $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' backend_3)"
  docker compose stop backend_3 2>&1
  docker compose ps
  echo; echo "--- §8.1 6 peticiones con backend_3 detenido (instancia, código HTTP, tiempo total s)"
  for i in $(seq 1 6); do
    r=$(curl -s -w '\n%{http_code} %{time_total}' "$URL/api/hello")
    echo "$(echo "$r" | instance) $(echo "$r" | tail -1)"
  done
  echo; echo "--- 60 peticiones, concurrencia 10, backend_3 detenido"
  seq 1 60 | xargs -P 10 -I{} curl -s -o /dev/null -w '%{http_code}\n' "$URL/api/hello" | sort | uniq -c | sed 's/^/HTTP /'
  echo; docker compose start backend_3 2>&1; sleep 3
  echo "--- IP de backend_3 después: $(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' backend_3)"
  echo; echo "--- §8.2 9 peticiones inmediatamente después de reiniciar backend_3"
  seq_requests 9
  # Nginx (max_fails=1, fail_timeout=10s por defecto) deja fuera la réplica que
  # falló durante 10 s desde su último fallo; pasado ese tiempo vuelve a probarla.
  echo; echo "--- §8.2 9 peticiones 12 s después (pasado fail_timeout=10s)"
  sleep 12
  seq_requests 9
  echo; echo "--- errores registrados por Nginx durante la caída"
  docker logs load-balancer 2>&1 | grep -E '\[(error|warn)\]' | sed 's/, client.*//' | sort | uniq -c | sort -rn | head -8
} > "$EV/16-tolerancia-fallos.txt" 2>&1

echo "== 17 Least Connections vs Round Robin (réplica menos ocupada)"
{ hdr "¿Va cada petición a la réplica con menos peticiones activas? 3 corridas x 300 peticiones, concurrencia 10"
  PY=python3; $PY -c '' 2>/dev/null || PY=python
  for algo in round-robin least-conn; do
    NGINX_CONF="nginx.$algo.conf" docker compose up -d --no-deps load-balancer >/dev/null 2>&1; sleep 2
    echo "===== $algo — directiva activa: $(docker exec load-balancer nginx -T 2>/dev/null | grep -Eo 'least_conn|ip_hash' | head -1)"
    for r in 1 2 3; do echo "-- corrida $r"; $PY -I -X utf8 "$ROOT/docs/lab7-scalability/check_least_conn.py" 300 10; done
    echo
  done
  docker compose up -d --no-deps load-balancer >/dev/null 2>&1   # volver a Round Robin
} > "$EV/17-least-conn-vs-round-robin.txt" 2>&1

echo "== estado final"
docker compose ps
echo "Evidencias en $EV"

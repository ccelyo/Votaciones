"""Complemento P4 de la regresión de seguridad: lo que el Prototipo 3 no podía probar.

A. Revocación de sesión entre réplicas del Gateway (escenario 2, Reverse Proxy / sesiones).
   Se calienta la caché de sesión de gateway-1..3 con el mismo token, se cierra la sesión
   por el WAF y se comprueba que ninguna réplica vuelve a aceptar el token. El log de cada
   réplica debe mostrar el 401 con forwarded=false y, en las réplicas que no atendieron el
   logout, el aviso "session invalidated by peer".

B. El Circuit Breaker no altera las respuestas 401/403 (escenarios 2 y 5).
   Se pausa analytics y se abre su circuito en cada réplica. Con el circuito abierto:
   sin token y token inválido → 401; votante en ruta de administrador → 403; votante en
   ruta de usuario → 503 rápido. Ninguna de esas respuestas contacta a analytics
   (attempts=0, forwarded=false). analytics se reanuda siempre (finally).

Las peticiones directas a cada réplica salen de un contenedor efímero (espivota/netfw:dev)
que comparte el espacio de red del WAF y presenta el certificado del WAF: el mismo camino
que usa el WAF. Los tokens se pasan por variables de entorno, no por la línea de comandos,
y no se imprimen. Las credenciales son las de la semilla de desarrollo (públicas en el repo).

Uso (desde la raíz del repo, con el stack levantado):
    python docs/entregables/P4/evidencias/seguridad/verify-p4-sessions-cb.py [DIR_RESULTADOS]
Sale con 1 si alguna comprobación falla.
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
P = os.environ.get("P", "votaciones")
API = "https://localhost:8088"
CA = ".dev-certs/ca-public/ca.crt"
IMG = os.environ.get("NETFW_IMAGE", "espivota/netfw:dev")
CTX = ssl.create_default_context(cafile=CA)
REPLICAS = ["gateway-1", "gateway-2", "gateway-3"]
OUT = sys.argv[1] if len(sys.argv) > 1 else None
results = []


def check(section, desc, good, detail=""):
    results.append({"section": section, "check": desc, "ok": bool(good), "detail": detail})
    print(f"  [{'OK' if good else 'FALLA'}] {desc}" + (f" — {detail}" if detail else ""))


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(API + path, method=method, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=30) as r:
            return r.status, r.read(), r.headers.get("X-Request-Id")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("X-Request-Id")


def login(user):
    _, c, _ = call("POST", "/api/auth/login", {"username": user, "password": "prueba123"})
    _, t, _ = call("POST", "/api/auth/login/mfa", {"challenge_id": json.loads(c)["challenge_id"], "code": "123456"})
    return json.loads(t)["access_token"]


def container(service):
    return subprocess.run(["docker", "compose", "-p", P, "ps", "-q", service],
                          capture_output=True, text=True, check=True).stdout.split()[0]


# Script que corre dentro del contenedor efímero. Cada línea de $REQS es
# "etiqueta|método|host|ruta|token" (token: V, BAD o vacío). Con LOOP=1, la primera línea
# se repite hasta que el circuito responde 503 en menos de 1 s (o 10 intentos).
PROBE_SH = r'''
run() {
  label=$1 method=$2 host=$3 path=$4 tok=$5
  set -- -s -o /dev/null -D /tmp/h -m 25 -w '%{http_code} %{time_total}' --cacert /ca/ca.crt \
         --cert /c/tls.crt --key /c/tls.key -X "$method"
  case "$tok" in V) set -- "$@" -H "Authorization: Bearer $V";; BAD) set -- "$@" -H "Authorization: Bearer invalid.token.value";; esac
  [ "$method" = POST ] && set -- "$@" -H 'content-type: application/json' --data '{}'
  res=$(curl "$@" "https://$host:8088$path"); rid=$(grep -i '^x-request-id:' /tmp/h | tr -d '\r' | awk '{print $2}')
  echo "$label $res ${rid:--}"
}
first=1
echo "$REQS" | while IFS='|' read -r label method host path tok; do
  [ -z "$label" ] && continue
  if [ "$first" = 1 ] && [ "${LOOP:-0}" = 1 ]; then
    i=0; while [ $i -lt 10 ]; do
      i=$((i+1)); line=$(run "$label#$i" "$method" "$host" "$path" "$tok"); echo "$line"
      set -- $line; [ "$2" = 503 ] && awk "BEGIN{exit !($3 < 1)}" && break
    done
  else run "$label" "$method" "$host" "$path" "$tok"; fi
  first=0
done
'''


def probe(reqs, token="", loop=False):
    """Ejecuta las peticiones desde el espacio de red del WAF. -> [(etiqueta, código, s, request_id)]"""
    root = os.path.abspath(".dev-certs")
    env = dict(os.environ, V=token, REQS="\n".join(reqs), LOOP="1" if loop else "0")
    out = subprocess.run(
        ["docker", "run", "--rm", "--network", f"container:{container('waf')}",
         "-v", f"{root}/ca-public:/ca:ro", "-v", f"{root}/waf:/c:ro",
         "-e", "V", "-e", "REQS", "-e", "LOOP", "--entrypoint", "sh", IMG, "-c", PROBE_SH],
        capture_output=True, text=True, env=env, timeout=400).stdout
    rows = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 4:
            rows.append((parts[0], parts[1], float(parts[2]), parts[3]))
    return rows


def gateway_logs(since):
    """{request_id: entrada de acceso} y lista de eventos por réplica desde `since`."""
    by_id, events = {}, {}
    for rep in REPLICAS:
        raw = subprocess.run(["docker", "logs", "--since", since, container(rep)],
                             capture_output=True, text=True, encoding="utf-8").stdout
        events[rep] = []
        for line in raw.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            e["_replica"] = rep
            events[rep].append(e)
            if "route" in e and e.get("requestId"):
                by_id[e["requestId"]] = e
    return by_id, events


def section_a():
    print("A. Revocación de sesión entre réplicas")
    since = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    time.sleep(1)
    token = login("votante1")
    warm = probe([f"calentar-{r}|GET|{r}|/api/analytics/summary|V" for r in REPLICAS for _ in (1, 2)], token)
    check("A", "token aceptado por las 3 réplicas antes del logout (caché de sesión caliente)",
          len(warm) == 6 and all(c == "200" for _, c, _, _ in warm), " ".join(f"{l}:{c}" for l, c, _, _ in warm))
    status, _, logout_rid = call("POST", "/api/auth/logout", token=token)
    check("A", "logout por el WAF", 200 <= status < 300, f"HTTP {status}")
    after = probe([f"tras-logout-{r}|GET|{r}|/api/analytics/summary|V" for r in REPLICAS], token)
    via_waf, _, _ = call("GET", "/api/analytics/summary", token=token)
    time.sleep(2)
    by_id, events = gateway_logs(since)
    origin = by_id.get(logout_rid, {}).get("_replica", "?")
    check("A", "se identifica la réplica que atendió el logout", origin != "?", origin)
    for rep in REPLICAS:
        if rep == origin:
            continue
        got = [e for e in events[rep] if e.get("message") == "session invalidated by peer" and e.get("token") is True]
        check("A", f"{rep} recibió el aviso de invalidación de {origin}", bool(got),
              f"{len(got)} aviso(s) en el log")
    for label, code, secs, rid in after:
        e = by_id.get(rid, {})
        check("A", f"{label}: token revocado rechazado sin llegar al servicio", code == "401" and e.get("forwarded") is False,
              f"HTTP {code}, log: forwarded={e.get('forwarded')} status={e.get('status')} réplica={e.get('_replica')}")
    check("A", "el mismo token por el WAF tras el logout", via_waf == 401, f"HTTP {via_waf}")


def section_b():
    print("B. Circuit Breaker abierto y respuestas 401/403")
    since = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    time.sleep(1)
    token = login("votante1")
    analytics = container("analytics")
    subprocess.run(["docker", "pause", analytics], check=True, capture_output=True)
    paused_at = time.time()
    try:
        def per_replica(rep):
            return rep, probe([
                f"abrir-{rep}|GET|{rep}|/api/analytics/summary|V",
                f"sin-token-{rep}|GET|{rep}|/api/analytics/summary|",
                f"token-invalido-{rep}|GET|{rep}|/api/analytics/summary|BAD",
                f"votante-ruta-admin-{rep}|POST|{rep}|/api/analytics/elections/1/recompute|V",
                f"votante-ruta-usuario-{rep}|GET|{rep}|/api/analytics/summary|V",
            ], token, loop=True)
        with cf.ThreadPoolExecutor(3) as pool:
            rows = dict(pool.map(per_replica, REPLICAS))
    finally:
        subprocess.run(["docker", "unpause", analytics], check=True, capture_output=True)
        print(f"  analytics reanudado tras {time.time() - paused_at:.1f} s")
    time.sleep(2)
    by_id, events = gateway_logs(since)
    expected = {"sin-token": ("401", "invalid_token/missing"), "token-invalido": ("401", ""),
                "votante-ruta-admin": ("403", ""), "votante-ruta-usuario": ("503", "")}
    for rep in REPLICAS:
        r = rows.get(rep, [])
        opening = [x for x in r if x[0].startswith("abrir-")]
        opened = [e for e in events[rep] if e.get("message") == "circuit state changed" and e.get("to") == "open"
                  and e.get("service") == "analytics"]
        check("B", f"{rep}: circuito de analytics abierto", bool(opened) and opening and opening[-1][1] == "503",
              f"{len(opening)} petición(es) hasta el 503 rápido; transiciones a open en el log: {len(opened)}")
        for label, code, secs, rid in r:
            kind = label.rsplit("-gateway", 1)[0]
            if kind not in expected:
                continue
            e = by_id.get(rid, {})
            want = expected[kind][0]
            untouched = e.get("forwarded") is False and e.get("attempts") == 0
            check("B", f"{label}: HTTP {want} sin contactar a analytics", code == want and untouched,
                  f"HTTP {code} en {secs:.3f} s; log: status={e.get('status')} forwarded={e.get('forwarded')} "
                  f"attempts={e.get('attempts')} circuit={e.get('circuit')}")
    # Recuperación: el circuito se cierra con la primera sonda en half-open que llega a analytics.
    t0 = time.time()
    while time.time() - t0 < 60:
        code, _, _ = call("GET", "/api/analytics/summary", token=token)
        if code == 200:
            break
        time.sleep(1)
    check("B", "analytics vuelve a responder 200 por el WAF tras reanudarlo", code == 200,
          f"{time.time() - t0:.1f} s tras la reanudación")
    return rows


def main():
    print(f"Complemento P4 · {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}")
    cb = subprocess.run(["docker", "exec", container("gateway-1"), "printenv", "GATEWAY_CIRCUIT_BREAKER"],
                        capture_output=True, text=True).stdout.strip()
    if cb != "on":
        print(f"GATEWAY_CIRCUIT_BREAKER={cb or '(vacío)'}: la sección B requiere el patrón activo", file=sys.stderr)
        return 2
    section_a()
    rows = section_b()
    failed = [r for r in results if not r["ok"]]
    print(f"\nResultado: {len(results) - len(failed)} correctos, {len(failed)} fallidos.")
    if OUT:
        with open(os.path.join(OUT, "p4-sessions-cb.json"), "w", encoding="utf-8") as f:
            json.dump({"checks": results, "probes_b": rows}, f, ensure_ascii=False, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

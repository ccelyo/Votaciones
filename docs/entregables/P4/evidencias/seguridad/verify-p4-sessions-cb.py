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

C. Seguridad de la caché de lectura (D2, Cache-Aside con Redis) en una ruta autenticada
   cacheable (`GET /api/elections/:id/parameters`, acceso `user`): la caché se comparte entre réplicas,
   la clave separa a cada usuario, sin token se responde 401 sin consultar la caché, y tras
   el logout el token revocado recibe 401 en las 3 réplicas aunque la respuesta siga en
   Redis (forwarded=false y sin acierto de caché en el log). Además, una respuesta que el
   servicio marca `Cache-Control: no-store` (Tally) no se sirve nunca desde la caché.

Las peticiones directas a cada réplica salen de un contenedor efímero (espivota/netfw:dev)
que comparte el espacio de red de lb-gateway y presenta el certificado del WAF: con D1 el
WAF ya solo llega al balanceador (capa 4, reenvía el mTLS del WAF), y el balanceador llega
a cada réplica por lb-gw-net. Se usa la IP de esa red (--connect-to) porque el nombre de la
réplica también resuelve por discovery-net, que solo admite el health check de Consul.
En run3 (topología sin D1) las sondas salían del espacio de red del WAF. Los tokens se pasan por variables de entorno, no por la línea de comandos,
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
# "etiqueta|método|host|ruta|token" (token: V, W, BAD o vacío). $MAP lleva los
# --connect-to "réplica:8088:IP:8088" de cada réplica. Con LOOP=1, la primera línea
# se repite hasta que el circuito responde 503 en menos de 1 s (o 10 intentos).
PROBE_SH = r'''
run() {
  label=$1 method=$2 host=$3 path=$4 tok=$5
  set -- -s -o /dev/null -D /tmp/h -m 25 -w '%{http_code} %{time_total}' --cacert /ca/ca.crt \
         --cert /c/tls.crt --key /c/tls.key -X "$method"
  ct=$(echo "$MAP" | tr ' ' '\n' | grep "^$host:" | head -1)
  [ -n "$ct" ] && set -- "$@" --connect-to "$ct"
  case "$tok" in V) set -- "$@" -H "Authorization: Bearer $V";; W) set -- "$@" -H "Authorization: Bearer $W";; BAD) set -- "$@" -H "Authorization: Bearer invalid.token.value";; esac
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


def netip(service, network):
    fmt = '{{with index .NetworkSettings.Networks "%s_%s"}}{{.IPAddress}}{{end}}' % (P, network)
    return subprocess.run(["docker", "inspect", "--format", fmt, container(service)],
                          capture_output=True, text=True, check=True).stdout.strip()


def probe(reqs, token="", loop=False, token2=""):
    """Ejecuta las peticiones desde el espacio de red de lb-gateway. -> [(etiqueta, código, s, request_id)]"""
    root = os.path.abspath(".dev-certs")
    mapping = " ".join(f"{r}:8088:{netip(r, 'lb-gw-net')}:8088" for r in REPLICAS)
    env = dict(os.environ, V=token, W=token2, MAP=mapping, REQS="\n".join(reqs), LOOP="1" if loop else "0")
    out = subprocess.run(
        ["docker", "run", "--rm", "--network", f"container:{container('lb-gateway')}",
         "-v", f"{root}/ca-public:/ca:ro", "-v", f"{root}/waf:/c:ro",
         "-e", "V", "-e", "W", "-e", "MAP", "-e", "REQS", "-e", "LOOP", "--entrypoint", "sh", IMG, "-c", PROBE_SH],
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


def find_tallied_election(token):
    """Una elección con conteo publicado (Tally responde con `Cache-Control: no-store`)."""
    admin = login("admin1")
    code, body, _ = call("GET", "/api/elections", token=admin)
    ids = []
    if code == 200:
        data = json.loads(body)
        items = data if isinstance(data, list) else data.get("elections", data.get("items", []))
        ids = sorted({str(e.get("id", e.get("election_id"))) for e in items if isinstance(e, dict)},
                     key=lambda x: int(x) if x.isdigit() else 0, reverse=True)
    for eid in ids[:20]:
        if call("GET", f"/api/tally/elections/{eid}", token=token)[0] == 200:
            return eid
    return None


def section_c():
    print("C. Caché de lectura (Redis) en una ruta autenticada")
    since = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    time.sleep(1)
    t1, t2 = login("votante1"), login("votante2")
    eid = find_tallied_election(t1)
    if not eid:
        check("C", "hay una elección con conteo para probar la caché", False,
              "ninguna; ejecutar antes el E2E de voto (docs/demo/e2e_vote.py)")
        return
    route = f"/api/elections/{eid}/parameters"
    tally = f"/api/tally/elections/{eid}"
    before = probe([f"tally-1-gateway-1|GET|gateway-1|{tally}|V",
                    f"tally-2-gateway-1|GET|gateway-1|{tally}|V",
                    f"u1-llena-gateway-1|GET|gateway-1|{route}|V",
                    f"u1-repite-gateway-2|GET|gateway-2|{route}|V",
                    f"u2-primera-gateway-3|GET|gateway-3|{route}|W",
                    f"sin-token-gateway-1|GET|gateway-1|{route}|"], t1, token2=t2)
    status, _, _ = call("POST", "/api/auth/logout", token=t1)
    check("C", "logout de votante1 por el WAF", 200 <= status < 300, f"HTTP {status}")
    after = probe([f"u1-revocado-{r}|GET|{r}|{route}|V" for r in REPLICAS], t1)
    time.sleep(2)
    by_id, _ = gateway_logs(since)
    log = {label: (code, by_id.get(rid, {})) for label, code, _, rid in before + after}

    def show(label):
        code, e = log.get(label, ("?", {}))
        return f"HTTP {code}; log: réplica={e.get('_replica')} cache={e.get('cache')} forwarded={e.get('forwarded')}"
    codes = [log.get(f"tally-{k}-gateway-1", ("?", {})) for k in (1, 2)]
    check("C", f"{tally} (Tally envía Cache-Control: no-store) no se sirve desde la caché al repetirlo",
          all(c == "200" and e.get("cache") != "hit" and e.get("forwarded") is True for c, e in codes),
          "; ".join(show(f"tally-{k}-gateway-1") for k in (1, 2)))
    code, e = log.get("u1-repite-gateway-2", ("?", {}))
    check("C", f"votante1 repite {route} en otra réplica: acierto en la caché compartida (Redis)",
          code == "200" and e.get("cache") == "hit", show("u1-repite-gateway-2"))
    code, e = log.get("u2-primera-gateway-3", ("?", {}))
    check("C", "votante2 no recibe la entrada cacheada de votante1 (clave por usuario)",
          code == "200" and e.get("cache") != "hit", show("u2-primera-gateway-3"))
    code, e = log.get("sin-token-gateway-1", ("?", {}))
    check("C", "sin token: 401 antes de consultar la caché",
          code == "401" and e.get("forwarded") is False and e.get("cache") != "hit", show("sin-token-gateway-1"))
    for r in REPLICAS:
        label = f"u1-revocado-{r}"
        code, e = log.get(label, ("?", {}))
        check("C", f"{r}: token revocado de votante1 → 401 aunque su respuesta siga en la caché",
              code == "401" and e.get("forwarded") is False and e.get("cache") != "hit", show(label))


def main():
    print(f"Complemento P4 · {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}")
    cb = subprocess.run(["docker", "exec", container("gateway-1"), "printenv", "GATEWAY_CIRCUIT_BREAKER"],
                        capture_output=True, text=True).stdout.strip()
    if cb != "on":
        print(f"GATEWAY_CIRCUIT_BREAKER={cb or '(vacío)'}: la sección B requiere el patrón activo", file=sys.stderr)
        return 2
    section_a()
    section_c()
    rows = section_b()
    failed = [r for r in results if not r["ok"]]
    print(f"\nResultado: {len(results) - len(failed)} correctos, {len(failed)} fallidos.")
    if OUT:
        with open(os.path.join(OUT, "p4-sessions-cb.json"), "w", encoding="utf-8") as f:
            json.dump({"checks": results, "probes_b": rows}, f, ensure_ascii=False, indent=2)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

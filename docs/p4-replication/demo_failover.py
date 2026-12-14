"""Demo del escenario C1 (Replication: Warm Spare) del Prototipo 4.

«Cae el primario → se promueve la réplica → el login sigue funcionando», para
las dos bases de Identity: Auth (postgres) y Census (postgres-census).

  1. Comprueba que cada primario replica en streaming hacia su réplica.
  2. Escribe una fila testigo en cada primario y mide cuánto tarda en verse en la réplica.
  3. Login completo (contraseña + MFA) y lectura del padrón por HTTPS (WAF → Gateway → Identity).
  4. Sondas continuas: GET /api/auth/me cada 0,5 s y POST /api/auth/login cada 4 s.
  5. Mata los primarios (`docker compose kill`, una caída abrupta, no un apagado ordenado).
  6. Ejecuta el failover (postgres-ha/failover.py): aísla, registra y promueve las réplicas.
  7. Mide el RTO (tiempo sin servicio) y comprueba el RPO (las filas testigo siguen ahí).
  8. Login completo y lectura del padrón otra vez, ahora contra los nodos promovidos.
  9. Reincorpora los primarios caídos como réplicas (pg_rewind) y verifica el streaming.

Uso (desde la raíz del repo, con el stack levantado):
    python docs/p4-replication/demo_failover.py [GATEWAY] [--no-rejoin]
GATEWAY por defecto es https://localhost:8088; la CA es .dev-certs/ca-public/ca.crt
(o VOTACIONES_TLS_CA_FILE). La salida también se guarda en docs/p4-replication/resultados.txt.

La demo es repetible: el failover es simétrico, así que una segunda corrida tumba
el nodo que hoy es primario (por ejemplo postgres-replica) y promueve el otro.
"""
from __future__ import annotations

import json
import os
import secrets
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "postgres-ha"))
import failover as ha  # noqa: E402

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REJOIN = "--no-rejoin" not in sys.argv
GW = ARGS[0] if ARGS else "https://localhost:8088"
CA = os.environ.get("VOTACIONES_TLS_CA_FILE") or os.path.join(ROOT, ".dev-certs", "ca-public", "ca.crt")
CTX = ssl.create_default_context(cafile=CA) if os.path.exists(CA) else None
PASSWORD, MFA = "prueba123", "123456"
PROBE_USER, ADMIN_USER = "votante1", "admin1"

OUT_LINES: list[str] = []
PASSED = FAILED = 0
T0 = time.monotonic()


def say(msg: str = "") -> None:
    print(msg, flush=True)
    OUT_LINES.append(msg)


def check(ok: bool, msg: str) -> bool:
    global PASSED, FAILED
    PASSED, FAILED = PASSED + ok, FAILED + (not ok)
    say(f"  [{'OK' if ok else 'FALLA'}] {msg}")
    return ok


def call(method: str, path: str, body=None, token=None, timeout: float = 10):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    except Exception:  # timeout, conexión rechazada...
        return 0, None
    try:
        return code, (json.loads(raw) if raw else None)
    except ValueError:
        return code, None


def full_login(user: str) -> str | None:
    code, c = call("POST", "/api/auth/login", {"username": user, "password": PASSWORD})
    if code != 200 or not c:
        return None
    code, t = call("POST", "/api/auth/login/mfa", {"challenge_id": c["challenge_id"], "code": MFA})
    return t.get("access_token") if code == 200 and t else None


class Prober(threading.Thread):
    """Llama a una ruta a intervalos fijos y guarda (segundo, código HTTP)."""

    def __init__(self, name: str, interval: float, fn):
        super().__init__(daemon=True)
        self.label, self.interval, self.fn = name, interval, fn
        self.samples: list[tuple[float, int]] = []
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.is_set():
            started = time.monotonic()
            code = self.fn()
            self.samples.append((started, code))
            self.stop.wait(max(0.0, self.interval - (time.monotonic() - started)))

    def first_ok_after(self, t: float) -> float | None:
        return next((s for s, c in self.samples if s >= t and c == 200), None)

    def last_ok_before(self, t: float) -> float | None:
        return max((s for s, c in self.samples if s < t and c == 200), default=None)

    def failures_after(self, t: float) -> int:
        return sum(1 for s, c in self.samples if s >= t and c not in (200, 429))

    def first_failure_after(self, t: float) -> float | None:
        return next((s for s, c in self.samples if s >= t and c not in (200, 429)), None)

    def recovered_after(self, t: float) -> float | None:
        """Primera respuesta 200 después del primer error posterior a t. Las
        respuestas 200 que ya estaban en vuelo al momento de la caída no cuentan."""
        fail = self.first_failure_after(t)
        return None if fail is None else self.first_ok_after(fail)

    def timeline(self, t: float) -> str:
        """Secuencia comprimida de códigos desde t, p. ej. 200×3 → 503×18 → 200×4."""
        runs: list[list] = []
        for s, c in self.samples:
            if s < t:
                continue
            if runs and runs[-1][0] == c:
                runs[-1][1] += 1
            else:
                runs.append([c, 1])
        return " → ".join(f"{c or 'sin respuesta'}×{n}" for c, n in runs)


def census_check(token: str, election: str | None) -> None:
    if not election:
        say("  [AVISO] No hay elecciones en Auth: el padrón se verifica solo por SQL")
        return
    code, body = call("GET", f"/api/identity/elections/{election}/voters", token=token)
    check(code == 200, f"GET /api/identity/elections/{election}/voters (lee Census) → {code}, {len(body or [])} inscritos")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    say(f"C1 · Replication (Warm Spare) · Gateway {GW} · {time.strftime('%Y-%m-%d %H:%M:%S')}")
    say()

    primaries = {c: ha.recorded_primary(c) for c in ha.CLUSTERS}
    replicas = {c: ha.other(c, p) for c, p in primaries.items() if p}

    say("1. Topología antes de la falla")
    ha.status(log=lambda m: say("  " + m))
    for cluster, primary in primaries.items():
        if not check(primary is not None, f"{cluster}: hay primario registrado ({primary})"):
            return 1
        streaming = ha.sql(primary, "select count(*) from pg_stat_replication where state = 'streaming'")
        check(streaming not in (None, "0"), f"{cluster}: {primary} replica en streaming hacia {replicas[cluster]}")
    say()

    say("2. Fila testigo en cada primario (RPO)")
    probe = "c1-" + secrets.token_hex(4)
    for cluster, primary in primaries.items():
        ha.sql(primary, "create table if not exists ha_probe (id serial primary key, note text not null, "
                        "at timestamptz not null default now())")
        ha.sql(primary, f"insert into ha_probe (note) values ('{probe}')")
        started = time.monotonic()
        seen = False
        while time.monotonic() - started < 10:
            if ha.sql(replicas[cluster], f"select count(*) from ha_probe where note = '{probe}'") == "1":
                seen = True
                break
            time.sleep(0.1)
        ms = (time.monotonic() - started) * 1000
        check(seen, f"{cluster}: la fila {probe} llega a {replicas[cluster]} (≈ {ms:.0f} ms, incluye docker exec)")
    election = ha.sql(primaries["auth"], "select min(id) from elections") or None
    say()

    say("3. Antes de la falla: login completo y padrón")
    token = full_login(PROBE_USER)
    if not check(token is not None, f"login de {PROBE_USER} (contraseña + MFA)"):
        say("  ¿Está el stack levantado? docker compose up -d --build")
        return 1
    admin = full_login(ADMIN_USER)
    check(admin is not None, f"login de {ADMIN_USER}")
    if admin:
        census_check(admin, election)
    say()

    me = Prober("GET /api/auth/me", 0.5, lambda: call("GET", "/api/auth/me", token=token, timeout=5)[0])
    login = Prober("POST /api/auth/login", 4.0, lambda: call(
        "POST", "/api/auth/login", {"username": PROBE_USER, "password": PASSWORD}, timeout=5)[0])
    for p in (me, login):
        p.start()
    time.sleep(3)

    down = list(primaries.values())
    say(f"4. Falla: docker compose kill {' '.join(down)}")
    t_fail = time.monotonic()
    ha.compose("kill", *down)
    # Esperar a que se note la caída (o 15 s), como lo vería un operador.
    while time.monotonic() - t_fail < 15 and me.failures_after(t_fail) < 2:
        time.sleep(0.2)
    say(f"  Las sondas ya fallan: {me.failures_after(t_fail)} respuestas de error de /me tras la caída")
    say()

    say("5. Failover (python postgres-ha/failover.py all)")
    t_start = time.monotonic()
    for cluster in ha.CLUSTERS:
        ha.failover(cluster, log=lambda m: say("  " + m))
    t_done = time.monotonic()
    say()

    say("6. Recuperación")
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and (me.recovered_after(t_fail) is None or login.first_ok_after(t_done) is None):
        time.sleep(0.2)
    time.sleep(1)
    for p in (me, login):
        p.stop.set()
    for p in (me, login):
        p.join()

    rto_me = me.recovered_after(t_fail)
    rto_login = login.recovered_after(t_fail) or login.first_ok_after(t_done)
    check(rto_me is not None, f"GET /api/auth/me vuelve a responder 200 (sesión creada ANTES de la falla)")
    check(rto_login is not None, f"POST /api/auth/login vuelve a responder 200")
    say(f"  Caída → fin del failover: {t_done - t_fail:.1f} s  (detección {t_start - t_fail:.1f} s + script {t_done - t_start:.1f} s)")
    if rto_me is not None:
        say(f"  RTO (GET /api/auth/me): {rto_me - t_fail:.1f} s desde la caída hasta la primera respuesta 200")
        say("    sin reiniciar Identity ni cambiar su DATABASE_URL (se reconecta sola al nodo promovido)")
    if rto_login is not None:
        say(f"  RTO (POST /api/auth/login, sonda cada 4 s): {rto_login - t_fail:.1f} s desde la caída")
    say(f"  Línea de tiempo /me desde la caída:   {me.timeline(t_fail)}")
    say(f"  Línea de tiempo login desde la caída: {login.timeline(t_fail)}")
    say(f"  Respuestas con error de /me: {me.failures_after(t_fail)} de {sum(1 for s, _ in me.samples if s >= t_fail)}"
        f" · 429 (límite de tasa) ignorados: {sum(1 for _, c in login.samples if c == 429)}")
    say()

    say("7. Datos tras la promoción (RPO y escritura)")
    new_primaries = {c: ha.recorded_primary(c) for c in ha.CLUSTERS}
    for cluster, node in new_primaries.items():
        check(node == replicas[cluster], f"{cluster}: el primario registrado ahora es {node}")
        check(ha.sql(node, f"select count(*) from ha_probe where note = '{probe}'") == "1",
              f"{cluster}: la fila testigo {probe} sigue en {node} (no se perdió ningún commit confirmado)")
        check(ha.sql(node, f"insert into ha_probe (note) values ('{probe}-post') returning id") is not None,
              f"{cluster}: {node} acepta escrituras")
    token2 = full_login(PROBE_USER)
    check(token2 is not None, f"login completo de {PROBE_USER} contra el nodo promovido (crea reto MFA y sesión)")
    admin2 = full_login(ADMIN_USER)
    if admin2:
        census_check(admin2, election)
    say()

    if REJOIN:
        say("8. Reincorporación de los primarios caídos como réplicas (pg_rewind)")
        for cluster in ha.CLUSTERS:
            try:
                ha.rejoin(cluster, log=lambda m: say("  " + m))
                check(True, f"{cluster}: {primaries[cluster]} vuelve como réplica de {new_primaries[cluster]}")
            except RuntimeError as exc:
                check(False, str(exc))
        say()
        ha.status(log=lambda m: say("  " + m))
        say()

    say(f"Resultado: {PASSED} OK, {FAILED} FALLA")
    with open(os.path.join(HERE, "resultados.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(OUT_LINES) + "\n")
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

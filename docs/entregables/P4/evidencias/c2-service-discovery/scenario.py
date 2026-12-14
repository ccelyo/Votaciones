#!/usr/bin/env python3
"""Escenario C2 (Service Discovery): una réplica del Gateway falla con carga.

Mide, con el stack completo levantado (docker compose up -d):

  1. Reparto antes de la falla: a qué réplica fue cada conexión (log de lb-gateway).
  2. Falla: `docker compose stop` (caída) o `pause` (proceso colgado) de la réplica.
  3. Detección: cuándo Consul marca su health check como critical.
  4. Reacción: cuándo consul-template la quita del upstream de lb-gateway
     (línea `upstream-update` con la hora de Docker).
  5. Efecto en los clientes: carga continua por el WAF durante todo el escenario
     (estado y latencia de cada petición), y reparto después de la falla.
  6. Recuperación: la réplica vuelve, Consul la ve sana y vuelve al upstream.

Uso (desde la raíz del repo):
  python3 docs/entregables/P4/evidencias/c2-service-discovery/scenario.py
  FAULT=pause python3 .../scenario.py

Variables: FAULT (stop|pause), TARGET (gateway-2), HOLD_S (15), CONCURRENCY (4),
GATEWAY_PORT (8088), P (votaciones), CERTS_DIR (.dev-certs), OUT (results/<fecha>-<falla>).
Solo usa la biblioteca estándar de Python.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import ssl
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from collections import Counter
from pathlib import Path

P = os.environ.get("P", "votaciones")
FAULT = os.environ.get("FAULT", "stop")
TARGET = os.environ.get("TARGET", "gateway-2")
SERVICE = TARGET.rsplit("-", 1)[0]
LB = f"lb-{SERVICE}"
HOLD_S = float(os.environ.get("HOLD_S", "15"))
CONCURRENCY = int(os.environ.get("CONCURRENCY", "4"))
GW_PORT = os.environ.get("GATEWAY_PORT", "8088")
CERTS = Path(os.environ.get("CERTS_DIR", ".dev-certs"))
URL = f"https://localhost:{GW_PORT}/healthz"
HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("OUT", HERE / "results" / f"{dt.datetime.now():%Y%m%d-%H%M%S}-{FAULT}"))

if SERVICE != "gateway":
    sys.exit("TARGET debe ser una réplica del Gateway (gateway-1..3): la carga entra por el WAF")
if FAULT not in ("stop", "pause"):
    sys.exit("FAULT debe ser stop o pause")


def now() -> float:
    return time.time()


def dc(*args: str, check: bool = True) -> str:
    r = subprocess.run(["docker", "compose", "-p", P, *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def consul_health(service: str) -> list[dict]:
    out = dc("exec", "-T", LB, "curl", "-sS", "--fail", "-m", "3", "--cacert", "/run/ca/ca.crt",
             "--cert", "/run/certs/tls.crt", "--key", "/run/certs/tls.key",
             f"https://consul:8501/v1/health/service/{service}")
    rows = []
    for r in json.loads(out):
        checks = [c for c in r["Checks"] if c["ServiceID"]]
        rows.append({"id": r["Service"]["ID"], "address": r["Service"]["Address"],
                     "port": r["Service"]["Port"], "status": checks[0]["Status"] if checks else "?",
                     "output": (checks[0].get("Output") or "").strip()[:200] if checks else ""})
    return sorted(rows, key=lambda r: r["id"])


def upstream() -> list[str]:
    conf = dc("exec", "-T", LB, "cat", "/etc/nginx/stream.d/backend.conf")
    return re.findall(r"instance=(\S+)", conf)


def target_status() -> str:
    for r in consul_health(SERVICE):
        if r["id"] == TARGET:
            return r["status"]
    return "absent"


def wait_until(pred, timeout: float, step: float = 0.2) -> float | None:
    end = now() + timeout
    while now() < end:
        try:
            if pred():
                return now()
        except Exception:
            pass
        time.sleep(step)
    return None


def lb_log(since: str) -> list[tuple[float, str]]:
    """Líneas del log de lb-gateway con la hora de Docker (epoch)."""
    out = dc("logs", "-t", "--no-log-prefix", "--since", since, LB)
    lines = []
    for line in out.splitlines():
        ts, _, rest = line.partition(" ")
        try:
            t = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")[:26] + "+00:00").timestamp()
        except ValueError:
            continue
        lines.append((t, rest))
    return lines


# --- Carga continua por el WAF -------------------------------------------------
ctx = ssl.create_default_context(cafile=str(CERTS / "ca-public" / "ca.crt"))
samples: list[tuple[float, float, int | str]] = []  # (inicio, latencia s, estado)
stop_load = threading.Event()
lock = threading.Lock()


def worker() -> None:
    while not stop_load.is_set():
        t0 = now()
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "c2-scenario"})
            with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
                resp.read()
                status: int | str = resp.status
        except urllib.error.HTTPError as e:
            status = e.code
        except Exception as e:  # noqa: BLE001
            status = type(e).__name__
        with lock:
            samples.append((t0, now() - t0, status))
        time.sleep(0.05)


def pct(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    values = sorted(values)
    return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]


def summarize(window: list[tuple[float, float, int | str]]) -> dict:
    lat = [s[1] * 1000 for s in window]
    st = Counter(str(s[2]) for s in window)
    return {"requests": len(window), "status": dict(st),
            "errors": sum(n for k, n in st.items() if k != "200"),
            "p50_ms": round(pct(lat, 0.5), 1), "p95_ms": round(pct(lat, 0.95), 1),
            "max_ms": round(max(lat), 1) if lat else None}


def distribution(lines: list[tuple[float, str]], t_from: float, t_to: float, ip_to_id: dict) -> dict:
    """Conexiones atendidas por réplica. Si nginx reintentó (proxy_next_upstream), el
    log trae varias direcciones: la última atendió y las anteriores cuentan como
    intento fallido de esa réplica."""
    served: Counter = Counter()
    failed: Counter = Counter()
    for t, line in lines:
        m = re.search(r"upstream=(.*?) status=", line)
        if not m or not (t_from <= t <= t_to):
            continue
        ids = [ip_to_id.get(a.strip().rsplit(":", 1)[0], a.strip()) for a in m.group(1).split(",")]
        served[ids[-1]] += 1
        for i in ids[:-1]:
            failed[i] += 1
    return {"served": dict(sorted(served.items())), "failed_attempts_retried": dict(sorted(failed.items()))}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = []

    def say(msg: str) -> None:
        line = f"[{dt.datetime.now():%H:%M:%S.%f}"[:-3] + f"] {msg}"
        print(line, flush=True)
        log_lines.append(line)

    before = consul_health(SERVICE)
    say(f"Catálogo antes: {[(r['id'], r['address'], r['status']) for r in before]}")
    say(f"Upstream de {LB} antes: {upstream()}")
    if sum(r["status"] == "passing" for r in before) < 3:
        sys.exit("Se necesitan las 3 réplicas sanas antes de empezar (docker compose up -d)")
    ip_to_id = {r["address"]: r["id"] for r in before}

    since = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    time.sleep(1.1)
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(CONCURRENCY)]
    for th in threads:
        th.start()
    say(f"Carga: {CONCURRENCY} clientes en bucle contra {URL} (WAF -> lb-gateway -> réplica)")
    time.sleep(8)

    t_fault = now()
    say(f"FALLA: docker compose {FAULT} {TARGET}")
    dc(FAULT, TARGET)
    t_critical = wait_until(lambda: target_status() in ("critical", "absent"), 60)
    say(f"Consul marca {TARGET} critical: +{t_critical - t_fault:.2f} s" if t_critical else "Consul NO lo marcó critical en 60 s")
    t_removed = wait_until(lambda: TARGET not in upstream(), 60)
    say(f"{TARGET} fuera del upstream de {LB}: +{t_removed - t_fault:.2f} s" if t_removed else "NO salió del upstream en 60 s")
    say(f"Catálogo con la falla: {[(r['id'], r['status']) for r in consul_health(SERVICE)]}")
    say(f"Upstream con la falla: {upstream()}")
    time.sleep(HOLD_S)

    t_restore = now()
    if FAULT == "stop":
        say(f"RECUPERACIÓN: docker compose up -d {TARGET} {TARGET}-fw {TARGET}-reg")
        dc("up", "-d", "--no-deps", TARGET, f"{TARGET}-fw", f"{TARGET}-reg")
    else:
        say(f"RECUPERACIÓN: docker compose unpause {TARGET}")
        dc("unpause", TARGET)
    t_passing = wait_until(lambda: target_status() == "passing", 120)
    say(f"Consul ve {TARGET} sano otra vez: +{t_passing - t_restore:.2f} s" if t_passing else "NO volvió a passing en 120 s")
    t_back = wait_until(lambda: TARGET in upstream(), 60)
    say(f"{TARGET} de vuelta en el upstream: +{t_back - t_restore:.2f} s" if t_back else "NO volvió al upstream en 60 s")
    time.sleep(8)
    stop_load.set()
    for th in threads:
        th.join(timeout=35)
    t_end = now()

    after = consul_health(SERVICE)
    say(f"Catálogo al final: {[(r['id'], r['address'], r['status']) for r in after]}")
    ip_to_id.update({r["address"]: r["id"] for r in after})
    lines = lb_log(since)
    updates = [(t, l) for t, l in lines if "upstream-update" in l]

    with lock:
        data = list(samples)
    phases = {
        "1_antes_de_la_falla": (0, t_fault),
        "2_falla_hasta_salir_del_upstream": (t_fault, t_removed or t_end),
        "3_sin_la_replica": (t_removed or t_end, t_back or t_end),
        "4_replica_de_vuelta": (t_back or t_end, t_end),
    }
    result = {
        "fault": FAULT, "target": TARGET, "url": URL, "concurrency": CONCURRENCY,
        "consul_check": "HTTPS GET /healthz cada 2 s, timeout 1 s, critical tras 2 fallos",
        "times_s": {
            "fault_to_critical": round(t_critical - t_fault, 2) if t_critical else None,
            "fault_to_removed_from_upstream": round(t_removed - t_fault, 2) if t_removed else None,
            "restore_to_passing": round(t_passing - t_restore, 2) if t_passing else None,
            "restore_to_back_in_upstream": round(t_back - t_restore, 2) if t_back else None,
        },
        "upstream_updates": [{"t_rel_fault_s": round(t - t_fault, 2), "line": l} for t, l in updates],
        "phases": {name: {**summarize([s for s in data if a <= s[0] < b]),
                          "connections_per_replica": distribution(lines, a, b, ip_to_id)}
                   for name, (a, b) in phases.items()},
        "total": summarize(data),
        "non_200": [{"t_rel_fault_s": round(s[0] - t_fault, 2), "latency_ms": round(s[1] * 1000), "status": s[2]}
                    for s in data if s[2] != 200][:50],
    }
    (OUT / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    (OUT / "timeline.txt").write_text("\n".join(log_lines) + "\n")
    (OUT / "lb-gateway.log").write_text("\n".join(f"{dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()} {l}" for t, l in lines) + "\n")
    (OUT / f"consul-{SERVICE}-final.json").write_text(json.dumps(after, indent=2))

    print()
    print(json.dumps({k: result[k] for k in ("times_s", "phases", "total")}, indent=2, ensure_ascii=False))
    print(f"\nResultados en {OUT}")


if __name__ == "__main__":
    main()

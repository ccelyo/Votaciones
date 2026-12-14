"""Carga controlada contra una ruta del Gateway (a través del WAF) para la demo C4.

Envía un número FIJO de peticiones (no una duración fija) con una concurrencia fija,
de modo que las corridas con y sin el patrón tienen exactamente la misma carga aunque
la de referencia tarde mucho más. En paralelo consulta otras rutas legítimas cada
segundo para comprobar que siguen funcionando durante la falla.

Solo biblioteca estándar. Uso (desde la raíz del repo):
    python measure.py --label on-full --requests 60 --concurrency 6 --out DIR

Credenciales de desarrollo (seed de identity): votante1 / prueba123, MFA 123456.
El token nunca se escribe en los resultados.
"""
import argparse
import csv
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
CA = os.path.join(ROOT, ".dev-certs", "ca-public", "ca.crt")


def make_ctx():
    return ssl.create_default_context(cafile=CA)


def call(base, method, path, ctx, token=None, body=None, timeout=120.0):
    """Devuelve (status, ms, request_id, error). status=0 si no hubo respuesta HTTP."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as r:
            r.read()
            return r.status, (time.perf_counter() - started) * 1000, r.headers.get("X-Request-Id"), ""
    except urllib.error.HTTPError as e:
        e.read()
        return e.code, (time.perf_counter() - started) * 1000, e.headers.get("X-Request-Id"), ""
    except Exception as e:  # timeout del cliente, conexión cortada...
        return 0, (time.perf_counter() - started) * 1000, None, type(e).__name__


def login(base, ctx, user="votante1"):
    req = urllib.request.Request(
        base + "/api/auth/login", method="POST",
        data=json.dumps({"username": user, "password": "prueba123"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
        challenge = json.loads(r.read())["challenge_id"]
    req = urllib.request.Request(
        base + "/api/auth/login/mfa", method="POST",
        data=json.dumps({"challenge_id": challenge, "code": "123456"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def percentile(values, p):
    """Percentil por rango más cercano (nearest-rank)."""
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, int(-(-p * len(ordered) // 100)) - 1))
    return round(ordered[k], 1)


def stats(rows):
    lat = [r["ms"] for r in rows]
    by_status = {}
    for r in rows:
        by_status.setdefault(str(r["status"]), []).append(r["ms"])
    return {
        "count": len(rows),
        "status": {k: len(v) for k, v in sorted(by_status.items())},
        "p50_ms": percentile(lat, 50),
        "p95_ms": percentile(lat, 95),
        "max_ms": round(max(lat), 1) if lat else None,
        "by_status": {
            k: {"count": len(v), "p50_ms": percentile(v, 50), "p95_ms": percentile(v, 95)}
            for k, v in sorted(by_status.items())
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://localhost:8088")
    ap.add_argument("--path", default="/api/analytics/summary")
    ap.add_argument("--label", required=True)
    ap.add_argument("--requests", type=int, default=60)
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--client-timeout", type=float, default=120.0)
    ap.add_argument("--control", default="/api/elections/open,/api/auth/me")
    ap.add_argument("--control-interval", type=float, default=1.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    ctx = make_ctx()
    token = login(args.base, ctx)

    rows, control_rows = [], []
    lock = threading.Lock()
    done = threading.Event()
    t0 = time.time()

    def one(i):
        start = time.time()
        status, ms, rid, err = call(args.base, "GET", args.path, ctx, token, timeout=args.client_timeout)
        with lock:
            rows.append({"i": i, "start_s": round(start - t0, 3), "status": status, "ms": round(ms, 1),
                         "request_id": rid or "", "client_error": err})

    def control():
        paths = [p for p in args.control.split(",") if p]
        while not done.is_set():
            for path in paths:
                start = time.time()
                status, ms, rid, err = call(args.base, "GET", path, ctx, token, timeout=30)
                control_rows.append({"path": path, "start_s": round(start - t0, 3), "status": status,
                                     "ms": round(ms, 1), "request_id": rid or "", "client_error": err})
            done.wait(args.control_interval)

    watcher = threading.Thread(target=control, daemon=True)
    watcher.start()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        list(pool.map(one, range(args.requests)))
    done.set()
    watcher.join(timeout=35)
    elapsed = time.time() - t0

    rows.sort(key=lambda r: r["i"])
    summary = {
        "label": args.label,
        "path": args.path,
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
        "started_epoch": round(t0, 3),
        "requests": args.requests,
        "concurrency": args.concurrency,
        "client_timeout_s": args.client_timeout,
        "elapsed_s": round(elapsed, 1),
        "throughput_rps": round(args.requests / elapsed, 2),
        "client_errors": sum(1 for r in rows if r["status"] == 0),
        "result": stats(rows),
        "control": {p: stats([r for r in control_rows if r["path"] == p]) for p in args.control.split(",") if p},
    }
    with open(os.path.join(args.out, f"{args.label}.requests.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    if control_rows:
        with open(os.path.join(args.out, f"{args.label}.control.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(control_rows[0].keys()))
            w.writeheader()
            w.writerows(control_rows)
    with open(os.path.join(args.out, f"{args.label}.summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

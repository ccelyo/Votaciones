"""Mide la recuperación tras `docker unpause analytics`.

Consulta la ruta cada `--interval` segundos durante `--duration` segundos (una petición
a la vez) y registra la línea de tiempo. Todos los tiempos se miden desde el
`unpause` (`--unpause-epoch`), no desde el inicio del sondeo, que empieza unos segundos
después (arranque de Python y login). Informa:
  - poll_started_after_unpause_s: cuándo salió el primer sondeo;
  - first_200_after_unpause_s: primera respuesta 200;
  - stable_200_after_unpause_s: inicio de la racha final de respuestas 200 (desde ahí
    ninguna falló), o null si la ruta nunca se estabilizó.
Si el primer sondeo ya da 200, la recuperación real fue en algún momento entre el
unpause y ese sondeo: el valor es una cota superior.
Uso: python recovery.py --label on-full --out DIR --unpause-epoch T [--duration 30]
"""
import argparse
import csv
import json
import os
import time

from measure import call, login, make_ctx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://localhost:8088")
    ap.add_argument("--path", default="/api/analytics/summary")
    ap.add_argument("--label", required=True)
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--interval", type=float, default=0.25)
    ap.add_argument("--unpause-epoch", type=float, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    ctx = make_ctx()
    token = login(args.base, ctx)
    t0 = time.time()
    rows = []
    while time.time() - t0 < args.duration:
        start = time.time()
        status, ms, rid, err = call(args.base, "GET", args.path, ctx, token, timeout=120)
        rows.append({"t_s": round(start - args.unpause_epoch, 3), "status": status, "ms": round(ms, 1),
                     "request_id": rid or "", "client_error": err})
        time.sleep(max(0.0, args.interval - (time.time() - start)))

    first_200 = next((r["t_s"] for r in rows if r["status"] == 200), None)
    stable = None
    if rows and rows[-1]["status"] == 200:
        i = len(rows) - 1
        while i > 0 and rows[i - 1]["status"] == 200:
            i -= 1
        stable = rows[i]["t_s"]
    statuses = {}
    for r in rows:
        statuses[str(r["status"])] = statuses.get(str(r["status"]), 0) + 1
    summary = {
        "label": args.label,
        "unpause_epoch": args.unpause_epoch,
        "started_epoch": round(t0, 3),
        "started_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
        "poll_started_after_unpause_s": round(t0 - args.unpause_epoch, 3),
        "probes": len(rows),
        "status": statuses,
        "first_200_after_unpause_s": first_200,
        "first_probe_was_200": bool(rows) and rows[0]["status"] == 200,
        "stable_200_after_unpause_s": stable,
        "timeline_until_stable": [r for r in rows if stable is None or r["t_s"] <= stable],
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, f"{args.label}.recovery.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(args.out, f"{args.label}.recovery.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k != "timeline_until_stable"}, indent=2))


if __name__ == "__main__":
    main()

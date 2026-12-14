"""Cruza los resultados del cliente con los logs de las 3 réplicas del Gateway.

Entrada: `docker compose logs --timestamps --no-color gateway-1 gateway-2 gateway-3`
guardado en un archivo, más los CSV/JSON de measure.py y recovery.py.
Por cada petición del cliente busca su línea de acceso (por X-Request-Id) y obtiene
la réplica que la atendió, `attempts` (intentos HTTP reales hacia Analytics),
`forwarded` y `circuit`. También lista las transiciones del circuito de Analytics
por réplica, con su tiempo relativo al inicio de la carga y al `unpause`.

Uso: python analyze_logs.py --label on-full --out DIR --logs DIR/on-full.gateway.log [--unpause-epoch T]
"""
import argparse
import csv
import json
import os
import re
from datetime import datetime

LINE = re.compile(r"^(?P<svc>\S+)\s+\|\s+(?P<ts>\d{4}-\d\d-\d\dT[\d:.]+Z)\s+(?P<json>\{.*\})\s*$")


def epoch(ts):
    # Docker usa nanosegundos; Python acepta hasta microsegundos.
    head, frac = ts.rstrip("Z").split(".") if "." in ts else (ts.rstrip("Z"), "0")
    return datetime.fromisoformat(head + "+00:00").timestamp() + float("0." + frac)


def replica(svc):
    # "gateway-2-1" (servicio-réplica de Compose) -> "gateway-2"
    return re.sub(r"-\d+$", "", svc)


def load_logs(path):
    entries = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            m = LINE.match(raw.strip())
            if not m:
                continue
            try:
                body = json.loads(m.group("json"))
            except ValueError:
                continue
            body["_replica"] = replica(m.group("svc"))
            body["_t"] = epoch(m.group("ts"))
            entries.append(body)
    return entries


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--logs", required=True)
    ap.add_argument("--unpause-epoch", type=float)
    ap.add_argument("--service", default="analytics")
    args = ap.parse_args()

    with open(os.path.join(args.out, f"{args.label}.summary.json"), encoding="utf-8") as f:
        summary = json.load(f)
    t0 = summary["started_epoch"]
    entries = load_logs(args.logs)
    access = {e["requestId"]: e for e in entries if "ms" in e and "requestId" in e and "method" in e}

    def section(rows):
        per_replica, attempts, forwarded, missing = {}, 0, 0, 0
        fast_fail = {"count": 0, "status_503": 0, "attempts_0": 0, "forwarded_false": 0}
        for r in rows:
            e = access.get(r["request_id"])
            if not e:
                missing += 1
                continue
            rep = per_replica.setdefault(e["_replica"], {"requests": 0, "attempts": 0, "status": {}, "circuit": {}})
            rep["requests"] += 1
            rep["attempts"] += e.get("attempts", 0)
            rep["status"][str(e["status"])] = rep["status"].get(str(e["status"]), 0) + 1
            c = str(e.get("circuit"))
            rep["circuit"][c] = rep["circuit"].get(c, 0) + 1
            attempts += e.get("attempts", 0)
            forwarded += 1 if e.get("forwarded") else 0
            # Rechazo del circuito: el circuito no admitió la petición (no salió ningún intento).
            if e.get("circuit") in ("open", "half-open") and e.get("attempts", 0) == 0:
                fast_fail["count"] += 1
                fast_fail["status_503"] += e["status"] == 503
                fast_fail["attempts_0"] += e.get("attempts", 0) == 0
                fast_fail["forwarded_false"] += e.get("forwarded") is False
        return {
            "matched_in_logs": len(rows) - missing,
            "missing_in_logs": missing,
            "http_attempts_to_service": attempts,
            "forwarded_requests": forwarded,
            "circuit_rejections": fast_fail,
            "per_replica": dict(sorted(per_replica.items())),
        }

    load_rows = read_csv(os.path.join(args.out, f"{args.label}.requests.csv"))
    recovery_rows = read_csv(os.path.join(args.out, f"{args.label}.recovery.csv"))
    transitions = [
        {
            "replica": e["_replica"],
            "from": e["from"],
            "to": e["to"],
            "reason": e.get("reason"),
            "t_from_load_start_s": round(e["_t"] - t0, 2),
            **({"t_from_unpause_s": round(e["_t"] - args.unpause_epoch, 2)} if args.unpause_epoch else {}),
        }
        for e in entries
        if e.get("message") == "circuit state changed" and e.get("service") == args.service and e["_t"] >= t0 - 1
    ]
    retries = [e for e in entries if e.get("message") == "upstream retry" and e.get("service") == args.service and e["_t"] >= t0 - 1]
    opened = {}
    for t in transitions:
        if t["from"] == "closed" and t["to"] == "open" and t["replica"] not in opened:
            opened[t["replica"]] = t["t_from_load_start_s"]
    closed_after_unpause = {}
    for t in transitions:
        if t["to"] == "closed" and args.unpause_epoch and t.get("t_from_unpause_s", -1) >= 0:
            closed_after_unpause.setdefault(t["replica"], t["t_from_unpause_s"])

    result = {
        "label": args.label,
        "load_started_epoch": t0,
        "unpause_epoch": args.unpause_epoch,
        "load": section(load_rows),
        "recovery": section(recovery_rows) if recovery_rows else None,
        "retries_logged": len(retries),
        "transitions": transitions,
        "time_to_open_s_by_replica": opened,
        "time_to_close_after_unpause_s_by_replica": closed_after_unpause,
    }
    with open(os.path.join(args.out, f"{args.label}.analysis.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

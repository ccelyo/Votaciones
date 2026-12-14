"""Tabla comparativa (Markdown) a partir de los resultados de una serie.

Uso: python summarize.py results/run2 > results/run2/RESUMEN.md
Lee *.summary.json, *.analysis.json y *.recovery.json; no ejecuta nada contra el stack.
"""
import json
import os
import sys

RUNS = [
    ("off-70s", "Sin patrón, timeout actual (70 s)"),
    ("on-full", "Con patrón completo (3 s por intento, 2 reintentos)"),
    ("off-3s", "Control: sin patrón, timeout 3 s"),
    ("on-3s-noretry", "Control: con patrón, timeout 3 s, sin reintentos"),
]


def load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def fmt(value, unit=""):
    return "—" if value is None else f"{value}{unit}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows usa cp1252
    d = sys.argv[1]
    print(f"# Resumen de la serie `{os.path.basename(os.path.normpath(d))}`\n")
    print("Carga con Analytics en pausa: GET /api/analytics/summary, mismas peticiones, concurrencia,")
    print("réplicas y credencial en todas las corridas (ver `*.conditions.txt`).\n")
    print("| Corrida | Peticiones | Códigos | p50 | p95 | Duración | Intentos HTTP a Analytics | Peticiones que salieron | Rechazos del circuito (503, attempts 0, forwarded false) |")
    print("|---|---|---|---|---|---|---|---|---|")
    rows = []
    for label, desc in RUNS:
        s = load(os.path.join(d, f"{label}.summary.json"))
        a = load(os.path.join(d, f"{label}.analysis.json"))
        r = load(os.path.join(d, f"{label}.recovery.json"))
        h = load(os.path.join(d, f"{label}-sano.summary.json"))
        if not s or not a:
            continue
        rows.append((label, desc, s, a, r, h))
        res, ld = s["result"], a["load"]
        rej = ld["circuit_rejections"]
        codes = ", ".join(f"{k}: {v}" for k, v in res["status"].items())
        print(f"| `{label}` — {desc} | {s['requests']} | {codes} | {res['p50_ms']} ms | {res['p95_ms']} ms | "
              f"{s['elapsed_s']} s | {ld['http_attempts_to_service']} | {ld['forwarded_requests']} | "
              f"{rej['count']} ({rej['status_503']} / {rej['attempts_0']} / {rej['forwarded_false']}) |")

    print("\n## Latencia por código\n")
    print("| Corrida | Código | Cantidad | p50 | p95 |")
    print("|---|---|---|---|---|")
    for label, _, s, *_ in rows:
        for code, v in s["result"]["by_status"].items():
            print(f"| `{label}` | {code} | {v['count']} | {v['p50_ms']} ms | {v['p95_ms']} ms |")

    print("\n## Reparto por réplica\n")
    print("| Corrida | Réplica | Peticiones | Intentos | Códigos |")
    print("|---|---|---|---|---|")
    for label, _, _, a, *_ in rows:
        for rep, v in a["load"]["per_replica"].items():
            codes = ", ".join(f"{k}: {n}" for k, n in v["status"].items())
            print(f"| `{label}` | {rep} | {v['requests']} | {v['attempts']} | {codes} |")

    print("\n## Apertura y recuperación (segundos)\n")
    print("Apertura: desde la primera petición de la carga. Recuperación: desde el `unpause`.\n")
    print("| Corrida | Apertura por réplica | Cierre por réplica tras el unpause | Primer sondeo | Primer 200 | Estable desde | Sondeos |")
    print("|---|---|---|---|---|---|---|")
    for label, _, _, a, r, _ in rows:
        opened = ", ".join(f"{k}: {v}" for k, v in sorted(a["time_to_open_s_by_replica"].items())) or "no aplica"
        closed = ", ".join(f"{k}: {v}" for k, v in sorted(a["time_to_close_after_unpause_s_by_replica"].items())) or "no aplica"
        if r and "poll_started_after_unpause_s" in r:
            first = fmt(r["first_200_after_unpause_s"])
            if r.get("first_probe_was_200"):
                first = f"≤ {first} (el primer sondeo ya dio 200)"
            codes = ", ".join(f"{k}: {n}" for k, n in r["status"].items())
            print(f"| `{label}` | {opened} | {closed} | {r['poll_started_after_unpause_s']} | {first} | "
                  f"{fmt(r['stable_200_after_unpause_s'])} | {codes} |")
        else:
            print(f"| `{label}` | {opened} | {closed} | — | — | — | — |")

    print("\n## Transiciones del circuito de Analytics\n")
    print("| Corrida | Réplica | Transición | Motivo | s desde la carga | s desde el unpause |")
    print("|---|---|---|---|---|---|")
    for label, _, _, a, *_ in rows:
        for t in a["transitions"]:
            print(f"| `{label}` | {t['replica']} | {t['from']} → {t['to']} | {t['reason']} | "
                  f"{t['t_from_load_start_s']} | {fmt(t.get('t_from_unpause_s'))} |")

    print("\n## Rutas no afectadas durante la falla y ruta con Analytics sano\n")
    print("| Corrida | Ruta | Peticiones | Códigos | p95 |")
    print("|---|---|---|---|---|")
    for label, _, s, _, _, h in rows:
        for path, v in s["control"].items():
            codes = ", ".join(f"{k}: {n}" for k, n in v["status"].items())
            print(f"| `{label}` (falla) | {path} | {v['count']} | {codes} | {v['p95_ms']} ms |")
        if h:
            codes = ", ".join(f"{k}: {n}" for k, n in h["result"]["status"].items())
            print(f"| `{label}` (Analytics sano) | /api/analytics/summary | {h['requests']} | {codes} | {h['result']['p95_ms']} ms |")


if __name__ == "__main__":
    main()

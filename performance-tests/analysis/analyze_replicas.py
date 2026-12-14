#!/usr/bin/env python3
"""Análisis de la campaña D1 (Load Balancer): 1, 2 y 3 réplicas.

Lee los resúmenes de k6 (uno por corrida) de `d1-load-balancer/runs/`, agrupa por
punto de entrada (WAF o lb-gateway directo), configuración (réplicas de Gateway /
Identity) y VUs, y calcula:

  - throughput útil (solo 2xx), p50/p95/p99 y errores por punto (mediana si hay
    repeticiones);
  - speedup respecto a la configuración 1:1 en el mismo nivel y entrada;
  - el pico de throughput de cada configuración y su knee (último nivel cuyo
    aumento respecto al anterior supera `--gain`, 10 % por defecto, criterio del Lab 6);
  - el primer nivel con error > 1 %;
  - CPU media durante la fase sostenida (de `d1-load-balancer/stats/*.csv`) del WAF,
    cada réplica del Gateway y de Identity y PostgreSQL, en % de un núcleo.

Escribe summary.csv, summary.md y, si hay matplotlib, curves-<entrada>.png.

Uso: python3 performance-tests/analysis/analyze_replicas.py [--dir RUTA] [--gain 0.10]
"""

import argparse
import csv
import datetime as dt
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_DIR = ROOT / "docs" / "entregables" / "P4" / "evidencias" / "d1-load-balancer"


def med(values):
    return statistics.median(values)


def load_runs(runs_dir: Path):
    points: dict[tuple, list[dict]] = {}
    for path in sorted(runs_dir.glob("*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if run.get("mode") != "level" or not run.get("replicas_gateway"):
            continue
        key = (run.get("entry", "?"), run["replicas_gateway"], run["replicas_identity"], run["vus"])
        points.setdefault(key, []).append(run)
    return points


def load_stats(stats_dir: Path):
    """{contenedor: [(época, cpu%)]} de todos los muestreos."""
    series: dict[str, list[tuple[int, float]]] = {}
    for path in sorted(stats_dir.glob("*.csv")):
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split(",")
            if len(parts) != 3:
                continue
            try:
                series.setdefault(parts[1], []).append((int(parts[0]), float(parts[2])))
            except ValueError:
                continue
    return series


def cpu_window(series, run):
    """CPU media de cada grupo en la fase sostenida de la corrida (None si no hay muestras)."""
    start = dt.datetime.fromisoformat(run["started_at"].replace("Z", "+00:00")).timestamp()
    t0, t1 = start + run["ramp_s"] + 3, start + run["ramp_s"] + run["hold_s"] - 1
    out: dict[str, float] = {}
    for name, samples in series.items():
        vals = [v for ts, v in samples if t0 <= ts <= t1]
        if vals:
            out[name] = statistics.mean(vals)
    if not out:
        return None

    def single(token):
        vals = [v for n, v in out.items() if token in n]
        return statistics.mean(vals) if vals else None

    return {
        "cpu_waf": single("-waf-"),
        "cpu_gateway": _by_prefix(out, "gateway-", run["replicas_gateway"]),
        "cpu_identity": _by_prefix(out, "identity-", run["replicas_identity"]),
        "cpu_postgres": single("-postgres-1"),
    }


def _by_prefix(out, prefix, active):
    """Media de las `active` réplicas activas del grupo (las demás están fuera de rotación)."""
    names = [f"-{prefix}{i}-1" for i in range(1, active + 1)]
    vals = [v for n, v in out.items() if any(n.endswith(s) for s in names)]
    return statistics.mean(vals) if vals else None


def summarize(points, series):
    rows = []
    for (entry, gw, idn, vus), runs in sorted(points.items()):
        tps = [r["sustain"]["throughput_rps"] for r in runs]
        row = {
            "entry": entry,
            "gateway": gw,
            "identity": idn,
            "vus": vus,
            "reps": len(runs),
            "rps": med(tps),
            "ok_rps": med([r["sustain"]["ok_rps"] for r in runs]),
            "ok_rps_min": min(r["sustain"]["ok_rps"] for r in runs),
            "ok_rps_max": max(r["sustain"]["ok_rps"] for r in runs),
            "p50_ms": med([r["sustain"]["latency_ms"]["p50"] for r in runs]),
            "p95_ms": med([r["sustain"]["latency_ms"]["p95"] for r in runs]),
            "p99_ms": med([r["sustain"]["latency_ms"]["p99"] for r in runs]),
            "error_pct": 100 * med([r["sustain"]["error_rate"] for r in runs]),
        }
        cpus = [c for c in (cpu_window(series, r) for r in runs) if c]
        for key in ("cpu_waf", "cpu_gateway", "cpu_identity", "cpu_postgres"):
            vals = [c[key] for c in cpus if c.get(key) is not None]
            row[key] = med(vals) if vals else None
        rows.append(row)
    return rows


def add_speedup(rows):
    base = {(r["entry"], r["vus"]): r["ok_rps"] for r in rows if (r["gateway"], r["identity"]) == (1, 1)}
    for r in rows:
        b = base.get((r["entry"], r["vus"]))
        r["speedup"] = r["ok_rps"] / b if b else None


def knee(config_rows, gain):
    rows = sorted(config_rows, key=lambda r: r["vus"])
    last = rows[0]["vus"]
    for prev, cur in zip(rows, rows[1:]):
        if prev["ok_rps"] and cur["ok_rps"] / prev["ok_rps"] - 1 >= gain:
            last = cur["vus"]
        else:
            break
    return last


def fmt(x, nd=1):
    return "—" if x is None else f"{x:,.{nd}f}".replace(",", " ").replace(".", ",")


def write_outputs(rows, out_dir: Path, gain: float):
    cols = ["entry", "gateway", "identity", "vus", "reps", "rps", "ok_rps", "ok_rps_min", "ok_rps_max", "p50_ms", "p95_ms", "p99_ms", "error_pct", "speedup", "cpu_waf", "cpu_gateway", "cpu_identity", "cpu_postgres"]
    with (out_dir / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c) for c in cols})

    lines = []
    entries = sorted({r["entry"] for r in rows})
    for entry in entries:
        erows = [r for r in rows if r["entry"] == entry]
        label = {"waf": "por el WAF (camino real: WAF → lb-gateway → Gateway → lb-identity → Identity)", "lb-gateway": "directo a lb-gateway con el certificado del WAF (sin WAF)"}.get(entry, entry)
        lines.append(f"## Entrada {label}\n")
        configs = sorted({(r["gateway"], r["identity"]) for r in erows})
        for gw, idn in configs:
            sub = sorted((r for r in erows if (r["gateway"], r["identity"]) == (gw, idn)), key=lambda r: r["vus"])
            lines.append(f"### Gateway ×{gw} · Identity ×{idn}\n")
            lines.append("| VUs | reps | req/s útiles (mín–máx) | p50 | p95 | p99 | errores | speedup | CPU WAF | CPU Gateway/réplica | CPU Identity/réplica | CPU PostgreSQL |")
            lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
            for r in sub:
                rng = f"{fmt(r['ok_rps'], 0)} ({fmt(r['ok_rps_min'], 0)}–{fmt(r['ok_rps_max'], 0)})" if r["reps"] > 1 else fmt(r["ok_rps"], 0)
                sp = f"×{fmt(r['speedup'], 2)}" if r["speedup"] else "—"
                cpu = lambda k: (fmt(r[k], 0) + " %") if r[k] is not None else "—"
                lines.append(f"| {r['vus']} | {r['reps']} | {rng} | {fmt(r['p50_ms'], 0)} ms | {fmt(r['p95_ms'], 0)} ms | {fmt(r['p99_ms'], 0)} ms | {fmt(r['error_pct'])} % | {sp} | {cpu('cpu_waf')} | {cpu('cpu_gateway')} | {cpu('cpu_identity')} | {cpu('cpu_postgres')} |")
            lines.append("")

        lines.append(f"### Resumen ({entry})\n")
        lines.append(f"| Gateway | Identity | pico req/s útiles | VUs del pico | knee (aumento ≥ {int(gain*100)} %) | primer nivel con error > 1 % |")
        lines.append("|---:|---:|---:|---:|---:|---:|")
        peaks = []
        for gw, idn in configs:
            sub = [r for r in erows if (r["gateway"], r["identity"]) == (gw, idn)]
            peak = max(sub, key=lambda r: r["ok_rps"])
            bad = [r["vus"] for r in sorted(sub, key=lambda r: r["vus"]) if r["error_pct"] > 1]
            peaks.append((gw, idn, peak["ok_rps"]))
            lines.append(f"| ×{gw} | ×{idn} | {fmt(peak['ok_rps'], 0)} | {peak['vus']} | {knee(sub, gain)} | {bad[0] if bad else 'ninguno'} |")
        base = next((p for g, i, p in peaks if (g, i) == (1, 1)), None)
        if base:
            lines.append("")
            lines.append("Pico respecto a 1:1: " + ", ".join(f"{g}:{i} ×{fmt(p / base, 2)}" for g, i, p in peaks) + ".")
        lines.append("")

    text = "\n".join(lines) + "\n"
    (out_dir / "summary.md").write_text(text, encoding="utf-8")
    print(text)

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        for entry in entries:
            erows = [r for r in rows if r["entry"] == entry]
            fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
            for gw, idn in sorted({(r["gateway"], r["identity"]) for r in erows}):
                sub = sorted((r for r in erows if (r["gateway"], r["identity"]) == (gw, idn)), key=lambda r: r["vus"])
                label = f"Gateway ×{gw} / Identity ×{idn}"
                xs = [r["vus"] for r in sub]
                axes[0].plot(xs, [r["ok_rps"] for r in sub], marker="o", label=label)
                axes[1].plot(xs, [r["p95_ms"] for r in sub], marker="o", label=label)
                axes[2].plot(xs, [r["error_pct"] for r in sub], marker="o", label=label)
            for ax, title in zip(axes, ["Throughput útil (req/s)", "Latencia p95 (ms)", "Errores (%)"]):
                ax.set_title(f"{title} · entrada {entry}")
                ax.set_xlabel("VUs")
                ax.grid(alpha=0.3)
            axes[1].set_yscale("log")
            axes[0].legend(fontsize=8)
            fig.tight_layout()
            fig.savefig(out_dir / f"curves-{entry}.png", dpi=130)
            print(f"Figura: {out_dir / f'curves-{entry}.png'}")
    except ImportError:
        print("(matplotlib no está instalado: no se generaron figuras)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="carpeta d1-load-balancer (contiene runs/ y stats/)")
    ap.add_argument("--gain", type=float, default=0.10)
    args = ap.parse_args()
    points = load_runs(args.dir / "runs")
    if not points:
        raise SystemExit(f"No hay corridas en {args.dir / 'runs'}")
    series = load_stats(args.dir / "stats") if (args.dir / "stats").is_dir() else {}
    rows = summarize(points, series)
    add_speedup(rows)
    write_outputs(rows, args.dir, args.gain)


if __name__ == "__main__":
    main()

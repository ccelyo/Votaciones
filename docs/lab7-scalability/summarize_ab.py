"""Laboratorio 7 – resume las salidas originales de Apache Bench.

Lee evidencias/ab/{A,B}-run*.txt (salida de ab) y los .meta asociados (errores
de Nginx y peticiones registradas por cada réplica), y genera:
  evidencias/ab/resumen.csv   una fila por corrida
  evidencias/ab/resumen.md    tabla por corrida y comparación por escenario
  grafica-ab.svg              throughput por corrida y latencias por escenario

Solo usa la biblioteca estándar. Uso: python summarize_ab.py
"""
import csv
import re
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
AB = HERE / "evidencias" / "ab"
SCEN = {"A": "A · 3 réplicas", "B": "B · 2 réplicas"}
COLOR = {"A": "#257de0", "B": "#f47230"}  # categóricos 1 y 2, validados


def num(pat, text, cast=float, default=None):
    m = re.search(pat, text, re.M)
    return cast(m.group(1)) if m else default


def parse(path):
    t = path.read_text(encoding="utf-8")
    meta = dict(l.split("=", 1) for l in path.with_suffix(".meta").read_text(
        encoding="utf-8").splitlines() if "=" in l and not l.startswith("nginx:"))
    return {
        "corrida": path.stem,
        "escenario": path.stem[0],
        "completadas": num(r"^Complete requests:\s+(\d+)", t, int),
        "fallidas": num(r"^Failed requests:\s+(\d+)", t, int),
        "no_2xx": num(r"^Non-2xx responses:\s+(\d+)", t, int, 0),
        "rps": num(r"^Requests per second:\s+([\d.]+)", t),
        "tpr_mean_ms": num(r"^Time per request:\s+([\d.]+) \[ms\] \(mean\)$", t),
        "tpr_all_ms": num(r"^Time per request:\s+([\d.]+) \[ms\] \(mean, across", t),
        "p50_ms": num(r"^\s+50%\s+(\d+)", t, int),
        "p95_ms": num(r"^\s+95%\s+(\d+)", t, int),
        "p99_ms": num(r"^\s+99%\s+(\d+)", t, int),
        "max_ms": num(r"^\s+100%\s+(\d+)", t, int),
        "tiempo_total_s": num(r"^Time taken for tests:\s+([\d.]+)", t),
        "nginx_errores": int(meta.get("nginx_errores", 0)),
        "backend_1": int(meta.get("backend_1", 0)),
        "backend_2": int(meta.get("backend_2", 0)),
        "backend_3": int(meta.get("backend_3", 0)),
    }


rows = [parse(p) for p in sorted(AB.glob("[AB]-run*.txt"))]
assert rows and all(r["completadas"] is not None for r in rows), "corrida incompleta"

with open(AB / "resumen.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

METRICS = [("rps", "Throughput (req/s)"), ("tpr_mean_ms", "Time per request, media (ms)"),
           ("p50_ms", "p50 (ms)"), ("p95_ms", "p95 (ms)"), ("p99_ms", "p99 (ms)"),
           ("max_ms", "Máximo (ms)"), ("tiempo_total_s", "Tiempo total (s)")]
by = {s: [r for r in rows if r["escenario"] == s] for s in SCEN}
mean = {s: {k: st.mean(r[k] for r in by[s]) for k, _ in METRICS} for s in SCEN}


def fmt(v):
    return f"{v:.2f}" if isinstance(v, float) else str(v)


md = ["| Corrida | Completadas | Fallidas | No 2xx | req/s | Time/req media (ms) | p50 | p95 | p99 | máx (ms) | Total (s) | Peticiones b1/b2/b3 | Errores Nginx |",
      "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|"]
for r in rows:
    md.append(f"| {r['corrida']} | {r['completadas']} | {r['fallidas']} | {r['no_2xx']} | {r['rps']:.2f} | "
              f"{r['tpr_mean_ms']:.2f} | {r['p50_ms']} | {r['p95_ms']} | {r['p99_ms']} | {r['max_ms']} | "
              f"{r['tiempo_total_s']:.3f} | {r['backend_1']}/{r['backend_2']}/{r['backend_3']} | {r['nginx_errores']} |")
md += ["", "| Métrica (media de 3 corridas; rango) | A · 3 réplicas | B · 2 réplicas | B vs A |", "|---|---:|---:|---:|"]
for k, label in METRICS:
    a, b = mean["A"][k], mean["B"][k]
    ra = f"{min(r[k] for r in by['A'])}–{max(r[k] for r in by['A'])}"
    rb = f"{min(r[k] for r in by['B'])}–{max(r[k] for r in by['B'])}"
    md.append(f"| {label} | {a:.2f} ({ra}) | {b:.2f} ({rb}) | {100 * (b - a) / a:+.1f} % |")
(AB / "resumen.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md))

# ---------- SVG: dos paneles con eje propio (sin doble eje) ----------
W, H, PAD_T, PAD_B, PAD_L = 760, 330, 78, 46, 46
PW = (W - 2 * PAD_L - 40) / 2
PH = H - PAD_T - PAD_B
INK, INK2, GRID, BASE = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
       f'font-family="system-ui, -apple-system, Segoe UI, sans-serif" role="img" '
       f'aria-label="Throughput y latencia de Apache Bench con 3 y 2 réplicas">',
       f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
       f'<text x="{PAD_L}" y="24" font-size="15" font-weight="600" fill="{INK}">Apache Bench, 300 peticiones, concurrencia 10, Round Robin</text>']
lx = PAD_L
for s in SCEN:  # leyenda
    out.append(f'<rect x="{lx}" y="38" width="12" height="12" rx="2" fill="{COLOR[s]}"/>'
               f'<text x="{lx + 18}" y="48" font-size="12" fill="{INK2}">{SCEN[s]}</text>')
    lx += 130


def panel(x0, title, ymax, step, unit, groups):
    """groups: [(etiqueta, [(escenario, valor, tooltip), ...]), ...]"""
    o = [f'<text x="{x0}" y="{PAD_T - 10}" font-size="12" font-weight="600" fill="{INK}">{title}</text>']
    y = lambda v: PAD_T + PH - PH * v / ymax
    v = 0
    while v <= ymax + 1e-9:
        o.append(f'<line x1="{x0}" x2="{x0 + PW}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID if v else BASE}" stroke-width="1"/>'
                 f'<text x="{x0 - 6}" y="{y(v) + 4:.1f}" font-size="10" fill="{INK2}" text-anchor="end">{v:g}</text>')
        v += step
    gw = PW / len(groups)
    for gi, (glabel, bars) in enumerate(groups):
        bw = min(26, (gw - 16) / len(bars) - 2)
        gx = x0 + gi * gw + (gw - len(bars) * (bw + 2)) / 2
        for bi, (s, val, tip) in enumerate(bars):
            bx, by_ = gx + bi * (bw + 2), y(val)
            h = PAD_T + PH - by_
            o.append(f'<g><title>{tip}</title>'
                     f'<path d="M{bx:.1f},{PAD_T + PH} V{by_ + 4:.1f} Q{bx:.1f},{by_:.1f} {bx + 4:.1f},{by_:.1f} '
                     f'H{bx + bw - 4:.1f} Q{bx + bw:.1f},{by_:.1f} {bx + bw:.1f},{by_ + 4:.1f} V{PAD_T + PH} Z" fill="{COLOR[s]}"/>'
                     f'<text x="{bx + bw / 2:.1f}" y="{by_ - 4:.1f}" font-size="9.5" fill="{INK2}" text-anchor="middle">{val:.0f}</text></g>')
        o.append(f'<text x="{x0 + gi * gw + gw / 2:.1f}" y="{PAD_T + PH + 16}" font-size="11" fill="{INK2}" text-anchor="middle">{glabel}</text>')
    o.append(f'<text x="{x0 + PW / 2:.1f}" y="{H - 8}" font-size="10" fill="{INK2}" text-anchor="middle">{unit}</text>')
    return o


thr = [(f"{s} · corridas 1–3", [(s, r["rps"], f'{r["corrida"]}: {r["rps"]:.2f} req/s') for r in by[s]]) for s in SCEN]
out += panel(PAD_L, "Throughput por corrida (req/s; más alto es mejor)", 60, 10, "requests per second", thr)
lat = [(lab, [(s, mean[s][k], f"{SCEN[s]}: {lab} medio {mean[s][k]:.1f} ms") for s in SCEN])
       for k, lab in (("tpr_mean_ms", "media"), ("p50_ms", "p50"), ("p95_ms", "p95"), ("p99_ms", "p99"))]
out += panel(PAD_L * 2 + PW + 40, "Latencia (ms, media de 3 corridas; más bajo es mejor)", 350, 50, "milisegundos", lat)
out.append("</svg>")
(HERE / "grafica-ab.svg").write_text("\n".join(out), encoding="utf-8")
print("\nSVG:", HERE / "grafica-ab.svg")

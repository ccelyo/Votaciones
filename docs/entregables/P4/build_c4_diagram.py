"""Genera el diagrama del escenario C4 (Circuit Breaker en el Gateway) del Prototipo 4.

Máquina de estados UML de un circuito (closed / open / half-open), la ubicación del
circuito en la cadena de una petición del Gateway y la configuración implementada.
Usa la tipografía, la paleta y el envoltorio HTML de las figuras de escenario de P3
(docs/entregables/P3/sec-*-p3.*). Refleja gateway/src/circuitBreaker.ts.

Uso (desde la raíz del repo):  python docs/entregables/P4/build_c4_diagram.py
Escribe docs/entregables/P4/conf-4-circuit-breaker-p4.svg y su .html.
"""

from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "conf-4-circuit-breaker-p4"
W, H = 1400, 980
FONT = "font-family=\"'Open Sans','Segoe UI',Arial,sans-serif\""
NAVY, GREY, GREEN, RED, BLUE, INK = "#1F3B70", "#808080", "#00A651", "#D32F2F", "#1A7FA8", "#222"


def t(x, y, s, size=12.5, fill=INK, anchor="middle", weight="400", style="") -> str:
    extra = f' font-style="{style}"' if style else ""
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}"{extra}>{escape(s, quote=False)}</text>')


def lines(x, y, rows, size=12, fill=INK, anchor="start", step=17, weight="400") -> str:
    return "".join(t(x, y + k * step, r, size=size, fill=fill, anchor=anchor, weight=weight) for k, r in enumerate(rows))


def state(x, y, w, h, name, color, rows) -> str:
    """Estado UML: rectángulo redondeado con nombre y compartimento de actividades internas."""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="#fff" stroke="{color}" stroke-width="3"/>'
            + t(x + w / 2, y + 27, name, size=17, fill=color, weight="600")
            + f'<line x1="{x}" y1="{y + 40}" x2="{x + w}" y2="{y + 40}" stroke="{color}" stroke-width="1.5"/>'
            + lines(x + 14, y + 62, rows, size=12))


def arrow(d, color="#444", width=2) -> str:
    mid = {"#444": "a444", RED: "aD32F2F", GREEN: "a00A651", BLUE: "a1A7FA8"}[color]
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" marker-end="url(#{mid})"/>'


def label(x, y, rows, color="#444", anchor="middle", size=12) -> str:
    """Etiqueta de transición UML: evento [guarda] / acción (una línea por parte)."""
    return lines(x, y, rows, size=size, fill=color, anchor=anchor, step=16)


def box(x, y, w, h, title, rows, step=17) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fafafa" stroke="#ddd" stroke-width="1.5"/>'
            + t(x + 14, y + 24, title, size=13.5, fill=NAVY, anchor="start", weight="600")
            + lines(x + 14, y + 46, rows, size=11.5, step=step))


def markers() -> str:
    out = []
    for c in ("444", "D32F2F", "00A651", "1A7FA8", "1F3B70"):
        out.append(f'<marker id="a{c}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
                   f'orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#{c}"/></marker>')
    return "<defs>" + "".join(out) + "</defs>"


def state_machine() -> str:
    cx, ox, hx = 150, 640, 395          # x de closed, open y half-open
    sy, hy, sw, sh = 245, 545, 270, 132  # y de closed/open, y de half-open, tamaño
    s = t(40, 92, "Máquina de estados de un circuito (uno por servicio lógico y por réplica del Gateway)",
          size=15, fill=NAVY, anchor="start", weight="600")
    # Estado inicial.
    s += f'<circle cx="80" cy="{sy + 66}" r="10" fill="#111"/>' + arrow(f"M90,{sy + 66} L{cx - 2},{sy + 66}")
    s += state(cx, sy, sw, sh, "closed", GREEN,
               ["Deja pasar las peticiones al servicio.", "Cuenta fallas consecutivas.", "entry / fallas := 0"])
    s += state(ox, sy, sw, sh, "open", RED,
               ["No contacta al servicio.", "entry / abierto_desde := ahora", "Responde 503 + Retry-After."])
    s += state(hx, hy, sw, sh, "half-open", BLUE,
               ["Deja salir UNA petición de prueba", "(sin reintentos); las demás reciben", "503 mientras la prueba está en curso."])

    # closed -> open
    s += arrow(f"M{cx + sw},{sy + 40} L{ox - 2},{sy + 40}", RED, 2.2)
    s += label((cx + sw + ox) / 2, sy + 2, ["falla [fallas + 1 = 5]", "/ abrir por 10 s"], RED)
    # Bucle de closed (arriba).
    s += arrow(f"M{cx + 70},{sy} C{cx + 70},{sy - 70} {cx + 200},{sy - 70} {cx + 200},{sy + 1}", GREEN)
    s += label(cx + 135, sy - 128, ["respuesta < 500 / fallas := 0",
                                    "falla [fallas + 1 < 5] / fallas++",
                                    "500 u otro 5xx / sin cambio"], GREEN, size=11.5)
    # Bucle de open (arriba).
    s += arrow(f"M{ox + 70},{sy} C{ox + 70},{sy - 70} {ox + 200},{sy - 70} {ox + 200},{sy + 1}", RED)
    s += label(ox + 135, sy - 112, ["petición [no pasaron 10 s]", "/ 503 rápido, attempts = 0"], RED, size=11.5)
    # open -> half-open
    s += arrow(f"M{ox + 120},{sy + sh} L{hx + sw - 40},{hy - 2}", BLUE, 2.2)
    s += label(ox + 50, sy + sh + 60, ["petición [pasaron 10 s]", "/ esa petición es la prueba"], BLUE, anchor="end", size=11.5)
    # half-open -> open
    s += arrow(f"M{hx + sw},{hy + 40} C{ox + 260},{hy + 40} {ox + sw - 30},{sy + sh + 60} {ox + sw - 40},{sy + sh + 2}", RED)
    s += label(ox + 175, hy + 70, ["la prueba falla", "/ reabrir otros 10 s"], RED, anchor="start", size=11.5)
    # half-open -> closed
    s += arrow(f"M{hx + 40},{hy} L{cx + 140},{sy + sh + 2}", GREEN, 2.2)
    s += label(cx - 5, sy + sh + 52, ["la prueba recibe respuesta", "(< 500, o 500 y otros 5xx)", "/ fallas := 0"], GREEN, anchor="start", size=11.5)
    # Bucle de half-open (abajo).
    s += arrow(f"M{hx + 70},{hy + sh} C{hx + 70},{hy + sh + 64} {hx + 200},{hy + sh + 64} {hx + 200},{hy + sh - 1}", BLUE)
    s += label(hx + 135, hy + sh + 82, ["petición [prueba en curso] / 503 rápido"], BLUE, size=11.5)
    # Nota de concurrencia.
    s += t(40, 812, "Cada transición incrementa la generación del circuito: el resultado de una petición emitida en una "
           "generación anterior se ignora.", size=11.5, fill="#555", anchor="start", style="italic")
    return s


def side_notes() -> str:
    x, w = 990, 380
    s = box(x, 70, w, 168, "Qué cuenta como falla", [
        "Falla: error de red, timeout, 502, 503 o 504,",
        "contada una vez por petición lógica (tras reintentos).",
        "Éxito: cualquier respuesta < 500, incluidas",
        "400, 401, 403, 404 y 409 del servicio.",
        "Neutral: 500 y otros 5xx (fallo de lógica, no de",
        "disponibilidad): no suma ni reinicia el contador.",
    ])
    s += box(x, 252, w, 186, "Configuración implementada", [
        "GATEWAY_CIRCUIT_BREAKER=on (off = comportamiento P3)",
        "Umbral: 5 fallas consecutivas",
        "Periodo abierto: 10 s",
        "GET: timeout de 3 s por intento (incluye el cuerpo),",
        "2 reintentos con backoff exponencial (100 ms) + jitter",
        "Escrituras: un solo intento, timeout global",
        "Sin reintento si el circuito cambió o hay Retry-After",
    ])
    s += box(x, 452, w, 132, "Estado", [
        "En memoria de cada réplica (gateway-1..3).",
        "Un circuito por servicio lógico: auth, identity,",
        "election, ballot, tally, analytics, notifications,",
        "interop. Una falla de analytics no afecta a los demás.",
    ])
    s += box(x, 598, w, 116, "Registro (sin tokens ni credenciales)", [
        "circuit state changed: servicio, from, to, motivo",
        "upstream retry: intento, motivo",
        "Acceso: forwarded, attempts, circuit, status, ms",
    ])
    return s


def pipeline() -> str:
    """Posición del circuito en la cadena de una petición del Gateway (numeración de sec-2-reverse-proxy-p3)."""
    y, h, bw, gap, x0 = 862, 48, 190, 32, 40
    steps = [("1 · Catálogo", "404 / 405"), ("2 · JWT RS256", "401"), ("3 · Sesión vigente", "401 / 503"),
             ("4 · Rol por ruta", "403"), ("Circuit Breaker (nuevo)", "503 rápido + Retry-After"),
             ("5 · Reenvío mTLS", "al servicio destino")]
    s = t(x0, y - 16, "Posición del circuito en la cadena de una petición del Gateway (pasos de P3, escenario 2)",
          size=15, fill=NAVY, anchor="start", weight="600")
    for k, (name, out) in enumerate(steps):
        bx = x0 + k * (bw + gap)
        cb = name.startswith("Circuit")
        stroke, fill = (NAVY, "#EEF2FA") if cb else (GREY, "#fff")
        s += (f'<rect x="{bx}" y="{y}" width="{bw}" height="{h}" rx="4" fill="{fill}" stroke="{stroke}" '
              f'stroke-width="{2.5 if cb else 1.5}"/>')
        s += t(bx + bw / 2, y + 29, name, size=13, fill=NAVY if cb else INK, weight="600" if cb else "400")
        s += t(bx + bw / 2, y + h + 18, out, size=11.5, fill=RED if out[0].isdigit() else "#555")
        if k:
            s += arrow(f"M{bx - gap},{y + h / 2} L{bx - 1},{y + h / 2}", width=1.4)
    s += t(x0, y + h + 50, "Los 401 y 403 se deciden antes del circuito, así que el patrón no los altera. "
           "Con el circuito abierto, la petición termina en el paso nuevo y no sale hacia el servicio.",
           size=11.5, fill="#555", anchor="start", style="italic")
    return s


def build() -> str:
    title = t(W / 2, 40, "espivota · Escenario C4: Circuit Breaker en el API Gateway (Prototipo 4)", size=22, fill=NAVY, weight="600")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" {FONT}>'
            + markers() + f'<rect width="{W}" height="{H}" fill="#fff"/>' + title
            + state_machine() + side_notes() + pipeline() + "</svg>")


def main() -> None:
    svg = build()
    (HERE / f"{NAME}.svg").write_text(svg, encoding="utf-8")
    html = ('<!doctype html>\n<html lang="es"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1">\n<title>Escenario C4 · Circuit Breaker · Votaciones P4</title>\n'
            "<style>\nbody{margin:0;background:#f4f4f4;font-family:'Open Sans','Segoe UI',Arial,sans-serif;color:#222;line-height:1.5}\n"
            "main{max-width:1800px;margin:0 auto;padding:24px 16px}\n"
            ".card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;overflow-x:auto}\n"
            ".card svg{min-width:1200px;display:block;width:100%;height:auto}\n"
            "p{max-width:1200px;color:#444}\n</style></head><body><main>\n"
            f'<div class="card">{svg}</div>\n'
            "<p>Figura generada para el Prototipo 4 con <code>docs/entregables/P4/build_c4_diagram.py</code>. "
            "La documentación del escenario está en <code>docs/entregables/P4/escenario-c4-circuit-breaker-kevin.md</code>.</p>\n"
            "</main></body></html>\n")
    (HERE / f"{NAME}.html").write_text(html, encoding="utf-8")
    print("escrito", HERE / f"{NAME}.svg")


if __name__ == "__main__":
    main()

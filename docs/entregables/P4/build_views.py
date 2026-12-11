"""Genera las vistas del Prototipo 4 a partir de las del Prototipo 3.

Las vistas de P3 (docs/entregables/P3/*-p3.svg) son SVG de una sola línea. Este script
las copia y aplica SOLO los cambios que ya están implementados en el prototipo, para
que cada miembro del equipo pueda añadir los suyos (o regenerar) sin redibujar:

  - Réplicas con nombre propio: gateway-1..3 e identity-1..3 (#46).
  - Aviso de invalidación de sesiones entre réplicas del Gateway (gw-peer-net) (#46).
  - Interoperabilidad: interop-adapter + registro externo SOAP simulado (#47).

Uso (desde la raíz del repo):  python3 docs/entregables/P4/build_views.py
Escribe docs/entregables/P4/<vista>-p4.svg y su .html.
"""

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
P3 = HERE.parent / "P3"

TAG = re.compile(r"<[^>]+>(?:[^<]*</text>)?")
FONT = "font-family=\"'Open Sans','Segoe UI',Arial,sans-serif\""


# --- utilidades geométricas sobre SVG de una línea ---------------------------------

def _num(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


def _attr(tag: str, name: str) -> float | None:
    m = re.search(rf'\s{name}="(-?[0-9.]+)"', tag)
    return float(m.group(1)) if m else None


def _set(tag: str, name: str, value: float) -> str:
    return re.sub(rf'(\s{name}=")(-?[0-9.]+)(")', lambda m: f"{m.group(1)}{_num(value)}{m.group(3)}", tag, count=1)


def _shift_path(d: str, axis: int, thr: float, delta: float) -> str:
    """Desplaza las coordenadas (x si axis=0, y si axis=1) >= thr de un path M/L/A/z."""
    out, tokens = [], re.findall(r"[MLAZz]|-?[0-9.]+", d)
    i, cmd = 0, None
    while i < len(tokens):
        t = tokens[i]
        if t in "MLAZz":
            cmd = t
            out.append(t)
            i += 1
            continue
        n = 7 if cmd == "A" else 2
        group = [float(x) for x in tokens[i:i + n]]
        xy = group[-2:]
        if xy[axis] >= thr:
            xy[axis] += delta
        group[-2:] = xy
        out.append(" ".join(_num(v) for v in group))
        i += n
    return re.sub(r"\s+", " ", " ".join(out)).replace("M ", "M").replace("L ", "L").replace("A ", "A")


def shift(svg: str, axis: str, thr: float, delta: float, band: tuple[float, float] | None = None) -> str:
    """Mueve `delta` las coordenadas >= thr en el eje dado. Una caja o línea que cruza el
    umbral se estira. `band` limita el cambio a elementos cuyo y (o y1) está en el rango."""
    a = 0 if axis == "x" else 1

    def fix(tag: str) -> str:
        if band is not None:
            y = _attr(tag, "y") if _attr(tag, "y") is not None else _attr(tag, "y1")
            y = y if y is not None else _attr(tag, "cy")
            if y is None or not band[0] <= y <= band[1]:
                return tag
        if tag.startswith("<rect"):
            pos, size = ("x", "width") if a == 0 else ("y", "height")
            p, s = _attr(tag, pos), _attr(tag, size)
            if p is None or s is None:
                return tag
            p2, e2 = p + (delta if p >= thr else 0), p + s + (delta if p + s >= thr else 0)
            if p2 == p and e2 - p2 == s:
                return tag
            return _set(_set(tag, pos, p2), size, e2 - p2)
        if tag.startswith("<path"):
            return re.sub(r'd="([^"]+)"', lambda m: f'd="{_shift_path(m.group(1), a, thr, delta)}"', tag)
        names = {"<text": ["x"], "<circle": ["cx"], "<ellipse": ["cx"], "<line": ["x1", "x2"]}
        if a == 1:
            names = {"<text": ["y"], "<circle": ["cy"], "<ellipse": ["cy"], "<line": ["y1", "y2"]}
        for prefix, attrs in names.items():
            if tag.startswith(prefix):
                for n in attrs:
                    v = _attr(tag, n)
                    if v is not None and v >= thr:
                        tag = _set(tag, n, v + delta)
        return tag

    return TAG.sub(lambda m: fix(m.group(0)) if not m.group(0).startswith(("<svg", "</")) else m.group(0), svg)


def canvas(svg: str, width: float, height: float) -> str:
    svg = re.sub(r'viewBox="0 0 [0-9.]+ [0-9.]+"', f'viewBox="0 0 {_num(width)} {_num(height)}"', svg, count=1)
    svg = re.sub(r'(<svg[^>]*?)width="[0-9.]+" height="[0-9.]+"', rf'\g<1>width="{_num(width)}" height="{_num(height)}"', svg, count=1)
    # Fondo blanco: primer <rect> con el tamaño del lienzo.
    return re.sub(r'<rect width="[0-9.]+" height="[0-9.]+" fill="#fff"/>', f'<rect width="{_num(width)}" height="{_num(height)}" fill="#fff"/>', svg, count=1)


def replace(svg: str, old: str, new: str, count: int = 1) -> str:
    found = svg.count(old)
    if found != count:
        raise ValueError(f"se esperaban {count} apariciones y hay {found}: {old[:90]}")
    return svg.replace(old, new)


def before(svg: str, anchor: str, snippet: str) -> str:
    return replace(svg, anchor, snippet + anchor)


def append(svg: str, snippet: str) -> str:
    return svg.replace("</svg>", snippet + "</svg>")


def text(x, y, s, size=12.5, fill="#222", anchor="middle", weight="400", style="") -> str:
    extra = f' font-style="{style}"' if style else ""
    return (f'<text x="{_num(x)}" y="{_num(y)}" text-anchor="{anchor}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}"{extra}>{s}</text>')


def write(name: str, svg: str, title: str, caption: str) -> None:
    (HERE / f"{name}-p4.svg").write_text(svg, encoding="utf-8")
    html = P3.joinpath(f"{name}-p3.html").read_text(encoding="utf-8")
    start, end = html.index("<svg"), html.index("</svg>") + len("</svg>")
    head, tail = html[:start], html[end:]
    head = re.sub(r"<title>.*?</title>", f"<title>{title}</title>", head, count=1)
    head = head.replace("Prototipo 3", "Prototipo 4").replace("P3", "P4")
    tail = tail.replace("Prototipo 3", "Prototipo 4").replace("P3", "P4")
    html = head + svg + tail
    if caption:
        html = html.replace("</main>", f"<p>{caption}</p></main>", 1)
    (HERE / f"{name}-p4.html").write_text(html, encoding="utf-8")


# --- vista C&C --------------------------------------------------------------------

GREEN, PORT_ROLE = "#00A651", "#1F3B70"


def component(x, y, w, h, title, subtitle, dashed=False) -> str:
    dash = ' stroke-dasharray="8 5"' if dashed else ""
    ix = x + w - 24
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="#808080" stroke-width="3"{dash}/>'
            f'<rect x="{ix}" y="{y + 8}" width="14" height="26" fill="#fff" stroke="#808080" stroke-width="2.5"/>'
            f'<rect x="{ix - 6}" y="{y + 12}" width="14" height="7" fill="#fff" stroke="#808080" stroke-width="2.5"/>'
            f'<rect x="{ix - 6}" y="{y + 23}" width="14" height="7" fill="#fff" stroke="#808080" stroke-width="2.5"/>'
            + text(x + w / 2 - 10, y + 40, title, size=15) + text(x + w / 2 - 10, y + 59, subtitle, fill="#666"))


def port(x, y, role_dx=0, role_dy=0) -> str:
    return (f'<rect x="{_num(x - 6)}" y="{_num(y - 6)}" width="12" height="12" rx="2" fill="#111"/>'
            f'<circle cx="{_num(x + role_dx)}" cy="{_num(y + role_dy)}" r="3.8" fill="{PORT_ROLE}"/>')


def stack(x, y, w, h, n=2, step=8) -> str:
    """Contorno de instancias adicionales (réplicas) detrás de una caja."""
    return "".join(
        f'<rect x="{x + k * step}" y="{y - k * step}" width="{w}" height="{h}" fill="#fff" stroke="#808080" stroke-width="2"/>'
        for k in range(n, 0, -1)
    )


def cc_view() -> None:
    svg = (P3 / "cc-view-p3.svg").read_text(encoding="utf-8")
    W = 2000
    svg = canvas(svg, W, 1320)
    svg = replace(svg, ">espivota · Vista de componentes y conectores (Prototipo 3)<", ">espivota · Vista de componentes y conectores (Prototipo 4)<")
    svg = replace(svg, '<text x="820.0" y="40"', f'<text x="{W / 2}" y="40"')

    # Ensanchar WAF, Gateway, broker y notación hasta el nuevo borde derecho (x=1935).
    for top in (240, 570, 1050, 1165):
        svg = shift(svg, "x", 1550, 330, band=(top, top + 130 if top == 1165 else top + 79))
    for old in ('<text x="830.5" y="280.0"', '<text x="830.5" y="299.0"', '<text x="830.5" y="610.0"',
                '<text x="830.5" y="629.0"', '<text x="830.5" y="1090.0"', '<text x="830.5" y="1109.0"'):
        svg = replace(svg, old, old.replace("830.5", "997.5"))

    # Réplicas: Gateway (gateway-1..3) y el contenedor identity (Auth + Identity, identity-1..3).
    svg = before(svg, '<rect x="60" y="570" width="1875" height="80"', stack(60, 570, 1875, 80))
    svg = before(svg, '<rect x="60" y="730" width="160" height="80"', stack(60, 730, 160, 80, step=5))
    svg = before(svg, '<rect x="255" y="730" width="160" height="80"', stack(255, 730, 160, 80, step=5))
    svg = replace(svg, ">API Gateway · Reverse proxy de aplicación<", ">API Gateway · Reverse proxy de aplicación · 3 réplicas (gateway-1..3)<")
    svg = replace(svg, ">catálogo de rutas · JWT + sesión vigente en Identity · RBAC por rol · límite de tasa · respuestas saneadas<",
                  ">catálogo de rutas · JWT + sesión vigente en Identity · RBAC por rol · límite de tasa · respuestas saneadas · "
                  "aviso de invalidación de sesión entre réplicas (mTLS, gw-peer-net)<")
    svg = replace(svg, '<text x="345" y="720" text-anchor="start" font-size="11.5" fill="#008A43" font-weight="400">mTLS',
                  '<text x="296" y="720" text-anchor="start" font-size="11.5" fill="#008A43" font-weight="400">mTLS')
    svg = replace(svg, '<text x="138.0" y="789.0" text-anchor="middle" font-size="12.5" fill="#666" font-weight="400">Python<',
                  '<text x="138.0" y="789.0" text-anchor="middle" font-size="12.5" fill="#666" font-weight="400">Python · ×3<')
    svg = replace(svg, '<text x="333.0" y="789.0" text-anchor="middle" font-size="12.5" fill="#666" font-weight="400">Python<',
                  '<text x="333.0" y="789.0" text-anchor="middle" font-size="12.5" fill="#666" font-weight="400">Python · ×3<')

    # Interoperabilidad: Interop Adapter y registro externo (simulado).
    new_boxes = (component(1680, 730, 240, 80, "Interop Adapter", "Python · Adapter / ACL")
                 + component(1680, 880, 240, 90, "Registro externo", "SOAP 1.1 · simulado", dashed=True)
                 + text(1800, 990, "sistema externo (no controlado)", size=11.5, fill="#666", style="italic"))
    first_path = svg.index("<path")
    svg = svg[:first_path] + new_boxes + svg[first_path:]
    connectors = (
        f'<path d="M1800 650 L1800 730" fill="none" stroke="{GREEN}" stroke-width="4"/>'
        f'<path d="M1800 810 L1800 880" fill="none" stroke="{GREEN}" stroke-width="4"/>'
        f'<path d="M1720 730 L1720 668 L375 668 L375 730" fill="none" stroke="{GREEN}" stroke-width="4"/>'
        + text(1810, 720, "mTLS", size=11.5, fill="#008A43", anchor="start")
        + text(1810, 850, "SOAP/XML · mTLS", size=11.5, fill="#008A43", anchor="start")
        + text(1212, 685, "REST/JSON · mTLS", size=11.5, fill="#008A43")
        + text(1212, 699, "(token relay)", size=11.5, fill="#008A43")
    )
    first_port = svg.index('<rect x="254.0" y="154.0"')
    svg = svg[:first_port] + connectors + svg[first_port:]
    svg = before(svg, "</svg>", port(1800, 650, role_dy=11) + port(1800, 730, role_dy=-11)
                 + port(1800, 810, role_dy=11) + port(1800, 880, role_dy=-11)
                 + port(1720, 730, role_dy=-11) + port(375, 730, role_dy=-11))
    # Notación: los dos símbolos nuevos.
    svg = before(svg, "</svg>", stack(1440, 1240, 40, 22, step=4)
                 + '<rect x="1440" y="1240" width="40" height="22" fill="#fff" stroke="#808080" stroke-width="2"/>'
                 + text(1500, 1256, "Réplicas con nombre propio (gateway-N, identity-N)", anchor="start")
                 + '<rect x="1440" y="1268" width="40" height="22" fill="#fff" stroke="#808080" stroke-width="2" stroke-dasharray="6 4"/>'
                 + text(1500, 1284, "Sistema externo (simulado en la demo)", anchor="start"))
    write("cc-view", svg, "Vista de componentes y conectores · Votaciones P4", "")


# --- vista de despliegue --------------------------------------------------------

def _row_tags(svg: str, y0: float, y1: float) -> list[str]:
    """Etiquetas de una fila (por su y, y1, cy o el primer punto del path)."""
    out = []
    for tag in TAG.findall(svg):
        y = _attr(tag, "y")
        y = y if y is not None else _attr(tag, "y1")
        if y is None and tag.startswith("<path"):
            m = re.search(r'd="M-?[0-9.]+[ ,](-?[0-9.]+)', tag)
            y = float(m.group(1)) if m else None
        if y is not None and y0 <= y <= y1 and not tag.startswith(("<svg", "</")):
            out.append(tag)
    return out


def _copy_row(svg: str, y0: float, y1: float, dy: float, changes: list[tuple[str, str]]) -> str:
    snippet = shift("".join(_row_tags(svg, y0, y1)), "y", -1e9, dy)
    for old, new in changes:
        snippet = replace(snippet, old, new)
    return snippet


def deployment_view() -> None:
    svg = (P3 / "deployment-view-p3.svg").read_text(encoding="utf-8")
    ROW = 150
    # Filas nuevas después de Notifications (fila 1775-1925): todo lo de abajo baja 2 filas.
    notif = (1776, 1924)
    adapter = _copy_row(svg, *notif, ROW, [
        (">Notifications<", ">Interop Adapter<"), (">Node.js<", ">Python<"), (">(TypeScript)<", ">(FastAPI)<"),
        (">3000<", ">8000<"),
    ])
    registry = _copy_row(svg, *notif, 2 * ROW, [
        ('<text x="147" y="2150" text-anchor="middle" dominant-baseline="middle" font-size="17" fill="#222" font-weight="400">Notifications</text>',
         '<text x="147" y="2140.0" text-anchor="middle" dominant-baseline="middle" font-size="17" fill="#222" font-weight="400">Registro externo</text>'
         '<text x="147" y="2160.0" text-anchor="middle" dominant-baseline="middle" font-size="15" fill="#555" font-weight="400" font-style="italic">(simulado · SOAP)</text>'),
        ('<rect x="52" y="2112" width="178" height="76" fill="#fff" stroke="#222" stroke-width="2"/>',
         '<rect x="52" y="2112" width="178" height="76" fill="#fff" stroke="#222" stroke-width="2" stroke-dasharray="7 4"/>'),
        (">Node.js<", ">Python<"), (">(TypeScript)<", ">(SOAP 1.1)<"), (">3000<", ">8443<"),
    ])
    svg = shift(svg, "y", 1930, 2 * ROW)
    svg = canvas(svg, 1120, 3665 + 2 * ROW)
    last_row_end = svg.index('<line x1="300" y1="')  # inicio de la notación
    svg = svg[:last_row_end] + adapter + registry + svg[last_row_end:]

    # Réplicas: contenedores gateway-1..3 e identity-1..3.
    for y, label, mid in (("640.0", "gateway-1..3", "705.0"), ("837.5", "identity-1..3", "902.5")):
        svg = before(svg, f'<rect x="600" y="{y}" width="200" height="130" fill="#fff" stroke="#222" stroke-width="3"/>',
                     stack(600, float(y), 200, 130))
        mid_f = float(mid)
        svg = replace(svg, f'<text x="828" y="{mid}" text-anchor="start" dominant-baseline="middle" font-size="17" fill="#222" font-weight="400">Container</text>',
                      f'<text x="828" y="{_num(mid_f - 10)}" text-anchor="start" dominant-baseline="middle" font-size="17" fill="#222" font-weight="400">Container ×3</text>'
                      f'<text x="828" y="{_num(mid_f + 12)}" text-anchor="start" dominant-baseline="middle" font-size="14" fill="#555" font-weight="400">{label}</text>')
    svg = replace(svg, ">(×10 sidecars)<", ">(×16 sidecars)<")
    svg = replace(svg, "(23 redes, 21 internas)", "(27 redes, 25 internas)")
    write("deployment-view", svg, "Vista de despliegue · Votaciones P4", "")


# --- vista por capas -------------------------------------------------------------

def layered_view() -> None:
    svg = (P3 / "layered-view-p3.svg").read_text(encoding="utf-8")
    svg = replace(svg, 'viewBox="0 0 1700 1078"', 'viewBox="0 0 1900 1078"')
    svg = replace(svg, '<rect width="1700" height="1078" fill="#fff"/>', '<rect width="1900" height="1078" fill="#fff"/>')
    svg = replace(svg, '<text x="850.0" y="34.0"', '<text x="950" y="34.0"')
    svg = replace(svg, "(Prototipo 3)<", "(Prototipo 4)<")
    svg = shift(svg, "x", 1650, 200)                       # capas y notación más anchas
    svg = shift(svg, "x", 1590, 200, band=(388, 388))      # caja del Gateway

    # Réplicas.
    svg = replace(svg, 'y="408.0" font-size="11" font-weight="normal" text-anchor="start" fill="#666">Node.js · TypeScript<',
                  'y="408.0" font-size="11" font-weight="normal" text-anchor="start" fill="#666">Node.js · TypeScript · 3 réplicas (gateway-1..3)<')
    svg = replace(svg, ">mismo despliegue: identity/<", ">mismo despliegue: identity/ · 3 réplicas<")
    svg = append(svg, '<rect x="1199.8" y="450.0" width="250" height="22.0" rx="3" fill="#FFFDE7" stroke="#F9A825" stroke-width="1.3"/>'
                 + text(1206.8, 465, "Aviso de invalidación de sesión a réplicas", size=11, anchor="start"))

    # Interoperabilidad.
    adapter = ('<rect x="1656" y="558" width="140" height="104" rx="4" fill="#fff" stroke="#808080" stroke-width="2.5"/>'
               + text(1726, 580, "Interop Adapter", size=14, weight="600")
               + text(1726, 596, "Python · FastAPI", size=10.5, fill="#666")
               + text(1726, 620, "Importa el padrón", size=11, fill="#444")
               + text(1726, 635, "externo (ACL)", size=11, fill="#444"))
    registry = ('<rect x="1656" y="768" width="140" height="62" rx="4" fill="#fff" stroke="#808080" stroke-width="2" stroke-dasharray="7 4"/>'
                + text(1726, 792, "Registro externo", size=12.5, weight="600")
                + text(1726, 808, "SOAP 1.1 · simulado", size=9.5, fill="#666")
                + text(1726, 848, "sistema externo, fuera del", size=10.5, fill="#888", style="italic")
                + text(1726, 862, "despliegue en producción", size=10.5, fill="#888", style="italic"))
    arrows = ('<line x1="1726" y1="480" x2="1726" y2="556" stroke="#444" stroke-width="1.8" marker-end="url(#arr)"/>'
              '<line x1="1726" y1="662" x2="1726" y2="766" stroke="#444" stroke-width="1.6" marker-end="url(#arr)"/>'
              + text(1732, 740, "SOAP · mTLS", size=10, fill="#555", anchor="start")
              + '<path d="M1680,662 L1680,702 L520,702 L520,664" fill="none" stroke="#444" stroke-width="1.6" marker-end="url(#arr)"/>'
              + text(1100, 714, "REST · mTLS · token del administrador (token relay)", size=10, fill="#555"))
    notation = ('<rect x="1300" y="1036" width="46" height="16" rx="3" fill="#fff" stroke="#808080" stroke-width="1.6" stroke-dasharray="6 4"/>'
                + text(1358, 1048, "Sistema externo (simulado en la demo)", size=12, anchor="start"))
    svg = append(svg, adapter + registry + arrows + notation)
    write("layered-view", svg, "Vista por capas · Votaciones P4", "")


# --- vista de descomposición ------------------------------------------------------

CHIP = {"interfaz": ("#E3F2FD", "#1E88E5"), "dominio": ("#E8F5E9", "#00A651"),
        "cliente": ("#E0F7FA", "#00ACC1"), "soporte": ("#F5F5F5", "#9E9E9E"), "seguridad": ("#FFEBEE", "#E53935")}


def decomposition_view() -> None:
    svg = (P3 / "decomposition-view-p3.svg").read_text(encoding="utf-8")
    DY = 150
    svg = replace(svg, 'viewBox="0 0 1700 1554"', f'viewBox="0 0 1700 {1554 + DY}"')
    svg = replace(svg, '<rect width="1700" height="1554" fill="#fff"/>', f'<rect width="1700" height="{1554 + DY}" fill="#fff"/>')
    svg = replace(svg, "(Prototipo 3)<", "(Prototipo 4)<")
    svg = replace(svg, ">session.ts (sesión vigente)<", ">session.ts (+ aviso a réplicas)<")
    # Dentro del <g translate(0,136)>: el subsistema nuevo entra donde estaban los contratos (y=1074).
    svg = shift(svg, "y", 1070, DY)
    chips = [
        ("main.py (census-import)", "interfaz"), ("importer.py (caso de uso)", "dominio"),
        ("translator.py (ACL)", "dominio"), ("registry_client.py (SOAP)", "cliente"),
        ("identity_client.py (relay)", "cliente"), ("config.py", "soporte"),
        ("registry_mock/ (simulado)", "soporte"), ("contracts/ (WSDL, OpenAPI)", "soporte"),
    ]
    sub = ('<rect x="48" y="1074" width="1604" height="114" rx="5" fill="#F7F7F7" stroke="#B0B0B0" stroke-width="1.5" stroke-dasharray="8 5"/>'
           + text(62, 1094, "Subsistema de interoperabilidad (nuevo en P4)", size=13, weight="600", fill="#555", anchor="start")
           + '<rect x="62" y="1104" width="1576" height="78" rx="4" fill="#fff" stroke="#808080" stroke-width="2.5"/>'
           + text(72, 1124, "Interop Adapter", size=15, weight="600", anchor="start")
           + text(72, 1139, "interop-adapter/ · Python · FastAPI · httpx · defusedxml", size=11, fill="#666", anchor="start"))
    for k, (label, kind) in enumerate(chips):
        x = 72 + k * 195.3
        fill, stroke = CHIP[kind]
        sub += (f'<rect x="{x:.1f}" y="1144" width="189.2" height="24" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>'
                + text(x + 7, 1160, label, size=11.5, anchor="start"))
    svg = replace(svg, "</g>", sub + "</g>")
    write("decomposition-view", svg, "Vista de descomposición · Votaciones P4", "")


if __name__ == "__main__":
    cc_view()
    deployment_view()
    layered_view()
    decomposition_view()
    print("vistas escritas en", HERE)

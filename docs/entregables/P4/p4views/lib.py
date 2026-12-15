"""Primitivas SVG compartidas por las figuras del Prototipo 4.

Reproduce la notación de las figuras de P3 (docs/entregables/P3/*.svg): componente
UML con su icono, puertos cuadrados, roles circulares, conectores coloreados por
protocolo, cilindros para almacenes y caja de notación al pie.
"""

from html import escape
from pathlib import Path

FONT = "font-family=\"'Open Sans','Segoe UI',Arial,sans-serif\""
INK, GREY, NAVY = "#222", "#808080", "#1F3B70"
GREEN, PURPLE, ORANGE, BLUE = "#00A651", "#7B3FBF", "#F28C00", "#1F5FBF"
RED, TEAL, BROWN, MAGENTA = "#D32F2F", "#0E8C8C", "#8D5A2B", "#C2185B"
NEW = "#1A7FA8"   # resalta lo nuevo de P4

COLORS = {
    "https": GREEN, "http": GREEN, "grpc": PURPLE, "amqp": ORANGE, "db": BLUE,
    "discovery": TEAL, "repl": BROWN, "soap": MAGENTA, "cache": RED, "erlang": ORANGE,
    "plain": "#444", "deny": RED,
}


def t(x, y, s, size=13, fill=INK, anchor="middle", weight="400", style="") -> str:
    extra = f' font-style="{style}"' if style else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}"{extra}>{escape(str(s), quote=False)}</text>')


def lines(x, y, rows, size=12, fill=INK, anchor="start", step=17, weight="400", style="") -> str:
    return "".join(t(x, y + k * step, r, size=size, fill=fill, anchor=anchor, weight=weight, style=style)
                   for k, r in enumerate(rows))


def icon(x, y, color=GREY) -> str:
    """Icono de componente UML (esquina superior derecha de la caja)."""
    return (f'<rect x="{x}" y="{y}" width="14" height="24" fill="#fff" stroke="{color}" stroke-width="2"/>'
            f'<rect x="{x - 6}" y="{y + 4}" width="13" height="6" fill="#fff" stroke="{color}" stroke-width="2"/>'
            f'<rect x="{x - 6}" y="{y + 14}" width="13" height="6" fill="#fff" stroke="{color}" stroke-width="2"/>')


def comp(x, y, w, h, title, sub="", stroke=GREY, new=False, dashed=False, replicas=1, fill="#fff",
         title_size=15, sub_size=11.5, extra=None, title_top=False) -> str:
    """Componente UML. replicas>1 dibuja copias desplazadas detrás (réplicas)."""
    color = NEW if new else stroke
    dash = ' stroke-dasharray="8 5"' if dashed else ""
    out = ""
    for k in range(replicas - 1, 0, -1):
        out += (f'<rect x="{x + 7 * k}" y="{y - 7 * k}" width="{w}" height="{h}" fill="#fff" '
                f'stroke="{color}" stroke-width="2"{dash}/>')
    out += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{color}" stroke-width="3"{dash}/>'
    out += icon(x + w - 24, y + 8, color)
    rows = [title] + ([sub] if isinstance(sub, str) and sub else list(sub) if sub else [])
    cy = y + 26 if title_top else y + h / 2 - (len(rows) - 1) * 9 + 4
    out += t(x + w / 2 - 6, cy, rows[0], size=title_size, weight="600" if new else "400")
    for k, r in enumerate(rows[1:]):
        out += t(x + w / 2 - 6, cy + 18 + k * 15, r, size=sub_size, fill="#555")
    if extra:
        out += extra
    return out


def sub(x, y, w, h, label, color=NEW, size=11.5) -> str:
    """Subcomponente (caja interna de color)."""
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="{color}" stroke-width="1.6"/>'
            + t(x + w / 2, y + h / 2 + 4, label, size=size, fill=color))


def db(x, y, w, h, title, sub="", new=False, color=GREY, dashed=False) -> str:
    c = NEW if new else color
    ry = 10
    dash = ' stroke-dasharray="7 4"' if dashed else ""
    out = (f'<path d="M{x},{y + ry} L{x},{y + h - ry} A{w / 2},{ry} 0 0 0 {x + w},{y + h - ry} '
           f'L{x + w},{y + ry}" fill="#fff" stroke="{c}" stroke-width="2.6"{dash}/>'
           f'<ellipse cx="{x + w / 2}" cy="{y + ry}" rx="{w / 2}" ry="{ry}" fill="#fff" stroke="{c}" stroke-width="2.6"{dash}/>')
    out += t(x + w / 2, y + h / 2 + 6, title, size=12.5, weight="600" if new else "400")
    if sub:
        out += t(x + w / 2, y + h / 2 + 21, sub, size=10.5, fill="#555")
    return out


def port(x, y, s=11) -> str:
    return f'<rect x="{x - s / 2}" y="{y - s / 2}" width="{s}" height="{s}" fill="#111"/>'


def role(x, y, color) -> str:
    return f'<circle cx="{x}" cy="{y}" r="4.5" fill="{color}"/>'


def conn(points, kind="https", label="", lx=None, ly=None, dashed=False, ports=True, width=2.6,
         arrow=False, label_anchor="start", label_size=10.5, label_color=None) -> str:
    """Conector poligonal. ports=True dibuja puerto en el origen y rol en el destino."""
    color = COLORS.get(kind, kind)
    d = "M" + " L".join(f"{px},{py}" for px, py in points)
    dash = ' stroke-dasharray="7 5"' if dashed or kind in ("http", "discovery") else ""
    mk = f' marker-end="url(#m{color[1:]})"' if arrow else ""
    out = f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash}{mk}/>'
    if ports:
        out += port(*points[0]) + port(*points[-1]) if not arrow else port(*points[0])
    if label:
        if lx is None:
            (x0, y0), (x1, y1) = points[0], points[1]
            lx, ly = (x0 + x1) / 2 + 6, (y0 + y1) / 2 + 4
        out += t(lx, ly, label, size=label_size, fill=label_color or color, anchor=label_anchor)
    return out


def markers() -> str:
    out = []
    for c in set(list(COLORS.values()) + [NAVY, "#444", NEW]):
        out.append(f'<marker id="m{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                   f'markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>')
    return "<defs>" + "".join(out) + "</defs>"


def deny(x, y) -> str:
    return (f'<circle cx="{x}" cy="{y}" r="9" fill="#fff" stroke="{RED}" stroke-width="2.2"/>'
            f'<path d="M{x - 5},{y - 5} L{x + 5},{y + 5} M{x + 5},{y - 5} L{x - 5},{y + 5}" stroke="{RED}" stroke-width="2.2"/>')


def zone(x, y, w, h, label, color="#999", dashed=True, fill="none", size=12, label_color=None, anchor="start") -> str:
    dash = ' stroke-dasharray="8 5"' if dashed else ""
    tx = x + 12 if anchor == "start" else x + w / 2
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{color}" '
            f'stroke-width="1.8"{dash}/>' + t(tx, y + 18, label, size=size, fill=label_color or color,
                                               anchor=anchor, weight="600"))


def note(x, y, w, h, title, rows, step=16, size=11.5, title_color=NAVY) -> str:
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#fafafa" stroke="#ddd" stroke-width="1.5"/>'
            + t(x + 12, y + 22, title, size=13, fill=title_color, anchor="start", weight="600")
            + lines(x + 12, y + 42, rows, size=size, step=step))


def legend(x, y, w, items, footer="", cols=4, row_h=22) -> str:
    """items: lista de (tipo, texto). tipo: un kind de conector, 'comp', 'new', 'sub', 'port', 'deny', 'zone'."""
    rows = (len(items) + cols - 1) // cols
    h = 36 + rows * row_h + (22 if footer else 6)
    out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fafafa" stroke="#ddd" stroke-width="1.5"/>'
           + t(x + 14, y + 20, "Notación", size=12.5, anchor="start", weight="600"))
    cw = (w - 28) / cols
    for k, (kind, text) in enumerate(items):
        cx = x + 14 + (k % cols) * cw
        cy = y + 40 + (k // cols) * row_h
        if kind == "comp":
            out += f'<rect x="{cx}" y="{cy - 9}" width="26" height="16" fill="#fff" stroke="{GREY}" stroke-width="2"/>'
        elif kind == "new":
            out += f'<rect x="{cx}" y="{cy - 9}" width="26" height="16" fill="#fff" stroke="{NEW}" stroke-width="2.5"/>'
        elif kind == "replicas":
            out += (f'<rect x="{cx + 6}" y="{cy - 13}" width="22" height="14" fill="#fff" stroke="{GREY}" stroke-width="1.5"/>'
                    f'<rect x="{cx}" y="{cy - 8}" width="22" height="14" fill="#fff" stroke="{GREY}" stroke-width="2"/>')
        elif kind == "external":
            out += (f'<rect x="{cx}" y="{cy - 9}" width="26" height="16" fill="#fff" stroke="{GREY}" '
                    f'stroke-width="2" stroke-dasharray="5 3"/>')
        elif kind == "port":
            out += port(cx + 13, cy - 1)
        elif kind == "deny":
            out += deny(cx + 13, cy - 1)
        elif kind == "zone":
            out += f'<rect x="{cx}" y="{cy - 9}" width="26" height="16" rx="3" fill="none" stroke="#999" stroke-dasharray="5 3"/>'
        else:
            color = COLORS.get(kind, kind)
            dash = ' stroke-dasharray="6 4"' if kind in ("http", "discovery") or kind.endswith("-dash") else ""
            if kind.endswith("-dash"):
                color = COLORS[kind[:-5]]
            out += f'<line x1="{cx}" y1="{cy - 1}" x2="{cx + 34}" y2="{cy - 1}" stroke="{color}" stroke-width="2.6"{dash}/>'
        out += t(cx + 42, cy + 3, text, size=11, anchor="start")
    if footer:
        out += t(x + 14, y + h - 10, footer, size=10.5, fill="#666", anchor="start")
    return out


def svg(w, h, title, body) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" {FONT}>'
            + markers() + f'<rect width="{w}" height="{h}" fill="#fff"/>'
            + t(w / 2, 40, title, size=22, weight="600") + body + "</svg>")


def write(out_dir: Path, name: str, page_title: str, svg_text: str, caption: str) -> None:
    (out_dir / f"{name}.svg").write_text(svg_text, encoding="utf-8")
    html = ('<!doctype html>\n<html lang="es"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1">\n<title>{escape(page_title)}</title>\n'
            "<style>\nbody{margin:0;background:#f4f4f4;font-family:'Open Sans','Segoe UI',Arial,sans-serif;color:#222;line-height:1.5}\n"
            "main{max-width:1800px;margin:0 auto;padding:24px 16px}\n"
            ".card{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;overflow-x:auto}\n"
            ".card svg{min-width:1200px;display:block;width:100%;height:auto}\n"
            "p{max-width:1200px;color:#444}\n</style></head><body><main>\n"
            f'<div class="card">{svg_text}</div>\n<p>{escape(caption)}</p>\n</main></body></html>\n')
    (out_dir / f"{name}.html").write_text(html, encoding="utf-8")

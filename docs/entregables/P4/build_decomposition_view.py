"""Genera la vista de descomposición funcional del Prototipo 4.

Sigue el formato de la vista funcional de P3 (decomposition-functional-p3.svg):
raíz → módulos → funcionalidades, unidos por la relación «es parte de». No muestra
archivos ni carpetas: eso queda en las tablas de p4_2c.md.

Frente a P3 se agregan:
  - En Elecciones: importar el padrón desde el registro externo (interop-adapter/).

Uso (desde la raíz del repo):  python3 docs/entregables/P4/build_decomposition_view.py
Escribe docs/entregables/P4/decomposition-functional-p4.svg y su .html.
"""

from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (líneas del nombre del módulo, nuevo en P4, [(funcionalidad, nueva en P4)])
MODULES = [
    (["Autenticación y", "gestión de usuarios"], False, [
        ("Iniciar sesión", False), ("Verificar el código MFA", False),
        ("Cerrar sesión", False), ("Gestionar usuarios", False)]),
    (["Elecciones"], False, [
        ("Crear elecciones", False), ("Configurar opciones", False),
        ("Abrir y cerrar urnas", False), ("Gestionar el padrón", False),
        ("Importar el padrón externo", True)]),
    (["Votación"], False, [
        ("Validar la elegibilidad", False), ("Emitir la credencial anónima", False),
        ("Registrar el voto", False), ("Generar el comprobante", False)]),
    (["Escrutinio y", "resultados"], False, [
        ("Descifrar los votos", False), ("Contar los votos", False),
        ("Consolidar los resultados", False), ("Consultar los reportes", False)]),
]

ROOT = ("#EBDDC3", "#B59A6A")
MODULE = ("#D5DDEB", "#7F93B8")
NEW = "#00A651"
MARGIN, COL_W, GAP = 55, 300, 30
FUNC_X, FUNC_W, FUNC_H, FUNC_STEP, FUNC_Y0 = 40, 260, 44, 58, 258
W = 2 * MARGIN + len(MODULES) * COL_W + (len(MODULES) - 1) * GAP
ROWS = max(len(f) for _, _, f in MODULES)
LEGEND_Y = FUNC_Y0 + (ROWS - 1) * FUNC_STEP + FUNC_H + 30
H = LEGEND_Y + 70 + 20


def f(v: float) -> str:
    return f"{v:.1f}"


def text(x, y, s, size=14, weight="400", anchor="middle") -> str:
    return (f'<text x="{f(x)}" y="{f(y)}" text-anchor="{anchor}" dominant-baseline="middle" '
            f'font-size="{size}" fill="#222" font-weight="{weight}">{escape(s, quote=False)}</text>')


def rect(x, y, w, h, fill, stroke, sw=2.0, rx=8, dash=False) -> str:
    d = ' stroke-dasharray="6 4"' if dash else ""
    return (f'<rect x="{f(x)}" y="{f(y)}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>')


def line(x1, y1, x2, y2, sw=2.2) -> str:
    return f'<path d="M{f(x1)} {f(y1)} L{f(x2)} {f(y2)}" fill="none" stroke="#333" stroke-width="{sw}"/>'


def build_svg() -> str:
    cx = W / 2
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           "font-family=\"'Open Sans','Segoe UI',Arial,sans-serif\">",
           f'<rect width="{W}" height="{H}" fill="#fff"/>',
           text(cx, 34, "espivota · Vista de descomposición (Prototipo 4)", 22, "600"),
           rect(cx - 120, 62, 240, 56, *ROOT), text(cx, 90, "espivota", 18, "700"),
           line(cx, 118, cx, 146)]
    centers = [MARGIN + i * (COL_W + GAP) + COL_W / 2 for i in range(len(MODULES))]
    out.append(line(centers[0], 146, centers[-1], 146))
    for (name, new, funcs), mx in zip(MODULES, centers):
        x0 = mx - COL_W / 2
        out.append(line(mx, 146, mx, 174))
        out.append(rect(x0, 174, COL_W, 64, MODULE[0], NEW if new else MODULE[1], 2.4 if new else 2, dash=new))
        first = 206 - 9 * (len(name) - 1)
        out += [text(mx, first + 18 * k, s, 15, "700") for k, s in enumerate(name)]
        spine = x0 + 18
        for k, (label, fnew) in enumerate(funcs):
            y = FUNC_Y0 + k * FUNC_STEP
            out.append(rect(x0 + FUNC_X, y, FUNC_W, FUNC_H, "#fff", NEW if fnew else "#555", 1.6, dash=fnew))
            out.append(text(x0 + FUNC_X + FUNC_W / 2, y + FUNC_H / 2, label))
            out.append(line(spine, y + FUNC_H / 2, x0 + FUNC_X, y + FUNC_H / 2, 1.8))
        out.append(line(spine, 238, spine, FUNC_Y0 + (len(funcs) - 1) * FUNC_STEP + FUNC_H / 2))

    # Convención (como en P3, más la marca de lo nuevo en P4).
    lw = 900
    lx, ly = cx - lw / 2, LEGEND_Y
    out.append(rect(lx, ly, lw, 70, "#fff", "#333", 1.6, 14))
    out.append(text(lx + 20, ly + 20, "Convención", 13, "700", "start"))
    items = [("Raíz", ROOT, False), ("Módulo", MODULE, False), ("Funcionalidad", ("#fff", "#555"), False),
             ("Nuevo en P4", ("#fff", NEW), True)]
    x = lx + 20
    for label, (fill, stroke), dash in items:
        out.append(rect(x, ly + 36, 52, 20, fill, stroke, 1.6, 5, dash))
        out.append(text(x + 60, ly + 46, label, 13, anchor="start"))
        x += 60 + 8 * len(label) + 45
    out.append(line(x, ly + 54, x + 44, ly + 38, 2))
    out.append(text(x + 54, ly + 46, "Es parte de", 13, anchor="start"))
    out.append("</svg>")
    return "".join(out)


HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Descomposición funcional · Votaciones P4</title>
<style>
body{{margin:0;background:#f4f4f4;font-family:'Open Sans','Segoe UI',Arial,sans-serif;color:#222;line-height:1.5}}
main{{max-width:1800px;margin:0 auto;padding:24px 16px}}
.card{{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px;overflow-x:auto}}
.card svg{{min-width:1200px;display:block;width:100%;height:auto}}
p{{max-width:1200px;color:#444}}
</style></head><body><main>
<div class="card">{svg}</div>
<p>Figura generada para el Prototipo 4. La documentación de elementos, relaciones y funcionalidades está en <code>docs/entregables/p4/p4_2c.md</code>.</p>
</main>
</body>
</html>
"""

if __name__ == "__main__":
    svg = build_svg()
    (HERE / "decomposition-functional-p4.svg").write_text(svg, encoding="utf-8")
    (HERE / "decomposition-functional-p4.html").write_text(HTML.format(svg=svg), encoding="utf-8")
    print("vista escrita en", HERE)

"""Vista por capas del Prototipo 4 y capas internas de cada componente."""

from lib import BROWN, GREY, INK, MAGENTA, NEW, PURPLE, RED, TEAL, lines, svg, t

W, H = 1800, 1330
C_PRES, C_EDGE, C_COMM, C_LOGIC, C_DATA = "#1E88E5", "#E53935", "#F9A825", "#43A047", "#EF6C00"
FILL = {C_PRES: "#EAF3FC", C_EDGE: "#FDECEA", C_COMM: "#FFF8E1", C_LOGIC: "#EDF7EE", C_DATA: "#FFF3E0"}


def chips(x, y, w, items, color, cols=1, ch=22, gap=6, size=10.5):
    out = ""
    cw = (w - (cols - 1) * gap) / cols
    for k, it in enumerate(items):
        cx = x + (k % cols) * (cw + gap)
        cy = y + (k // cols) * (ch + gap)
        new = it.startswith("+")
        label = it[1:] if new else it
        out += (f'<rect x="{cx:.1f}" y="{cy}" width="{cw:.1f}" height="{ch}" rx="3" fill="#fff" '
                f'stroke="{NEW if new else color}" stroke-width="{2 if new else 1.3}"/>'
                + t(cx + cw / 2, cy + ch / 2 + 4, label, size=size, fill=NEW if new else INK, weight="600" if new else "400"))
    return out


def segment(x, y, w, h, title, tech, items, color, cols=1, new=False, replicas=1, dashed=False, size=10.5):
    out = ""
    for k in range(replicas - 1, 0, -1):
        out += f'<rect x="{x + 5 * k}" y="{y - 5 * k}" width="{w}" height="{h}" rx="4" fill="#fff" stroke="{GREY}" stroke-width="1.3"/>'
    dash = ' stroke-dasharray="6 4"' if dashed else ""
    out += (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#fff" stroke="{NEW if new else "#555"}" '
            f'stroke-width="{2.4 if new else 1.6}"{dash}/>')
    out += t(x + w / 2, y + 20, title, size=13, weight="600", fill=NEW if new else INK)
    if tech:
        out += t(x + w / 2, y + 36, tech, size=10.5, fill="#666")
    out += chips(x + 10, y + 46, w - 20, items, color, cols=cols, size=size)
    return out


def band(y, h, num, name, color):
    return (f'<rect x="200" y="{y}" width="1560" height="{h}" rx="6" fill="{FILL[color]}" stroke="{color}" stroke-width="2"/>'
            f'<rect x="200" y="{y}" width="130" height="{h}" rx="6" fill="{color}"/>'
            + t(265, y + h / 2 - 4, f"Layer {num}", size=13, fill="#fff", weight="600")
            + t(265, y + h / 2 + 14, name, size=12, fill="#fff", weight="600"))


def tier(y, h, name, rows):
    return (f'<rect x="30" y="{y}" width="150" height="{h}" rx="6" fill="#fff" stroke="#999" stroke-width="1.5" stroke-dasharray="6 4"/>'
            + t(105, y + h / 2 - 20, name, size=12.5, fill=NEW, weight="600")
            + lines(105, y + h / 2, rows, size=10.5, fill="#555", anchor="middle", step=14))


def db(x, y, w, h, title, sub, new=False):
    c = NEW if new else "#666"
    return (f'<path d="M{x},{y + 8} L{x},{y + h - 8} A{w / 2},8 0 0 0 {x + w},{y + h - 8} L{x + w},{y + 8}" fill="#fff" '
            f'stroke="{c}" stroke-width="{2.2 if new else 1.6}"/>'
            f'<ellipse cx="{x + w / 2}" cy="{y + 8}" rx="{w / 2}" ry="8" fill="#fff" stroke="{c}" stroke-width="{2.2 if new else 1.6}"/>'
            + t(x + w / 2, y + h / 2 + 4, title, size=12, weight="600", fill=NEW if new else INK)
            + t(x + w / 2, y + h / 2 + 19, sub, size=10, fill="#666"))


def arrow(points, color="#444", dashed=False, width=1.8, label="", lx=None, ly=None, anchor="start", lcolor=None):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    dash = ' stroke-dasharray="6 4"' if dashed else ""
    out = (f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash} '
           f'marker-end="url(#m{color[1:]})"/>')
    if label:
        out += t(lx, ly, label, size=10.5, fill=lcolor or ("#444" if color == "#444" else color), anchor=anchor)
    return out


def box(x, y, w, h, title, tech="", desc=(), new=False, replicas=1, inline_tech=False, size=14):
    out = ""
    for k in range(replicas - 1, 0, -1):
        out += (f'<rect x="{x + 6 * k}" y="{y - 6 * k}" width="{w}" height="{h}" rx="3" fill="#fff" '
                f'stroke="{NEW if new else "#666"}" stroke-width="1.4"/>')
    out += (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="3" fill="#fff" stroke="{NEW if new else "#666"}" '
            f'stroke-width="{2.4 if new else 1.8}"/>')
    color = NEW if new else INK
    if inline_tech:
        out += t(x + 12, y + 20, title, size=size, weight="600", fill=color, anchor="start")
        out += t(x + 12 + len(title) * size * 0.56 + 14, y + 20, tech, size=10.5, fill="#666", anchor="start")
        out += lines(x + 12, y + 44, list(desc), size=10.5, fill="#333", step=15)
    else:
        out += t(x + w / 2, y + 20, title, size=size, weight="600", fill=color)
        if tech:
            out += t(x + w / 2, y + 36, tech, size=10.5, fill="#666")
        out += lines(x + w / 2, y + 62, list(desc), size=10.5, fill="#333", anchor="middle", step=15)
    return out


def chip_row(x, y, items, color, size=10.5, h=20, gap=8):
    out = ""
    for it in items:
        new = it.startswith("+")
        label = it[1:] if new else it
        w = len(label) * size * 0.56 + 16
        out += (f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" fill="#fff" stroke="{NEW if new else color}" '
                f'stroke-width="{2 if new else 1.3}"/>'
                + t(x + 8, y + h / 2 + 4, label, size=size, fill=NEW if new else INK, anchor="start"))
        x += w + gap
    return out


def band(y, h, num, name, color):
    return (f'<rect x="30" y="{y}" width="1640" height="{h}" rx="6" fill="{FILL[color]}" stroke="{color}" stroke-width="2"/>'
            f'<rect x="30" y="{y}" width="170" height="{h}" rx="6" fill="{color}"/>'
            + t(115, y + h / 2 - 4, f"Capa {num}", size=13, fill="#fff", weight="600")
            + t(115, y + h / 2 + 15, name, size=14, fill="#fff", weight="600"))


def cyl(cx, y, w, title, sub_, new=False, h=56):
    x = cx - w / 2
    c = NEW if new else "#666"
    sw = 2.2 if new else 1.6
    return (f'<path d="M{x},{y + 7} L{x},{y + h - 7} A{w / 2},7 0 0 0 {x + w},{y + h - 7} L{x + w},{y + 7}" fill="#fff" '
            f'stroke="{c}" stroke-width="{sw}"/><ellipse cx="{cx}" cy="{y + 7}" rx="{w / 2}" ry="7" fill="#fff" '
            f'stroke="{c}" stroke-width="{sw}"/>' + t(cx, y + h / 2 + 4, title, size=12, weight="600", fill=NEW if new else INK)
            + t(cx, y + h / 2 + 18, sub_, size=9.5, fill="#666"))


def build() -> str:
    W, H = 1700, 1240
    b = ""
    # Capa 5 · Presentación
    b += band(64, 150, 5, "Presentación", C_PRES)
    b += box(222, 78, 700, 122, "Web SSR · Cliente navegador", "Next.js · TypeScript (en el navegador)",
             ["UI hidratada para votantes y administradores.", "Ciega el token y cifra el voto antes de enviarlo.", "",
              "Solo conoce la URL pública del WAF (:3000)."], inline_tech=True)
    b += box(945, 78, 330, 122, "App móvil", "", ["Flutter · Dart", "", "Login, urnas abiertas, voto y recibo.",
                                                  "Ciega el token y cifra el voto."], inline_tech=True)
    b += box(1297, 78, 363, 122, "CLI administración", "", ["Java · picocli", "", "Usuarios, padrón, urnas y resultados.",
                                                           "Solo rutas /api/... a través del WAF."], inline_tech=True)
    # Capa 4 · Borde
    b += band(248, 92, 4, "Borde", C_EDGE)
    b += (f'<rect x="222" y="262" width="1438" height="66" rx="3" fill="#fff" stroke="#666" stroke-width="1.8"/>'
          + t(236, 282, "WAF · reverse proxy de borde", size=14, weight="600", anchor="start")
          + t(450, 282, "nginx + ModSecurity v3 · OWASP CRS 4.25", size=10.5, fill="#666", anchor="start"))
    b += chip_row(236, 296, ["Única entrada publicada (:3000 web · :8088 API)", "Terminación TLS", "Inspección CRS → 403",
                             "Audit log JSON", "Sobrescribe X-Forwarded-For", "Errores propios en JSON",
                             "+Entrega la API a lb-gateway"], C_EDGE)
    # Capa 3 · Comunicación
    b += band(374, 270, 3, "Comunicación", C_COMM)
    b += box(222, 388, 300, 104, "Web SSR · Servidor SSR", "", ["Next.js · TypeScript", "", "Renderiza páginas y hace de BFF:",
                                                               "reenvía /api/* al Gateway."], inline_tech=True)
    b += box(560, 388, 340, 104, "lb-gateway", "", ["nginx L4 (stream) · least_conn", "",
                                                    "Reparte el TCP entre gateway-1..3; no abre el TLS.",
                                                    "Solo usa las réplicas que Consul ve sanas."], new=True, inline_tech=True)
    b += box(1330, 388, 330, 104, "Consul · registro de servicios", "", ["un servidor · API HTTPS 8501 (mTLS)", "",
                                                                         "Registro y health check de las réplicas",
                                                                         "de Gateway e Identity."], new=True, inline_tech=True)
    b += arrow([(522, 440), (560, 440)])
    b += arrow([(1330, 430), (900, 430)], color=TEAL, dashed=True, label="réplicas sanas", lx=1115, ly=422, anchor="middle")
    b += box(222, 520, 250, 104, "lb-identity", "", ["nginx L4 · least_conn", "", "Reparte entre identity-1..3;",
                                                     "upstream escrito por Consul."], new=True, inline_tech=True)
    b += (f'<path d="M1480,492 L1480,506 L346,506 L346,520" fill="none" stroke="{TEAL}" stroke-width="1.8" '
          f'stroke-dasharray="6 4" marker-end="url(#m{TEAL[1:]})"/>')
    b += box(520, 528, 1140, 98, "API Gateway ×3 · reverse proxy de aplicación", "Node.js · TypeScript", (), new=True,
             replicas=3, inline_tech=True)
    b += chip_row(534, 560, ["Catálogo de rutas (allowlist)", "Validación JWT RS256 (JWKS)", "Sesión vigente en Identity",
                             "Rol por ruta", "+Límite de tasa en Redis", "+Cache-aside (Redis)"], C_COMM)
    b += chip_row(534, 590, ["+Circuit breaker por servicio", "+Invalidación por eventos", "+Aviso de logout entre réplicas",
                             "Ruta anónima /api/ballots", "+Ruta /api/interop", "Respuestas saneadas"], C_COMM)
    b += arrow([(730, 492), (730, 522)])
    b += arrow([(520, 578), (472, 578)])
    # Capa 2 · Lógica de negocio
    b += band(678, 210, 2, "Lógica de negocio", C_LOGIC)
    svc = [("Auth ×3", "Python · FastAPI", ["Usuarios, roles,", "login MFA y JWT"], True, 3),
           ("Identity ×3", "Python · FastAPI", ["Padrón, elegibilidad", "y credencial anónima"], True, 3),
           ("Blind Signature", "Python · FastAPI", ["Firma ciega RSA", "(RFC 9474)"], False, 1),
           ("Interop Adapter", "Python · FastAPI", ["Padrón del registro", "SOAP → REST (ACL)"], True, 1),
           ("Election", "Python · FastAPI", ["Urnas, opciones,", "reglas y llaves"], False, 1),
           ("Ballot", "Go", ["Voto anónimo, token", "gastado y recibo"], False, 1),
           ("Tally", "Go", ["Descifra y cuenta", "la urna cerrada"], False, 1),
           ("Analytics", "Rust · axum", ["Participación y", "resultados"], False, 1),
           ("Notifications", "Node.js · TypeScript", ["Registro de", "notificaciones"], False, 1)]
    xs = [222 + k * 160 for k in range(9)]
    cx = [x + 74 for x in xs]
    b += (f'<rect x="214" y="704" width="324" height="166" rx="4" fill="none" stroke="#888" stroke-dasharray="5 3"/>'
          + t(220, 698, "mismo despliegue: identity-1..3", size=10, fill="#555", anchor="start", style="italic"))
    for (title, tech, desc, new, rep), x in zip(svc, xs):
        b += box(x, 724, 148, 112, title, tech, desc, new=new, replicas=rep, size=13.5)
    # Capa 3 → capa 2
    b += arrow([(296, 624), (296, 718)])
    b += arrow([(452, 624), (452, 718)], label="", lx=0, ly=0)
    for c in (cx[3], cx[5], cx[6], cx[7], cx[8]):
        b += arrow([(c, 626), (c, 718)])
    b += arrow([(cx[4], 626), (cx[4], 718)], color="#999", dashed=True, label="sin ruta", lx=cx[4] + 6, ly=660,
               lcolor="#777")
    # usos dentro de la capa 2
    b += arrow([(530, 826), (541, 826)]) + t(545, 850, "HTTP", size=10, fill="#444", anchor="start")
    b += arrow([(1182, 790), (1171, 790)]) + t(1176, 850, "mTLS", size=10, fill="#444")
    b += (f'<path d="M{cx[3] - 40},836 L{cx[3] - 40},874 L500,874 L500,838" fill="none" stroke="{MAGENTA}" '
          f'stroke-width="1.8" marker-end="url(#m{MAGENTA[1:]})"/>' + t(640, 869, "REST · mTLS (token del admin)", size=10,
                                                                         fill=MAGENTA))
    b += (f'<path d="M470,836 L470,858 L1076,858 L1076,842" fill="none" stroke="#444" stroke-width="1.8" '
          f'marker-end="url(#m444)"/>' + t(760, 852, "gRPC · mTLS (administración de urnas)", size=10, fill="#444"))
    # Capa 1 · Datos y mensajería
    b += band(922, 230, 1, "Datos y mensajería", C_DATA)
    dbs = [(258, "Auth DB", "primario", False), (336, "Auth DB", "réplica", True), (416, "Census", "primario", False),
           (494, "Census", "réplica", True), (cx[2], "Claves RSA", "volumen", False), (cx[4], "Elections", "PostgreSQL", False),
           (cx[5], "Votes", "MongoDB (rs0)", False), (cx[7], "Results", "MongoDB", False), (cx[8], "Notif. record", "MongoDB", False)]
    for c, title, sub_, new in dbs:
        b += cyl(c, 940, 74 if c < 520 else 112, title, sub_, new=new)
    b += arrow([(258, 836), (258, 934)])
    b += arrow([(416, 836), (416, 934)])
    b += t(297, 1020, "WAL", size=9.5, fill=BROWN) + t(455, 1020, "WAL", size=9.5, fill=BROWN)
    b += arrow([(258, 998), (258, 1006), (336, 1006), (336, 998)], color=BROWN, width=1.6)
    b += arrow([(416, 998), (416, 1006), (494, 1006), (494, 998)], color=BROWN, width=1.6)
    for k in (2, 4, 5, 7, 8):
        b += arrow([(cx[k], 836), (cx[k], 934)])
    b += (f'<rect x="{cx[3] - 50}" y="944" width="100" height="48" rx="3" fill="none" stroke="#aaa" stroke-dasharray="4 3"/>'
          + lines(cx[3], 964, ["sin almacén", "propio"], size=10, fill="#888", anchor="middle", step=13, style="italic"))
    b += (f'<rect x="{cx[6] - 50}" y="944" width="100" height="48" rx="3" fill="none" stroke="#aaa" stroke-dasharray="4 3"/>'
          + lines(cx[6], 964, ["sin almacén", "propio"], size=10, fill="#888", anchor="middle", step=13, style="italic"))
    # Broker y Redis
    b += (f'<rect x="600" y="1062" width="900" height="74" rx="3" fill="#F3E5F5" stroke="{NEW}" stroke-width="2.4"/>'
          + t(1050, 1084, "Message Broker · clúster RabbitMQ (rabbitmq-1..3)", size=14, weight="600", fill=PURPLE)
          + t(1050, 1102, "election.events · votes.events · tally.events · identity.events (exchanges topic duraderos)", size=10.5,
              fill=PURPLE)
          + t(1050, 1120, "colas quórum con DLQ: una réplica por nodo, confirma con mayoría (2 de 3)", size=10.5, fill=PURPLE))
    for k, lab in ((4, "pub"), (5, "pub · sub"), (6, "pub"), (7, "sub"), (8, "sub")):
        x = cx[k] + 40
        b += arrow([(x, 836), (x, 1060)] if lab == "pub" else [(x, 1062), (x, 838)], color=PURPLE, width=1.6)
        b += t(x - 4, 1056, lab, size=9.5, fill=PURPLE, anchor="end")
    b += cyl(1590, 1066, 120, "Redis", "caché compartida", new=True, h=64)
    b += (f'<path d="M1662,626 L1662,1044 L1636,1044 L1636,1064" fill="none" stroke="{RED}" stroke-width="1.8" '
          f'marker-end="url(#m{RED[1:]})"/>' + t(1656, 1036, "TLS", size=9.5, fill=RED, anchor="end"))
    b += lines(222, 1078, ["Cada servicio es dueño de su almacén:", "ningún otro servicio lo consulta.",
                           "La réplica solo recibe el WAL", "de su primario."], size=10.5, fill="#444", step=15)
    # Registro externo
    b += (f'<rect x="222" y="1164" width="250" height="0" fill="none"/>')
    for x in (572, 1110, 1478):
        b += arrow([(x, 200), (x, 260)], label="HTTPS · TLS", lx=x + 8, ly=234)
    b += arrow([(370, 328), (370, 386)], label="mTLS · web", lx=378, ly=360)
    b += arrow([(710, 328), (710, 386)], label="mTLS · API", lx=718, ly=360)
    # Notación
    ny = 1168
    b += (f'<rect x="30" y="{ny}" width="1640" height="62" rx="4" fill="#fff" stroke="#ccc" stroke-width="1.5"/>'
          + t(46, ny + 20, "Notación", size=13, weight="600", anchor="start"))
    b += arrow([(46, ny + 42), (90, ny + 42)]) + t(100, ny + 46, "Puede usar (llamada síncrona hacia la capa inferior o dentro de la misma capa), por mTLS", size=11, anchor="start")
    b += arrow([(640, ny + 42), (684, ny + 42)], color=PURPLE) + t(694, ny + 46, "Publica / consume eventos", size=11, anchor="start")
    b += arrow([(880, ny + 42), (924, ny + 42)], color=TEAL, dashed=True) + t(934, ny + 46, "Lista de réplicas sanas (Consul)", size=11, anchor="start")
    b += arrow([(1140, ny + 42), (1184, ny + 42)], color=BROWN) + t(1194, ny + 46, "Replicación (WAL)", size=11, anchor="start")
    b += (f'<rect x="1330" y="{ny + 34}" width="26" height="16" fill="#fff" stroke="{NEW}" stroke-width="2.4"/>'
          + t(1364, ny + 46, "Nuevo en P4 · ×3: réplicas", size=11, anchor="start"))
    b += t(1660, ny + 20, "El registro externo (SOAP) no pertenece a ninguna capa: solo lo usa Interop Adapter.", size=10.5,
           fill=MAGENTA, anchor="end")
    return svg(W, H, "Votaciones (espivota) · Vista por capas del sistema (Prototipo 4)", b)


# --- Capas internas de cada componente --------------------------------------------------
IW, IH = 1800, 650
COLS = [  # (nombre, tecnología, capa del sistema, interfaz, aplicación, dominio, infraestructura, nuevo)
    ("Web SSR", "Next.js", C_PRES, ["app/ (páginas)", "components/"], ["app/api/[...path]", "lib/api.ts"],
     ["lib/m4/ (token,", "blind, encryptor)"], ["lib/server/", "gateway.ts"], False),
    ("App móvil", "Flutter", C_PRES, ["main.dart"], ["vote.dart"], ["protocol/ (token,", "blind, encrypt)"], ["gateway.dart"], False),
    ("CLI admin.", "Java", C_PRES, ["AdminCli", "commands/*"], None, None, ["ApiClient (/api)", "SessionStore"], False),
    ("WAF", "nginx", C_EDGE, ["default.conf"], None, ["OWASP CRS", "REQUEST-900"], ["ModSecurity v3", "proxy_pass mTLS"], False),
    ("lb-*", "nginx", C_COMM, ["nginx.conf", "(stream)"], None, None, ["upstream.ctmpl", "consul-template"], True),
    ("API Gateway", "TypeScript", C_COMM, ["server.ts", "clientAccess.ts"], ["app.ts (cadena", "y mediación)"],
     ["routes.ts · router.ts", "rateLimit.ts", "circuitBreaker.ts", "cache.ts (claves)"],
     ["jwt.ts · session.ts", "transport.ts (mTLS)", "redis-store.ts", "cache-events.ts"], True),
    ("identity", "Python", C_LOGIC, ["api/routes.py", "core/auth.py"], ["services/ (login,", "sessions, voter_roll)"],
     ["core/permissions", "core/security", "core/jwt_tokens"], ["db/models (multi-host)", "clients/blind_sig.", "clients/ballot"], True),
    ("Blind Sig.", "Python", C_LOGIC, ["main.py"], None, ["blind_rsa.py"], ["key_store.py"], False),
    ("Interop", "Python", C_LOGIC, ["app/main.py", "openapi.json"], ["importer.py", "(orquesta)"], ["translator.py", "(ACL, validación)"],
     ["registry_client.py", "(SOAP, WSDL)", "identity_client.py"], True),
    ("Election", "Python", C_LOGIC, ["api.py · auth.py"], ["service.py"], ["rules.py", "parameters.py"], ["models.py", "events.py (outbox)"], True),
    ("Ballot", "Go", C_LOGIC, ["httpapi", "server (gRPC)"], ["ballot/acceptor"], ["token", "ballot (proof)"],
     ["mongostore ▲", "events (multi-URL)"], True),
    ("Tally", "Go", C_LOGIC, ["httpapi"], ["tally (orquestador)"], ["decrypt · count", "events (contrato)"],
     ["ballotclient", "publisher (rotación)"], True),
    ("Analytics", "Rust", C_LOGIC, ["http.rs", "consumer.rs"], None, ["report.rs", "events.rs"], ["store.rs", "rotación de URLs"], True),
    ("Notifications", "TypeScript", C_LOGIC, ["infrastructure/http", "rabbit-consumer"], ["application/", "notification-service"],
     ["domain/event", "domain/notification"], ["mongo-…-repo ▲", "config.ts (URIs)"], True),
]
ROWS = [("Interfaz", "API, UI, CLI y consumidores", "#1E88E5", "#EAF3FC"),
        ("Aplicación", "Casos de uso y orquestación", "#00A651", "#EAF7EE"),
        ("Dominio", "Reglas, entidades, criptografía", "#F9A825", "#FFF8E1"),
        ("Infraestructura", "Persistencia, mensajería, clientes", "#EF6C00", "#FFF3E0")]


def build_internal() -> str:
    x0, cw, top, rh = 190, 113, 90, 94
    b = ""
    # cabecera de capa del sistema
    groups = [("Presentación", C_PRES, 0, 3), ("Borde", C_EDGE, 3, 1), ("Comunicación", C_COMM, 4, 2), ("Lógica de negocio", C_LOGIC, 6, 8)]
    for name, color, start, n in groups:
        b += (f'<rect x="{x0 + start * cw + 2}" y="{top - 30}" width="{n * cw - 4}" height="22" rx="3" fill="{color}"/>'
              + t(x0 + start * cw + n * cw / 2, top - 15, name, size=12, fill="#fff", weight="600"))
    for k, (name, tech, color, *_rest) in enumerate(COLS):
        new = _rest[-1]
        cx = x0 + k * cw
        b += (f'<rect x="{cx + 2}" y="{top}" width="{cw - 4}" height="40" fill="#fff" stroke="{NEW if new else "#bbb"}" '
              f'stroke-width="{2 if new else 1}"/>' + t(cx + cw / 2, top + 18, name, size=12, weight="600")
              + t(cx + cw / 2, top + 33, tech, size=10, fill="#666"))
    for r, (rname, rdesc, rcolor, rfill) in enumerate(ROWS):
        ry = top + 50 + r * (rh + 22)
        b += (f'<rect x="30" y="{ry}" width="{x0 + len(COLS) * cw - 30}" height="{rh}" rx="4" fill="{rfill}" '
              f'stroke="{rcolor}" stroke-width="2"/>'
              + t(42, ry + 24, rname, size=13.5, anchor="start", weight="600") + t(42, ry + 42, rdesc, size=10, fill="#555", anchor="start"))
        for k, col in enumerate(COLS):
            cell = col[3 + r]
            cx = x0 + k * cw
            if cell is None:
                b += (f'<rect x="{cx + 4}" y="{ry + 8}" width="{cw - 8}" height="{rh - 16}" rx="3" fill="none" '
                      f'stroke="#bbb" stroke-dasharray="4 3"/>'
                      + t(cx + cw / 2, ry + rh / 2 + 4, "— fusionada", size=10, fill="#999", style="italic"))
            else:
                b += (f'<rect x="{cx + 4}" y="{ry + 8}" width="{cw - 8}" height="{rh - 16}" rx="3" fill="#fff" stroke="{rcolor}" stroke-width="1.3"/>'
                      + lines(cx + 9, ry + 26, cell, size=10, anchor="start", step=14))
        if r < 3:
            b += (f'<path d="M118,{ry + rh + 2} L132,{ry + rh + 2} L125,{ry + rh + 16} z" fill="#333"/>'
                  + t(138, ry + rh + 14, "usa", size=10, fill="#333", anchor="start"))
    b += (f'<rect x="30" y="{IH - 62}" width="1740" height="44" fill="#fafafa" stroke="#ddd"/>'
          + t(44, IH - 34, "Cada fila es una capa interna; cada capa usa solo las inferiores. «— fusionada»: el componente no separa esa capa. "
              "▲ inversión de dependencias. Recuadro azul: componente con módulos nuevos en P4.", size=11, anchor="start"))
    return svg(IW, IH, "Votaciones (espivota) · Capas internas de cada componente (Prototipo 4)", b)

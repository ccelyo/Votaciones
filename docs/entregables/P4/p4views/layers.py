"""Vista por capas del Prototipo 4 y capas internas de cada componente."""

from lib import GREY, INK, NEW, lines, svg, t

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


def build() -> str:
    b = t(105, 76, "Separación física", size=11, fill="#777")
    # Layer 5
    b += band(90, 130, 5, "Presentación", C_PRES)
    b += segment(350, 100, 460, 110, "Web SSR · Cliente navegador", "Next.js · TypeScript",
                 ["Componentes de UI", "Cliente de la API", "Token, cegado y cifrado del voto", "Tipos y formato"], C_PRES, cols=2)
    b += segment(830, 100, 420, 110, "App móvil", "Flutter · Dart",
                 ["Pantallas", "Flujo del voto", "Cliente del Gateway", "Token, cegado y cifrado"], C_PRES, cols=2)
    b += segment(1270, 100, 470, 110, "CLI administración", "Java · picocli",
                 ["Subcomandos", "Cliente HTTP (/api)", "Sesión del admin.", "Errores"], C_PRES, cols=2)
    # Layer 4
    b += band(236, 86, 4, "Borde", C_EDGE)
    b += segment(350, 244, 1390, 70, "WAF · reverse proxy de borde · nginx + ModSecurity v3 · OWASP CRS 4.25", "",
                 ["Única entrada (:3000 · :8088)", "Terminación TLS", "Inspección CRS → 403", "Audit log JSON",
                  "Sobrescribe X-Forwarded-For", "Errores propios en JSON"], C_EDGE, cols=6)
    # Layer 3
    b += band(338, 250, 3, "Comunicación", C_COMM)
    b += segment(350, 348, 230, 150, "Web SSR · Servidor", "Next.js",
                 ["Páginas SSR", "BFF /api/*", "Cliente del Gateway"], C_COMM)
    b += segment(600, 348, 190, 150, "lb-gateway", "nginx L4 · least_conn",
                 ["Reparto TCP", "Lista de Consul", "Reintento de conexión"], C_COMM, new=True)
    b += segment(810, 348, 700, 150, "API Gateway ×3 · reverse proxy de aplicación", "Node.js · TypeScript",
                 ["Catálogo de rutas", "JWT RS256 (JWKS)", "Sesión vigente en Identity", "Rol por ruta",
                  "+Límite de tasa en Redis", "+Cache-aside (Redis)", "+Circuit breaker", "+Invalidación por eventos",
                  "Respuestas saneadas", "+Aviso de logout entre réplicas", "Ruta anónima /api/ballots", "+Ruta /api/interop"],
                 C_COMM, cols=4, new=True, replicas=3)
    b += segment(1530, 348, 210, 150, "Consul", "registro de servicios",
                 ["Registro de instancias", "Health check mTLS", "Catálogo passing"], C_COMM, new=True)
    b += segment(810, 510, 700, 70, "lb-identity · nginx L4 · least_conn", "",
                 ["Reparto TCP entre identity-1..3", "Upstream escrito por Consul", "No abre el TLS"], C_COMM, cols=3, new=True)
    # Layer 2
    b += band(604, 300, 2, "Lógica de negocio", C_LOGIC)
    segs = [
        ("Auth ×3", "Python · FastAPI", ["Login y MFA", "Sesiones", "Usuarios y roles", "Permisos", "Emisión de JWT"], True, 3),
        ("Identity ×3", "Python · FastAPI", ["Padrón electoral", "Elegibilidad", "Credencial anónima", "Parámetros de urna",
                                             "Cliente Blind Sig.", "Cliente Ballot (gRPC)"], True, 3),
        ("Blind Signature", "Python", ["API interna /v1/sign", "Firma ciega RSA", "Almacén de claves"], False, 1),
        ("Interop Adapter", "Python · FastAPI", ["+API REST /census-import", "+Cliente SOAP (WSDL)", "+Traductor (ACL)",
                                                  "+Validación y saneo", "+Cliente de Identity"], True, 1),
        ("Election", "Python", ["API de urnas", "Reglas y ciclo de vida", "Llave de la urna", "+Outbox con rotación"], False, 1),
        ("Ballot", "Go", ["API anónima HTTP", "API gRPC de admin.", "Token y gasto único", "+Publicador multi-nodo"], False, 1),
        ("Tally", "Go", ["Orquestador", "Descifrado", "Conteo", "+Publicador multi-nodo"], False, 1),
        ("Analytics", "Rust · axum", ["API REST", "+Consumidor multi-nodo", "Cálculo de informes", "Persistencia"], False, 1),
        ("Notifications", "Node.js · TS", ["Dominio", "Servicio de aplicación", "+Consumidor multi-nodo", "Repositorio Mongo"], False, 1),
    ]
    x = 350
    widths = [145, 155, 135, 165, 145, 155, 135, 150, 150]
    b += (f'<rect x="{x - 6}" y="620" width="{widths[0] + widths[1] + 16}" height="270" rx="4" fill="none" '
          f'stroke="#888" stroke-dasharray="5 3"/>' + t(x, 616, "mismo despliegue: identity-1..3", size=10, fill="#666", anchor="start",
                                                        style="italic"))
    for (title, tech, items, new, rep), w in zip(segs, widths):
        b += segment(x, 634, w, 250, title, tech, items, C_LOGIC, new=new, replicas=rep, size=10)
        x += w + 6
    # Layer 1
    b += band(920, 250, 1, "Datos y mensajería", C_DATA)
    dbs = [("Auth DB", "PostgreSQL · primario", False), ("Auth DB", "+ réplica (warm spare)", True),
           ("Census", "PostgreSQL · primario", False), ("Census", "+ réplica (warm spare)", True),
           ("Claves RSA", "volumen de archivos", False), ("Elections", "PostgreSQL", False), ("Votes", "MongoDB (rs0)", False),
           ("Results", "MongoDB", False), ("Notif. record", "MongoDB", False), ("Redis", "caché compartida", True)]
    for k, (a, s_, new) in enumerate(dbs):
        b += db(350 + k * 139, 935, 128, 80, a, s_, new=new)
    b += segment(350, 1040, 1390, 118, "Message Broker · clúster RabbitMQ · exchanges topic duraderos · colas quórum con DLQ",
                 "", ["+rabbitmq-1", "+rabbitmq-2", "+rabbitmq-3", "+Bootstrap de topología (one-shot)"], C_DATA, cols=4, new=True)
    b += lines(1045, 1132, ["Cada cola tiene una réplica por nodo y confirma con mayoría (2 de 3)."], size=11, fill="#555", anchor="middle")
    # Tiers
    b += tier(90, 130, "Tier 1 · Cliente", ["Dispositivo del usuario:", "navegador, celular o", "terminal del administrador"])
    b += tier(236, 668, "Tier 2 · Aplicación", ["Contenedores de borde,", "balanceo, descubrimiento,", "comunicación y lógica,",
                                                 "cada uno en sus redes", "(réplicas ×3 en Gateway", "e Identity)"])
    b += tier(920, 250, "Tier 3 · Datos", ["Almacenes con réplica,", "caché y clúster de", "mensajería en redes", "internas"])
    # Sistema externo
    b += (f'<rect x="1560" y="1188" width="180" height="62" rx="4" fill="#fff" stroke="#888" stroke-width="1.6" stroke-dasharray="6 4"/>'
          + t(1650, 1212, "Registro externo", size=12.5, weight="600") + t(1650, 1229, "SOAP/XML · fuera de las capas", size=10, fill="#666"))
    b += t(1550, 1222, "Lo usa Interop Adapter (Layer 2) por SOAP · mTLS", size=10.5, fill="#C2185B", anchor="end")
    # Notación
    nx, ny = 30, 1262
    b += (f'<rect x="{nx}" y="{ny}" width="1730" height="56" fill="#fafafa" stroke="#ddd"/>'
          + t(nx + 14, ny + 20, "Notación", size=12.5, anchor="start", weight="600")
          + t(nx + 14, ny + 42, "Cada componente es un segmento de su layer. Relaciones: allowed-to-use-below (un layer usa el inferior) y "
              "allowed-to-use (un segmento usa otro de su mismo layer); nunca hacia un layer superior.", size=11, anchor="start")
          + f'<rect x="{nx + 1180}" y="{ny + 10}" width="22" height="14" fill="#fff" stroke="{NEW}" stroke-width="2"/>'
          + t(nx + 1210, ny + 21, "Nuevo o cambiado en P4 (módulos con «+»)", size=11, anchor="start"))
    return svg(W, H, "espivota · Vista por capas del sistema (Prototipo 4)", b)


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
ROWS = [("Interfaz", "API, UI, CLI, consumidores", "#1E88E5"), ("Aplicación", "Casos de uso y orquestación", "#43A047"),
        ("Dominio", "Reglas y entidades, sin E/S", "#F9A825"), ("Infraestructura", "BD, broker y clientes", "#EF6C00")]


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
    for r, (rname, rdesc, rcolor) in enumerate(ROWS):
        ry = top + 50 + r * (rh + 22)
        b += (f'<rect x="30" y="{ry}" width="{x0 - 40}" height="{rh}" rx="4" fill="#fff" stroke="{rcolor}" stroke-width="2"/>'
              + t(42, ry + 24, rname, size=13, anchor="start", weight="600") + t(42, ry + 42, rdesc, size=10, fill="#555", anchor="start"))
        b += f'<rect x="{x0}" y="{ry}" width="{len(COLS) * cw}" height="{rh}" rx="4" fill="none" stroke="{rcolor}" stroke-width="2"/>'
        for k, col in enumerate(COLS):
            cell = col[3 + r]
            cx = x0 + k * cw
            if cell is None:
                b += t(cx + cw / 2, ry + rh / 2 + 4, "— fusionada", size=10, fill="#999", style="italic")
            else:
                b += (f'<rect x="{cx + 4}" y="{ry + 8}" width="{cw - 8}" height="{rh - 16}" rx="3" fill="#fff" stroke="#ddd"/>'
                      + lines(cx + cw / 2, ry + 28, cell, size=10, anchor="middle", step=14))
        if r < 3:
            b += t(70, ry + rh + 16, "▼ usa", size=10.5, fill="#555", anchor="start")
    b += (f'<rect x="30" y="{IH - 62}" width="1740" height="44" fill="#fafafa" stroke="#ddd"/>'
          + t(44, IH - 34, "Cada fila es una capa interna; cada capa usa solo las inferiores. «— fusionada»: el componente no separa esa capa. "
              "▲ inversión de dependencias. Recuadro azul: componente con módulos nuevos en P4.", size=11, anchor="start"))
    return svg(IW, IH, "espivota · Capas internas de cada componente (Prototipo 4)", b)

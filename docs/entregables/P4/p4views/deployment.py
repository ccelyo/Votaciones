"""Vista de despliegue de P4 con el mismo formato que la de P3 (deployment-view-p3.svg).

Una fila por componente: el componente a la izquierda, «Deployed-in» hacia su entorno de
ejecución dentro del nodo Docker, los puertos sobre la línea de entrada y las redes Docker de
ese contenedor a la derecha. Lo nuevo de P4 va en azul; las réplicas, como contenedores
apilados.
"""
from xml.sax.saxutils import escape

FONT = "'Helvetica Neue',Helvetica,Arial,sans-serif"
INK = "#222"
GREY = "#777"
NEW = "#1A7FA8"

# Color de cada red según la relación que habilita (primera coincidencia).
NET_COLORS = [
    (("edge-net", "mobile-net"), "#C62828"),
    (("waf-", "frontend-net"), "#E65100"),
    (("lb-gw-net", "gw-lbid-net", "lbid-identity-net", "discovery-net", "gw-peer-net"), "#0E8C8C"),
    (("cache-net",), "#D32F2F"),
    (("pg-repl-net", "pg-census-repl-net"), "#8D5A2B"),
    (("-data-net",), "#1F5FBF"),
    (("mq-",), "#7B3FBF"),
    (("interop-net", "registry-net"), "#C2185B"),
    (("gw-", "vote-link-net", "tally-ballot-net", "signer-net"), "#2E7D32"),
]

MQ_CLIENTS = ["mq-ballot-net", "mq-election-net", "mq-tally-net", "mq-analytics-net", "mq-notification-net",
              "mq-gateway-net"]

# (componentes, tipo, entorno de ejecución, puertos [(texto, publicado)], redes, réplicas, nuevo, etiqueta)
ROWS = [
    (["WAF"], "comp", ["nginx +", "ModSecurity"], [("3000:8443", True), ("8088:8444", True)],
     ["edge-net", "waf-web-net", "waf-lb-net"], 1, False, "Container"),
    (["Web SSR"], "comp", ["Node.js", "(Next.js)"], [("3000", False)], ["waf-web-net", "frontend-net"], 1, False,
     "Container"),
    (["App móvil (web)"], "comp", ["nginx", "(Flutter web)"], [("8092:80", True)], ["mobile-net"], 1, False,
     "Container"),
    (["Load Balancer", "Gateway"], "comp", ["nginx L4 +", "consul-template"], [("8088", False)],
     ["waf-lb-net", "frontend-net", "lb-gw-net", "discovery-net"], 1, True, "Container"),
    (["API Gateway"], "comp", ["Node.js", "(TypeScript)"], [("8088", False)],
     ["lb-gw-net", "gw-lbid-net", "gw-ballot-net", "gw-tally-net", "gw-analytics-net", "gw-notification-net",
      "gw-interop-net", "gw-peer-net", "cache-net", "mq-gateway-net", "discovery-net"], 3, True, "Container ×3"),
    (["Service Registry", "(Consul)"], "comp", ["Consul", "server"], [("8501", False)], ["discovery-net"], 1, True,
     "Container"),
    (["Caché", "(Redis)"], "db", ["Redis 7", "(TLS)"], [("6379", False)], ["cache-net"], 1, True, "Container"),
    (["Load Balancer", "Identity"], "comp", ["nginx L4 +", "consul-template"], [("8000", False)],
     ["gw-lbid-net", "lbid-identity-net", "discovery-net"], 1, True, "Container"),
    ([["Auth"], ["Identity"]], "pair", ["Python", "(FastAPI)"], [("8000", False)],
     ["lbid-identity-net", "interop-net", "signer-net", "vote-link-net", "identity-data-net", "discovery-net"], 3,
     True, "Container ×3"),
    (["Interop Adapter"], "comp", ["Python", "(FastAPI)"], [("8000", False)],
     ["gw-interop-net", "interop-net", "registry-net"], 1, True, "Container"),
    (["Election"], "comp", ["Python", "(FastAPI)"], [("8000", False)], ["election-data-net", "mq-election-net"], 1,
     False, "Container"),
    (["Blind Signature"], "comp", ["Python", "(FastAPI)"], [("8100", False)], ["signer-net"], 1, False, "Container"),
    (["Ballot"], "comp", ["Go"], [("8080", False), ("9091", False)],
     ["gw-ballot-net", "vote-link-net", "tally-ballot-net", "ballot-data-net", "mq-ballot-net"], 1, False,
     "Container"),
    (["Tally"], "comp", ["Go"], [("8092", False)], ["gw-tally-net", "tally-ballot-net", "mq-tally-net"], 1, False,
     "Container"),
    (["Analytics"], "comp", ["Rust"], [("8090", False)], ["gw-analytics-net", "results-data-net", "mq-analytics-net"],
     1, False, "Container"),
    (["Notifications"], "comp", ["Node.js", "(TypeScript)"], [("3000", False)],
     ["gw-notification-net", "notif-data-net", "mq-notification-net"], 1, False, "Container"),
    (["Broker", "(RabbitMQ)"], "comp", ["RabbitMQ 4", "(clúster)"], [("5672", False), ("4369 / 25672", False)],
     MQ_CLIENTS + ["mq-cluster-net"], 3, True, "Container ×3"),
    (["Bootstrap de", "topología"], "comp", ["RabbitMQ", "(one-shot)"], [], ["mq-cluster-net"], 1, True,
     "Container"),
    (["Auth DB", "(PostgreSQL)"], "db", ["PostgreSQL 16", "primario"], [("5432", False)],
     ["identity-data-net", "pg-repl-net"], 1, False, "Container"),
    (["Auth DB réplica", "(PostgreSQL)"], "db", ["PostgreSQL 16", "hot standby"], [("5432", False)],
     ["identity-data-net", "pg-repl-net"], 1, True, "Container"),
    (["Census DB", "(PostgreSQL)"], "db", ["PostgreSQL 16", "primario"], [("5432", False)],
     ["identity-data-net", "pg-census-repl-net"], 1, False, "Container"),
    (["Census DB réplica", "(PostgreSQL)"], "db", ["PostgreSQL 16", "hot standby"], [("5432", False)],
     ["identity-data-net", "pg-census-repl-net"], 1, True, "Container"),
    (["Elections DB", "(PostgreSQL)"], "db", ["PostgreSQL", "Server"], [("5432", False)], ["election-data-net"], 1,
     False, "Container"),
    (["Votes DB", "(MongoDB)"], "db", ["MongoDB", "Server (rs0)"], [("27017", False)], ["ballot-data-net"], 1, False,
     "Container"),
    (["Results DB", "(MongoDB)"], "db", ["MongoDB", "Server"], [("27017", False)], ["results-data-net"], 1, False,
     "Container"),
    (["Notif. DB", "(MongoDB)"], "db", ["MongoDB", "Server"], [("27017", False)], ["notif-data-net"], 1, False,
     "Container"),
    (["Registro externo", "(SOAP)"], "ext", ["Python", "(mock SOAP)"], [("8443", False)], ["registry-net"], 1, True,
     "Container"),
    (["ACL de red", "(netfw)"], "comp", ["iptables", "(×22 sidecars)"], [],
     ["comparte la red del servicio", "que protege (network_mode)"], 1, False, "Container"),
    (["Registro en", "Consul (registrar)"], "comp", ["sidecar", "(×6 réplicas)"], [],
     ["comparte la red de su réplica", "(network_mode) · llama a :8501"], 1, True, "Container"),
    (["Certificados TLS", "(dev-certs)"], "comp", ["Go", "(one-shot)"], [],
     ["sin red (solo escribe .dev-certs)"], 1, False, "Container"),
    (["CLI Admin"], "comp", ["JVM", "(Java)"], [], ["en el host → :8088 (WAF)"], 1, False, "Proceso local"),
]


def t(x, y, s, size=17, fill=INK, anchor="middle", italic=False, weight=400):
    style = ' font-style="italic"' if italic else ""
    return (f'<text x="{x}" y="{y:.1f}" text-anchor="{anchor}" dominant-baseline="middle" font-size="{size}" '
            f'fill="{fill}" font-weight="{weight}"{style}>{escape(s)}</text>')


def net_color(name):
    for keys, color in NET_COLORS:
        if any(k in name for k in keys):
            return color
    return GREY


def component(y, lines, stroke, dashed=False):
    dash = ' stroke-dasharray="7 5"' if dashed else ""
    b = (f'<rect x="52" y="{y - 38}" width="178" height="76" fill="#fff" stroke="{stroke}" stroke-width="2"{dash}/>'
         f'<rect x="40" y="{y - 24}" width="24" height="18" fill="#fff" stroke="{stroke}" stroke-width="2"/>'
         f'<rect x="40" y="{y + 4}" width="24" height="18" fill="#fff" stroke="{stroke}" stroke-width="2"/>')
    for k, line in enumerate(lines):
        b += t(147, y + (k - (len(lines) - 1) / 2) * 20.4, line, size=16 if len(lines) > 1 else 17)
    return b


def database(y, lines, stroke):
    top, bot = y - 36, y + 36
    b = (f'<path d="M60,{top} L60,{bot} A75,14 0 0 0 210,{bot} L210,{top}" fill="#fff" stroke="{stroke}" '
         f'stroke-width="2"/><ellipse cx="135" cy="{top}" rx="75" ry="14" fill="#fff" stroke="{stroke}" '
         f'stroke-width="2"/>')
    for k, line in enumerate(lines):
        b += t(135, y + 6 + (k - (len(lines) - 1) / 2) * 20.4, line, size=16)
    return b


def deployed_in(y_from, y_to):
    return (f'<path d="M230,{y_from} L370,{y_from} L600,{y_to}" fill="none" stroke="{INK}" stroke-width="1.6" '
            f'stroke-dasharray="5 4"/>' + t(400, y_from - 14, "Deployed-in", size=15, anchor="start"))


def build():
    W = 1320
    row_h = []
    for row in ROWS:
        base = 200 if row[1] == "pair" else 150
        row_h.append(max(base, 40 + 17 * len(row[4])))
    top = 170
    node_h = sum(row_h) + 40
    H = top + node_h + 300
    b = [f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<rect x="280" y="90" width="{W - 300}" height="{node_h + 110}" fill="none" stroke="{INK}" '
         f'stroke-width="2" stroke-dasharray="10 8"/>',
         t(W - 40, 55, "localhost", size=28, anchor="end"),
         t(410, 120, "node 1 - PC  ·  Docker Engine + Docker Compose", size=24, anchor="start"),
         f'<rect x="390" y="150" width="560" height="{node_h}" fill="none" stroke="{INK}" stroke-width="2"/>',
         t(980, 120, "Redes Docker", size=16, anchor="start", fill=GREY)]

    y0 = top
    for (left, kind, env, ports, nets, reps, new, label), h in zip(ROWS, row_h):
        cy = y0 + h / 2
        stroke = NEW if new else INK
        if label != "Proceso local":
            for r in range(reps - 1, 0, -1):
                b.append(f'<rect x="{600 + 8 * r}" y="{cy - 65 - 8 * r}" width="200" height="130" fill="#fff" '
                         f'stroke="{stroke}" stroke-width="2"/>')
            b.append(f'<rect x="600" y="{cy - 65}" width="200" height="130" fill="#fff" stroke="{stroke}" '
                     f'stroke-width="3"/>')
        dash = ' stroke-dasharray="6 4"' if label == "Proceso local" else ""
        b.append(f'<rect x="626" y="{cy - 39}" width="148" height="78" fill="#fff" stroke="{INK}" '
                 f'stroke-width="2"{dash}/>')
        for k, line in enumerate(env):
            b.append(t(700, cy + (k - (len(env) - 1) / 2) * 19.2, line, size=16))
        b.append(t(828 + 8 * (reps - 1), cy, label, size=17, anchor="start", fill=stroke))
        for k, (txt, published) in enumerate(ports):
            py = cy + 1 + 34 * k if len(ports) > 1 else cy + 17
            color = INK if published else GREY
            style = "" if published else ' stroke-dasharray="4 3"'
            b.append(f'<line x1="500" y1="{py}" x2="624" y2="{py}" stroke="{color}" stroke-width="2"{style}/>')
            b.append(t(502, py - 11, txt, size=15, fill=color, anchor="start", italic=not published))
        if kind == "pair":
            for k, names in enumerate(left):
                yy = cy - 50 + 100 * k
                b.append(component(yy, names, stroke))
                b.append(deployed_in(yy, cy - 17 + 34 * k))
        else:
            if kind == "db":
                b.append(database(cy, left, stroke))
            else:
                b.append(component(cy, left, stroke, dashed=kind == "ext"))
            b.append(deployed_in(cy, cy))
        for k, name in enumerate(nets):
            ny = cy + (k - (len(nets) - 1) / 2) * 17
            is_net = name.endswith("-net")
            b.append(t(980, ny, name, size=14, anchor="start", fill=net_color(name) if is_net else GREY,
                       weight=600 if is_net else 400))
        y0 += h

    ly = top + node_h + 10 + 40
    b.append(f'<line x1="300" y1="{ly}" x2="350" y2="{ly}" stroke="{INK}" stroke-width="2"/>')
    b.append(t(358, ly, "Puerto publicado en el host (host:contenedor)", size=15, anchor="start"))
    b.append(f'<line x1="300" y1="{ly + 30}" x2="350" y2="{ly + 30}" stroke="{GREY}" stroke-width="2" '
             f'stroke-dasharray="4 3"/>')
    b.append(t(358, ly + 30, "Puerto solo en una red interna de Compose", size=15, anchor="start", fill=GREY,
               italic=True))
    b.append(f'<rect x="760" y="{ly - 10}" width="34" height="20" fill="#fff" stroke="{NEW}" stroke-width="2.5"/>')
    b.append(t(804, ly, "Nuevo o cambiado en P4", size=15, anchor="start", fill=NEW))
    b.append(f'<rect x="768" y="{ly + 16}" width="26" height="16" fill="#fff" stroke="{INK}" stroke-width="1.5"/>'
             f'<rect x="760" y="{ly + 22}" width="26" height="16" fill="#fff" stroke="{INK}" stroke-width="1.5"/>')
    b.append(t(804, ly + 30, "Contenedores apilados: réplicas (×3)", size=15, anchor="start"))
    legend_nets = [("borde (con puerto en el host)", "#C62828"), ("borde → acceso", "#E65100"),
                   ("balanceo y descubrimiento", "#0E8C8C"), ("Gateway e Identity → servicios", "#2E7D32"),
                   ("datos", "#1F5FBF"), ("replicación PostgreSQL", "#8D5A2B"), ("mensajería", "#7B3FBF"),
                   ("caché", "#D32F2F"), ("interoperabilidad", "#C2185B")]
    for k, (name, color) in enumerate(legend_nets):
        x = 300 + (k % 4) * 245
        yy = ly + 66 + (k // 4) * 24
        b.append(f'<rect x="{x}" y="{yy - 6}" width="12" height="12" fill="{color}"/>')
        b.append(t(x + 18, yy, name, size=14, anchor="start", fill=color))
    notes = [
        "Solo el WAF y la app móvil publican puertos. Cada relación usa su propia red Docker (35 redes, 33 internas)",
        "y un sidecar netfw aplica la ACL de entrada de cada servicio. Gateway, Identity y RabbitMQ corren en 3 réplicas,",
        "y Auth DB y Census tienen una réplica en streaming. Los volúmenes persisten bases, colas, Consul, Redis y llaves;",
        "dev-certs genera el certificado de autorización público local y los certificados TLS/mTLS de cada contenedor.",
    ]
    for k, line in enumerate(notes):
        b.append(t(300, ly + 150 + 22 * k, line, size=14, anchor="start", fill=GREY))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'font-family="{FONT}">' + "".join(b) + "</svg>")

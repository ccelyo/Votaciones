"""Vista de despliegue del Prototipo 4: un nodo Docker con contenedores agrupados por zona."""

from lib import GREEN, GREY, INK, NAVY, NEW, RED, TEAL, legend, lines, svg, t, zone

W, H = 1800, 1450


def node3d(x, y, w, h, label) -> str:
    d = 16
    return (f'<path d="M{x},{y + d} L{x + d},{y} L{x + w + d},{y} L{x + w + d},{y + h - d} L{x + w},{y + h} Z" '
            f'fill="#f7f7f7" stroke="{GREY}" stroke-width="2"/>'
            f'<path d="M{x},{y + d} L{x + w},{y + d} L{x + w + d},{y} M{x + w},{y + d} L{x + w},{y + h}" '
            f'fill="none" stroke="{GREY}" stroke-width="2"/>'
            f'<rect x="{x}" y="{y + d}" width="{w}" height="{h - d}" fill="#fcfcfc" stroke="{GREY}" stroke-width="2"/>'
            + t(x + 14, y + d + 22, label, size=14, anchor="start", weight="600"))


def cont(x, y, name, image, port, nets, w=210, h=116, new=False, published="", replicas=1, dashed=False) -> str:
    color = NEW if new else GREY
    dash = ' stroke-dasharray="7 4"' if dashed else ""
    out = ""
    for k in range(replicas - 1, 0, -1):
        out += (f'<rect x="{x + 6 * k}" y="{y - 6 * k}" width="{w}" height="{h}" rx="4" fill="#fff" '
                f'stroke="{color}" stroke-width="1.6"{dash}/>')
    out += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#fff" stroke="{color}" stroke-width="2.4"{dash}/>'
    out += t(x + 10, y + 13, "«container»", size=9.5, fill="#777", anchor="start")
    out += t(x + 10, y + 30, name, size=13.5, anchor="start", weight="600")
    out += t(x + 10, y + 46, image, size=10.5, fill="#555", anchor="start")
    if published:
        out += (f'<rect x="{x + w - 92}" y="{y + 4}" width="86" height="17" rx="3" fill="{NAVY}"/>'
                + t(x + w - 49, y + 16.5, published, size=10, fill="#fff", weight="600"))
    out += t(x + 10, y + 62, port, size=10.5, fill=INK, anchor="start")
    out += lines(x + 10, y + 78, nets, size=9.5, fill=TEAL, step=12)
    return out


def build() -> str:
    b = node3d(30, 64, 1720, 1222, "«device» localhost · PC  —  «execution environment» Docker Engine + Docker Compose (un solo host)")
    cw, gap = 210, 16

    def row(y, items, x0=60):
        out = ""
        for k, it in enumerate(items):
            out += cont(x0 + k * (cw + gap), y, **it)
        return out

    # Zona de borde
    b += zone(46, 120, 1688, 162, "Zona de borde · únicas publicaciones en el host (y arranque de certificados)", "#c62828")
    b += row(152, [
        dict(name="waf", image="owasp/modsecurity-crs 4.25 (nginx)", port="8443 web · 8444 API (TLS)", published="3000 · 8088",
             nets=["edge-net (no interna)", "waf-web-net · waf-lb-net"]),
        dict(name="mobile", image="mobile/ (Flutter web, nginx)", port="80 (estático)", published="8092",
             nets=["mobile-net (no interna)"]),
        dict(name="platform", image="platform/ (Next.js SSR/BFF)", port="3000 HTTPS · mTLS",
             nets=["waf-web-net", "frontend-net → lb-gateway"]),
        dict(name="dev-certificates", image="security/dev-certs (one-shot)", port="sin red",
             nets=["escribe .dev-certs/ (CA local +", "certificado por servicio y réplica)"]),
    ])

    # Zona de acceso
    b += zone(46, 298, 1688, 172, "Zona de acceso · balanceo, descubrimiento y caché", NEW)
    b += row(334, [
        dict(name="lb-gateway", image="espivota/lb (nginx L4 + consul-template)", port="8088 TCP (no abre TLS)", new=True,
             nets=["waf-lb-net · frontend-net", "lb-gw-net · discovery-net"]),
        dict(name="gateway-1..3", image="gateway/ (Node.js) ×3", port="8088 HTTPS · mTLS", new=True, replicas=3,
             nets=["lb-gw-net · gw-lbid-net · gw-peer-net", "gw-{ballot,tally,analytics,notif,interop}-net",
                   "cache-net · mq-gateway-net · discovery"]),
        dict(name="lb-identity", image="espivota/lb (nginx L4 + consul-template)", port="8000 TCP (no abre TLS)", new=True,
             nets=["gw-lbid-net · lbid-identity-net", "discovery-net"]),
        dict(name="consul", image="hashicorp/consul:1.20.1", port="8501 HTTPS · mTLS (HTTP/DNS off)", new=True,
             nets=["discovery-net (IP fija .2)", "volumen consul-data"]),
        dict(name="redis", image="redis:7.4-alpine", port="6379 TLS · mTLS", new=True,
             nets=["cache-net", "volumen redis-data"]),
    ])

    # Zona de dominio
    b += zone(46, 486, 1688, 316, "Zona de servicios de dominio", GREY)
    b += row(522, [
        dict(name="identity-1..3", image="identity/ (FastAPI) ×3 · Auth+Identity", port="8000 HTTPS · mTLS", replicas=3, new=True,
             nets=["lbid-identity-net · interop-net", "identity-data-net · signer-net", "vote-link-net · discovery-net"]),
        dict(name="blind-signature", image="blind-signature/ (Python)", port="8100 HTTP + X-Internal-Token",
             nets=["signer-net", "volumen blind-signature-keys"]),
        dict(name="interop-adapter", image="interop-adapter/ (FastAPI)", port="8000 HTTPS · mTLS", new=True,
             nets=["gw-interop-net (entrada)", "interop-net → identity", "registry-net → registro"]),
        dict(name="election", image="election/ (Python)", port="8000 HTTPS",
             nets=["election-data-net", "mq-election-net"]),
        dict(name="ballot", image="ballot/ (Go)", port="8080 HTTPS · 9091 gRPC",
             nets=["gw-ballot-net · vote-link-net", "tally-ballot-net · ballot-data-net", "mq-ballot-net"]),
        dict(name="tally", image="tally/ (Go)", port="8092 HTTPS · mTLS",
             nets=["gw-tally-net · tally-ballot-net", "mq-tally-net"]),
        dict(name="analytics", image="analytics/ (Rust)", port="8090 HTTPS · mTLS",
             nets=["gw-analytics-net", "results-data-net · mq-analytics-net"]),
    ])
    b += row(668, [
        dict(name="notification", image="notification/ (TypeScript)", port="3000 HTTPS · mTLS",
             nets=["gw-notification-net", "notif-data-net · mq-notification-net"]),
    ])
    b += lines(300, 700, ["Identity (×3) firma con las mismas llaves (volumen identity-keys) y no guarda estado en memoria:",
                          "cualquier réplica atiende cualquier petición. Las réplicas del Gateway comparten Redis (caché y",
                          "límite de tasa) y se avisan los logout por gw-peer-net."], size=11, fill="#555", step=15)

    # Zona de datos
    b += zone(46, 818, 1688, 172, "Zona de datos · cada base solo comparte red con su dueño", GREY)
    data = [
        dict(name="postgres", image="espivota/postgres-ha · Auth", port="5432 · primario", new=True,
             nets=["identity-data-net", "pg-repl-net (WAL)"]),
        dict(name="postgres-replica", image="espivota/postgres-ha · Auth", port="5432 · hot standby", new=True,
             nets=["identity-data-net", "pg-repl-net (WAL)"]),
        dict(name="postgres-census", image="espivota/postgres-ha · Census", port="5432 · primario", new=True,
             nets=["identity-data-net", "pg-census-repl-net"]),
        dict(name="postgres-census-replica", image="espivota/postgres-ha · Census", port="5432 · hot standby", new=True,
             nets=["identity-data-net", "pg-census-repl-net"]),
        dict(name="postgres-elections", image="postgres:16-alpine", port="5432", nets=["election-data-net"]),
        dict(name="mongo", image="mongo:8.0 · Votes (rs0)", port="27017", nets=["ballot-data-net"]),
        dict(name="mongo-results", image="mongo:8.0 · Results", port="27017", nets=["results-data-net"]),
        dict(name="notifications-mongo", image="mongo:8.0 · Notif. record", port="27017", nets=["notif-data-net"]),
    ]
    for k, it in enumerate(data):
        b += cont(56 + k * 209, 854, w=201, **it)

    # Zona de mensajería
    b += zone(46, 1006, 1100, 166, "Zona de mensajería · clúster RabbitMQ", NEW)
    for k in range(3):
        b += cont(60 + k * (cw + gap), 1040, f"rabbitmq-{k + 1}", "rabbitmq:4-management-alpine", "5672 AMQP · 4369/25672 Erlang",
                  nets=["mq-cluster-net + 6 redes mq-*-net", f"volumen rabbitmq-{k + 1}-data"], new=True)
    b += cont(738, 1040, "rabbitmq-bootstrap", "rabbitmq:4 (one-shot)", "importa definitions.json",
              nets=["mq-cluster-net", "espera await_online_nodes 3"], new=True)
    b += lines(964, 1062, ["Colas quórum: una réplica", "por nodo; confirma con", "mayoría 2/3. Cookie Erlang", "común; UI 15672 solo en",
                           "127.0.0.1 (override)."], size=11, fill="#555", step=15)

    # Sidecars
    b += zone(1166, 1006, 568, 270, "Sidecars (comparten el espacio de red del servicio)", GREY)
    b += cont(1182, 1040, "<servicio>-fw ×22", "security/netfw (iptables)", "network_mode: service:<x>",
              ["ACL de entrada, DROP por defecto,", "NFLOG de los intentos denegados"], w=260)
    b += cont(1460, 1040, "<réplica>-reg ×6", "consul/registrar", "network_mode: service:<réplica>", new=True,
              nets=["registra la IP de la réplica en", "Consul y la da de baja al parar"], w=260)
    b += lines(1182, 1180, ["Solo los sidecars -fw tienen NET_ADMIN: un servicio comprometido",
                            "no puede cambiar su ACL. Si el servicio se reinicia, el sidecar",
                            "reaplica la ACL en 1–3 s.", "Los -reg no deciden la salud: la decide Consul."],
                  size=11, fill="#555", step=15)

    # Sistema externo y proceso local
    b += zone(46, 1186, 1100, 92, "", "#999")
    b += cont(60, 1182, "soap-registry", "interop-adapter/registry_mock", "8443 HTTPS · SOAP/WSDL", dashed=True,
              nets=["registry-net (solo el Adapter)"], h=90)
    b += lines(290, 1208, ["Sistema externo simulado: en la vista lógica es un registro de terceros; aquí corre",
                           "en el mismo host solo para la demo y no comparte red con ningún otro servicio."],
               size=11, fill="#555", step=15)
    b += cont(916, 1182, "CLI admin", "JVM (Java) · proceso local", "red del host → WAF :8088", dashed=False,
              nets=["no es un contenedor"], h=90, w=220)

    b += legend(30, 1306, 1736, [
        ("new", "Contenedor nuevo o cambiado en P4"), ("comp", "Contenedor de P3"), ("replicas", "Réplicas (×3)"),
        ("external", "Sistema externo simulado"),
        ("zone", "Zona lógica (agrupación)"), (NAVY, "Puerto publicado en el host"), (TEAL, "Redes Docker del contenedor"),
    ], cols=4, footer="35 redes (33 internal: true) con subred fija 10.89.N.0/24; solo el WAF y mobile publican puertos. "
                     "Las 22 ACL y 6 registradores no se dibujan uno a uno.")
    return svg(W, H, "espivota · Vista de despliegue (Prototipo 4)", b)

"""Vista de componentes y conectores del Prototipo 4."""

from lib import (BLUE, BROWN, GREEN, GREY, MAGENTA, NEW, ORANGE, PURPLE, RED, TEAL, comp, conn, db, legend,
                 lines, port, role, sub, svg, t, zone)

W, H = 1800, 1350


def build() -> str:
    b = ""
    # --- Clientes ---------------------------------------------------------------
    for x, name, tech in ((170, "Navegador web", "HTML · JavaScript"), (790, "App móvil", "Flutter · Dart"),
                          (1410, "CLI administración", "Java")):
        b += comp(x, 70, 220, 70, name, tech)
        b += conn([(x + 110, 140), (x + 110, 200)], "https", "HTTPS · TLS")

    # --- WAF --------------------------------------------------------------------
    b += comp(60, 200, 1680, 62, "WAF · Reverse proxy de borde",
              "nginx + ModSecurity v3 · OWASP CRS · terminación TLS · única entrada publicada (:3000 web, :8088 API)")

    # --- Platform, lb-gateway, Consul, Redis -------------------------------------
    b += comp(80, 320, 330, 100, "Web SSR (Platform)", "", title_top=True, extra=(
        t(239, 364, "Next.js · TypeScript", size=11.5, fill="#555")
        + sub(100, 374, 130, 34, "Servidor SSR", "#1A7FA8") + sub(262, 374, 120, 34, "BFF /api", "#1A7FA8")
        + port(230, 391, 9) + port(262, 391, 9) + f'<line x1="234" y1="391" x2="258" y2="391" stroke="{GREEN}" stroke-width="2.4"/>'))
    b += conn([(245, 262), (245, 320)], "https", "HTTPS · mTLS")
    b += comp(640, 330, 420, 62, "Balanceador lb-gateway", "nginx L4 (stream) · least_conn · no abre el TLS", new=True)
    b += conn([(850, 262), (850, 330)], "https", "HTTPS · mTLS (TCP de extremo a extremo)")
    b += conn([(410, 400), (560, 400), (560, 362), (640, 362)], "https", "mTLS", lx=575, ly=355)
    b += comp(1180, 318, 250, 84, "Consul", ["registro de servicios (gateway e identity)", "API HTTPS 8501 · mTLS"], new=True, sub_size=10.5)
    b += db(1520, 318, 190, 84, "Redis", "caché + límite de tasa · TLS", new=True)
    # watch del catálogo: Consul -> lb-gateway
    b += conn([(1180, 345), (1060, 345)], "discovery", "", arrow=True, ports=False)
    b += t(1120, 338, "watch", size=10.5, fill=TEAL)

    # --- Gateway x3 ----------------------------------------------------------------
    b += comp(60, 470, 1680, 84, "API Gateway ×3 (gateway-1..3) · Reverse proxy de aplicación", "", replicas=3, new=True, title_top=True,
              extra=lines(900, 522, ["catálogo de rutas · JWT + sesión vigente en Identity · RBAC por rol · límite de tasa en Redis · "
                                      "respuestas saneadas · cache-aside · circuit breaker por servicio"],
                          size=11.5, fill="#555", anchor="middle"))
    b += conn([(850, 392), (850, 456)], "https", "mTLS · least_conn", lx=858, ly=430)
    b += conn([(1615, 402), (1615, 456)], "cache", "TLS · RESP", lx=1623, ly=434)
    b += conn([(1305, 402), (1305, 456)], "discovery", "health check · registro", lx=1313, ly=434)
    # entre réplicas
    b += t(1690, 546, "réplicas ↔ réplicas por gw-peer-net: aviso de logout (mTLS)", size=10.5, fill=GREEN, anchor="end", style="italic")

    # --- lb-identity -------------------------------------------------------------
    b += comp(250, 610, 260, 56, "Balanceador lb-identity", "nginx L4 · least_conn", new=True, title_size=13.5)
    b += conn([(380, 554), (380, 610)], "https", "mTLS", lx=388, ly=588)
    b += conn([(580, 625), (512, 625)], "discovery", "", ports=False, arrow=True)
    b += t(586, 622, "watch (Consul)", size=10, fill=TEAL, anchor="start")
    b += conn([(520, 708), (440, 708), (440, 726)], "discovery", "", ports=False, arrow=True)
    b += t(526, 712, "health check (Consul)", size=10, fill=TEAL, anchor="start")

    # --- Servicios -----------------------------------------------------------------
    sy, sh = 740, 84
    svc = {
        "blind": (60, 160, "Blind Signature", "Python"),
        "identity": (250, 260, "Identity ×3 (Auth + Identity)", "Python · FastAPI"),
        "interop": (560, 190, "Interop Adapter", "Python · SOAP ↔ REST"),
        "election": (790, 150, "Election", "Python"),
        "ballot": (980, 150, "Ballot", "Go"),
        "tally": (1165, 135, "Tally", "Go"),
        "analytics": (1335, 150, "Analytics", "Rust"),
        "notif": (1520, 180, "Notifications", "TypeScript"),
    }
    for key, (x, w, name, tech) in svc.items():
        b += comp(x, sy, w, sh, name, tech, new=key in ("interop",), replicas=3 if key == "identity" else 1,
                  title_size=14 if key == "identity" else 15)
    b += conn([(380, 666), (380, 726)], "https", "mTLS", lx=388, ly=700)
    # Gateway -> servicios (mTLS)
    for key, x in (("interop", 655), ("ballot", 1055), ("tally", 1232), ("analytics", 1410), ("notif", 1610)):
        b += conn([(x, 554), (x, sy)], "https", "mTLS", lx=x + 8, ly=650)
    # Identity -> Blind (HTTP interno), Interop -> Identity (mTLS)
    b += conn([(250, 782), (220, 782)], "http", "", ports=True)
    b += t(235, 772, "HTTP", size=10, fill=GREEN)
    b += conn([(560, 790), (510, 790)], "https", "", ports=True)
    b += t(535, 780, "mTLS", size=10, fill=GREEN)
    # Identity -> Ballot gRPC (por debajo)
    b += conn([(470, 824), (470, 870), (1000, 870), (1000, 824)], "grpc", "gRPC · mTLS", lx=740, ly=864)
    # Tally -> Ballot
    b += conn([(1165, 770), (1130, 770)], "https", "")
    b += t(1148, 760, "mTLS", size=10, fill=GREEN)

    # --- Datos -----------------------------------------------------------------------
    dy, dh = 930, 76
    b += db(60, dy, 100, dh, "Auth DB", "primario")
    b += db(170, dy, 100, dh, "Auth DB", "réplica", new=True)
    b += db(300, dy, 100, dh, "Census", "primario")
    b += db(410, dy, 100, dh, "Census", "réplica", new=True)
    b += conn([(160, dy + 50), (170, dy + 50)], "repl", "", ports=False, width=3)
    b += conn([(400, dy + 50), (410, dy + 50)], "repl", "", ports=False, width=3)
    b += t(165, dy + dh + 18, "WAL streaming", size=10, fill=BROWN)
    b += t(405, dy + dh + 18, "WAL streaming", size=10, fill=BROWN)
    # Identity -> primarios (y réplicas tras la promoción)
    b += conn([(290, 824), (290, 900), (110, 900), (110, dy)], "db", "")
    b += conn([(330, 824), (330, dy)], "db", "")
    b += conn([(290, 900), (220, 900), (220, dy)], "db", "", dashed=True, ports=False)
    b += conn([(330, 900), (460, 900), (460, dy)], "db", "", dashed=True, ports=False)
    b += t(255, 893, "Database driver (multi-host)", size=10, fill=BLUE)
    # Registro externo SOAP
    b += comp(560, dy - 4, 190, dh + 8, "Registro externo", ["de ciudadanos", "SOAP 1.1 / XML · WSDL"], dashed=True,
              title_size=13.5, sub_size=10.5)
    b += conn([(655, 824), (655, dy - 4)], "soap", "SOAP · mTLS", lx=663, ly=905)
    b += db(790, dy, 120, dh, "Elections", "PostgreSQL")
    b += conn([(830, 824), (830, dy)], "db", "")
    b += db(980, dy, 120, dh, "Votes", "MongoDB")
    b += conn([(1020, 824), (1020, dy)], "db", "")
    b += db(1335, dy, 120, dh, "Results", "MongoDB")
    b += conn([(1375, 824), (1375, dy)], "db", "")
    b += db(1520, dy, 120, dh, "Notif. record", "MongoDB")
    b += conn([(1560, 824), (1560, dy)], "db", "")

    # --- RabbitMQ (clúster) --------------------------------------------------------
    ry = 1070
    b += comp(60, ry, 1680, 92, "", "", new=True)
    b += t(560, ry + 26, "Message Broker · clúster RabbitMQ (3 nodos) · colas quórum", size=15, weight="600")
    b += t(560, ry + 46, "election.events · votes.events · tally.events · DLQ · mayoría 2/3 por cola", size=11.5, fill="#555")
    for k in range(3):
        b += sub(1080 + k * 190, ry + 22, 170, 46, f"rabbitmq-{k + 1}", "#1A7FA8")
    b += conn([(1250, ry + 45), (1270, ry + 45)], "erlang", "", ports=False)
    b += conn([(1440, ry + 45), (1460, ry + 45)], "erlang", "", ports=False)
    for x, lab in ((880, "pub"), (1070, "pub"), (1270, "pub"), (1430, "sub"), (1620, "sub")):
        b += conn([(x, 824), (x, ry)], "amqp", lab, lx=x - 6, ly=ry - 10, label_anchor="end")
    # Gateway consume eventos para invalidar la caché
    b += conn([(1730, 554), (1730, ry)], "amqp", "sub · invalidación", lx=1724, ly=ry - 10, label_anchor="end")

    # --- Notación -------------------------------------------------------------------
    b += legend(60, 1190, 1680, [
        ("comp", "Componente"), ("new", "Componente nuevo o cambiado en P4"), ("replicas", "Réplicas (×3)"),
        ("external", "Sistema externo"),
        ("port", "Puerto"), ("https", "HTTPS · REST/JSON (TLS o mTLS)"), ("http", "HTTP interno sin TLS (token interno)"),
        ("grpc", "gRPC · mTLS"),
        ("amqp", "AMQP (publicador / suscriptor)"), ("db", "Driver de BD (consultor / almacén)"),
        ("repl", "Replicación de PostgreSQL (WAL)"), ("discovery", "Descubrimiento: registro, health check, watch"),
        ("cache", "Caché (Redis, TLS)"), ("soap", "SOAP/XML (mTLS)"),
    ], footer="Cada conector interno usa su propia red Docker interna y la ACL de entrada del servicio destino "
              "(Network Segmentation). gateway e identity son alias de los balanceadores.")
    return svg(W, H, "espivota · Vista de componentes y conectores (Prototipo 4)", b)

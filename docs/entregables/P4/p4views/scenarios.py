"""Figuras de los escenarios nuevos del Prototipo 4 (desempeño, confiabilidad e interoperabilidad)."""

from lib import (BLUE, BROWN, GREEN, GREY, MAGENTA, NAVY, NEW, ORANGE, RED, TEAL, comp, conn, db, deny, legend, lines,
                 note, sub, svg, t, zone)

W = 1500


def arrow(points, kind="https", label="", lx=None, ly=None, anchor="start", dashed=False, width=2.4, size=10.5, color=None):
    return conn(points, kind, label, lx=lx, ly=ly, ports=False, arrow=True, label_anchor=anchor, dashed=dashed,
                width=width, label_size=size, label_color=color)


def step(x, y, n, color=NAVY):
    return (f'<circle cx="{x}" cy="{y}" r="11" fill="{color}"/>' + t(x, y + 4.5, str(n), size=12, fill="#fff", weight="600"))


def clients(y=70):
    b = ""
    for x, name in ((250, "Navegador web"), (640, "App móvil"), (1030, "CLI administración")):
        b += comp(x, y, 200, 56, name, "", title_size=13.5)
        b += arrow([(x + 100, y + 56), (x + 100, y + 104)], "https", "HTTPS", lx=x + 108, ly=y + 84)
    b += comp(60, y + 104, 1380, 50, "WAF · reverse proxy de borde (TLS, OWASP CRS)", "", title_size=13.5)
    return b


# --------------------------------------------------------------------------------------------- D1
def load_balancer() -> str:
    H = 900
    b = clients()
    b += comp(470, 300, 560, 74, "lb-gateway · nginx L4 (stream)", "least_conn · max_fails=2 · fail_timeout=5s · proxy_next_upstream",
              new=True, title_size=14.5, sub_size=11)
    b += arrow([(750, 224), (750, 300)], "https", "mTLS (TCP de extremo a extremo)", lx=760, ly=266)
    xs = (300, 640, 980)
    for k, x in enumerate(xs):
        b += comp(x, 460, 220, 64, f"gateway-{k + 1}", "Node.js · sin estado", new=True, title_size=14)
        b += arrow([(750, 374), (750, 410), (x + 110, 410), (x + 110, 460)], "https")
    b += deny(750, 440)
    b += lines(868, 538, ["réplica caída: 2 fallos → fuera de rotación 5 s;", "la conexión se reintenta en otra réplica"], size=10,
               fill=RED, step=13)
    b += f'<rect x="640" y="460" width="220" height="64" fill="none" stroke="{RED}" stroke-width="2.5" stroke-dasharray="7 4"/>'
    b += comp(470, 590, 560, 64, "lb-identity · nginx L4 · least_conn", "", new=True, title_size=14)
    for x in xs:
        b += arrow([(x + 110, 524), (x + 110, 560), (750, 560), (750, 590)], "https")
    for k, x in enumerate(xs):
        b += comp(x, 716, 220, 64, f"identity-{k + 1}", "FastAPI · pool 5+10", title_size=14)
        b += arrow([(750, 654), (750, 690), (x + 110, 690), (x + 110, 716)], "https")
    b += t(750, 812, "PostgreSQL (Auth DB) · pool de conexiones por réplica: el cuello de botella medido", size=11.5, fill=BLUE)
    b += note(1240, 300, 240, 250, "Resultados (k6, GET /api/auth/me)", [
        "Pico de throughput útil:", "×1 → 322 req/s", "×2 → 449 req/s (1,4×)", "×3 → 533 req/s (1,7×)", "",
        "Colapso total (0 req/s útiles):", "×1 → 100 VUs", "×2 → 200 VUs", "×3 → 400 VUs"], size=11.5)
    b += note(20, 300, 260, 250, "Tácticas", [
        "Mantener varias copias", "de cómputo (×3)", "Introducir concurrencia", "(least_conn)", "Detectar fallas de forma",
        "pasiva y reintentar la", "conexión (no un POST)", "Réplicas sin estado"], size=11.5)
    b += legend(20, 830, 1460, [("https", "HTTPS · mTLS"), ("new", "Componente nuevo en P4"), ("deny", "Réplica caída")], cols=3)
    return svg(W, H + 40, "espivota · Escenario D1: Load Balancer (Prototipo 4)", b)


# --------------------------------------------------------------------------------------------- D2
def cache_aside() -> str:
    H = 860
    b = clients()
    b += comp(60, 300, 1100, 56, "lb-gateway → API Gateway ×3", "", title_size=13.5)
    b += arrow([(610, 224), (610, 300)], "https", "mTLS", lx=620, ly=266)
    b += arrow([(400, 356), (400, 410)], "https", "")
    b += comp(60, 410, 700, 240, "API Gateway (cada réplica)", "", new=True, title_top=True)
    b += sub(80, 450, 210, 36, "1 · Catálogo + JWT", "#555")
    b += sub(300, 450, 210, 36, "2 · Sesión y rol", "#555")
    b += sub(520, 450, 220, 36, "3 · ¿Lectura cacheable?", NEW)
    b += sub(420, 510, 320, 40, "4 · Buscar la clave en Redis", NEW)
    b += sub(80, 510, 320, 100, "5 · Fallo de caché: reenviar", NEW)
    b += t(240, 580, "con mTLS al servicio de origen", size=11, fill=NEW)
    b += sub(420, 570, 320, 40, "6 · Guardar si es JSON 200 elegible", NEW)
    b += t(410, 636, "clave = ruta + parámetros + acceso + principal/roles + versión · TTL 30 s · ≤ 256 KiB", size=10.5, fill="#555")
    b += db(1000, 440, 230, 110, "Redis", "respuestas · versiones · tasa", new=True)
    b += arrow([(740, 530), (1000, 480)], "cache", "GET clave · acierto → responde sin el servicio", lx=770, ly=490)
    b += arrow([(740, 590), (1000, 525)], "cache", "SET con TTL", lx=850, ly=585)
    b += comp(140, 700, 220, 56, "Identity / Ballot / …", "", title_size=13.5)
    b += comp(420, 700, 200, 56, "Election", "", title_size=13.5)
    b += comp(660, 700, 200, 56, "Tally", "", title_size=13.5)
    b += arrow([(240, 610), (240, 700)], "https", "solo en fallo", lx=248, ly=672)
    b += comp(1000, 700, 340, 56, "RabbitMQ (clúster)", "election.* · tally.completed", title_size=13.5, new=True)
    b += arrow([(520, 756), (520, 790), (1100, 790), (1100, 756)], "amqp", "publican", lx=530, ly=784)
    b += conn([(760, 756), (760, 790)], "amqp", "", ports=False)
    b += arrow([(1170, 700), (1170, 550)], "amqp", "consumidor del Gateway: INCR versión", lx=1180, ly=630)
    b += t(1180, 646, "(invalida sin borrar claves)", size=10, fill=ORANGE, anchor="start")
    b += note(1200, 290, 280, 110, "Resultado a 50 VUs", ["Sin caché: 299 req/s · p95 247 ms", "Con caché: 896 req/s · p95 90 ms",
                                                         "3,0× throughput · −64 % p95"], size=11)
    b += legend(20, 820, 1460, [("https", "HTTPS · mTLS"), ("cache", "Redis (TLS)"), ("amqp", "AMQP (eventos)"),
                                ("new", "Nuevo en P4")], cols=4)
    return svg(W, H + 40, "espivota · Escenario D2: Cache-Aside en el API Gateway (Prototipo 4)", b)


# --------------------------------------------------------------------------------------------- C1
def replication() -> str:
    H = 860
    b = comp(500, 80, 500, 70, "Identity ×3 (identity-1..3)", "SQLAlchemy · pool_pre_ping · psycopg 3 (libpq)", replicas=3,
             title_size=14.5)
    b += lines(750, 186, ["DATABASE_URL con dos hosts: host=postgres&host=postgres-replica&target_session_attrs=read-write"],
               size=11, fill=BLUE, anchor="middle")
    for x0, name, net in ((80, "Auth", "pg-repl-net"), (800, "Census", "pg-census-repl-net")):
        b += zone(x0, 220, 620, 360, f"Clúster {name}", BROWN)
        b += db(x0 + 40, 270, 200, 120, f"postgres{'' if name == 'Auth' else '-census'}", "primario · lectura/escritura")
        b += db(x0 + 380, 270, 200, 120, f"postgres{'' if name == 'Auth' else '-census'}-replica", "hot standby · solo lectura", new=True)
        b += arrow([(x0 + 240, 330), (x0 + 380, 330)], "repl", "WAL streaming", lx=x0 + 310, ly=320, anchor="middle")
        b += t(x0 + 310, 350, net, size=10.5, fill=BROWN, anchor="middle")
        b += arrow([(x0 + 140, 186 + 20), (x0 + 140, 270)], "db", "")
        b += arrow([(x0 + 480, 206), (x0 + 480, 270)], "db", "rechazada hasta promover", lx=x0 + 488, ly=246, dashed=True)
        b += deny(x0 + 140, 420)
        b += t(x0 + 160, 424, "docker compose kill (falla abrupta)", size=10.5, fill=RED, anchor="start")
        b += step(x0 + 60, 470, 1)
        b += t(x0 + 80, 474, "fencing: se detiene el primario viejo", size=11, anchor="start")
        b += step(x0 + 60, 500, 2)
        b += t(x0 + 80, 504, "se registra el nuevo primario en /ha/<clúster>.primary", size=11, anchor="start")
        b += step(x0 + 60, 530, 3)
        b += t(x0 + 80, 534, "pg_promote() en la réplica → acepta escrituras", size=11, anchor="start")
        b += step(x0 + 60, 560, 4, BROWN)
        b += t(x0 + 80, 564, "al volver, el viejo se reincorpora como réplica (pg_rewind)", size=11, anchor="start")
    b += f'<path d="M500,150 L140,150 L140,206 L560,206 M1000,150 L1360,150 L1360,206 L940,206" fill="none" stroke="{BLUE}" stroke-width="2.4"/>'
    b += comp(520, 620, 460, 64, "postgres-ha/failover.py (operador)", "status · auth · census · all · rejoin", new=True, title_size=14)
    b += db(1080, 620, 220, 70, "pg-ha-state", "quién es primario (volumen)", new=True)
    b += arrow([(980, 652), (1080, 652)], "plain", "")
    b += arrow([(700, 620), (700, 584)], "plain", "fencing + promoción", lx=708, ly=604)
    b += note(60, 620, 420, 150, "Medido (demo_failover.py, 19 OK / 0 FALLA)", [
        "RTO GET /api/auth/me: 3,6 s (200×2 → 502×5 → 200×6)", "RTO login: 5,0 s · failover de los dos clústeres: ≈ 2,7 s",
        "RPO = 0: la fila testigo sigue en el nodo promovido", "0 sesiones perdidas · 0 cambios en Identity"], size=11)
    b += legend(20, 800, 1460, [("db", "Driver de BD (multi-host)"), ("repl", "Replicación (WAL)"), ("new", "Nuevo en P4"),
                                ("deny", "Primario caído")], cols=4)
    return svg(W, H + 20, "espivota · Escenario C1: Replication (Warm Spare) de PostgreSQL (Prototipo 4)", b)


# --------------------------------------------------------------------------------------------- C2
def service_discovery() -> str:
    H = 860
    b = comp(330, 80, 360, 56, "WAF · Platform", "llaman a «gateway» (alias del balanceador)", title_size=13.5)
    b += comp(330, 220, 360, 110, "lb-gateway · nginx L4", "upstream = solo instancias passing", new=True, title_size=14,
              title_top=True)
    b += sub(470, 290, 200, 28, "consul-template", TEAL)
    b += arrow([(510, 136), (510, 220)], "https", "mTLS", lx=520, ly=182)
    b += comp(1000, 220, 320, 74, "Consul", "registro · health check · catálogo", new=True, title_size=14.5)
    b += arrow([(1000, 304), (670, 304)], "discovery", "", width=2)
    b += t(835, 296, "3 · watch «gateway|passing» → render + SIGHUP", size=10.5, fill=TEAL)
    xs = (120, 470, 820)
    for k, x in enumerate(xs):
        b += comp(x, 470, 250, 70, f"gateway-{k + 1}", "", title_size=14)
        b += sub(x + 30, 560, 190, 30, f"gateway-{k + 1}-reg (sidecar)", TEAL)
        b += arrow([(510, 330), (510, 400), (x + 125, 400), (x + 125, 470)], "https")
        b += arrow([(x + 220, 575), (x + 270, 575), (x + 270, 380), (1040, 380), (1040, 294)], "discovery", "", width=1.6)
        b += arrow([(1260, 294), (1260, 440), (x + 230, 440), (x + 230, 470)], "discovery", "", width=1.6)
    b += t(1048, 372, "1 · registro (PUT /v1/agent/service/register, mTLS)", size=10.5, fill=TEAL, anchor="start")
    b += t(1252, 432, "2 · health check HTTPS /healthz · cada 2 s · timeout 1 s", size=10.5, fill=TEAL, anchor="end")
    b += f'<rect x="470" y="470" width="250" height="70" fill="none" stroke="{RED}" stroke-width="2.5" stroke-dasharray="7 4"/>'
    b += deny(595, 455)
    b += t(475, 534, "stop (caída) o pause (colgada) → critical", size=10.5, fill=RED, anchor="start")
    b += note(1200, 470, 280, 210, "Medido (2026-12-14)", [
        "Caída: critical en 3,6 s, fuera del", "upstream en 3,7 s; 0 errores en", "2 222 peticiones (9 reintentadas)",
        "Colgada: critical en 6,3 s; 4 × 504", "en 1 802 (0,22 %), ya en curso", "Reincorporación: 1,9–2,8 s",
        "Reparto al volver: 161/166/168"], size=11)
    b += note(20, 640, 1160, 110, "Por qué hace falta Consul y no basta el balanceador", [
        "Con la réplica colgada el kernel sigue aceptando el TCP: nginx no puede ver la falla (detección pasiva). El health check de Consul",
        "usa timeout, así que detecta procesos caídos y colgados, retira la instancia del upstream y la reincorpora sola cuando vuelve.",
        "Lo mismo aplica a lb-identity delante de identity-1..3."], size=11.5)
    b += legend(20, 780, 1460, [("https", "HTTPS · mTLS"), ("discovery", "Registro, health check y watch"), ("new", "Nuevo en P4"),
                                ("deny", "Réplica en critical")], cols=4)
    return svg(W, H + 20, "espivota · Escenario C2: Service Discovery con Consul (Prototipo 4)", b)


# --------------------------------------------------------------------------------------------- C3
def cluster() -> str:
    H = 860
    pubs = (("Ballot", "votes.cast"), ("Election", "election.*"), ("Tally", "tally.completed"))
    subs = (("Analytics", ""), ("Notifications", ""), ("Gateway ×3", "invalidación de caché"))
    for k, (n, e) in enumerate(pubs):
        b0 = comp(60 + k * 240, 80, 210, 60, n, e, title_size=14)
        b = b0 if k == 0 else b + b0
    for k, (n, e) in enumerate(subs):
        b += comp(790 + k * 220, 80, 200, 60, n, e, title_size=14)
    b += zone(60, 200, 1380, 330, "Clúster RabbitMQ · mq-cluster-net (Erlang 4369/25672) · cookie común · classic_config", NEW)
    xs = (110, 590, 1070)
    for k, x in enumerate(xs):
        b += comp(x, 250, 320, 220, f"rabbitmq-{k + 1}", "", new=True, title_top=True)
        role = "líder" if k == 0 else "seguidor"
        b += sub(x + 20, 300, 280, 36, f"votes.cast.analytics · {role}", NEW if k == 0 else "#555")
        b += sub(x + 20, 346, 280, 36, f"election.events.* · {'seguidor' if k else 'seguidor'}", "#555")
        b += sub(x + 20, 392, 280, 36, "… 13 colas quórum", "#555")
        b += t(x + 160, 452, f"volumen rabbitmq-{k + 1}-data", size=10.5, fill="#666")
    b += conn([(430, 360), (590, 360)], "erlang", "réplica Raft", lx=510, ly=352, ports=False, label_anchor="middle")
    b += conn([(910, 360), (1070, 360)], "erlang", "réplica Raft", lx=990, ly=352, ports=False, label_anchor="middle")
    b += f'<rect x="590" y="250" width="320" height="220" fill="none" stroke="{RED}" stroke-width="3" stroke-dasharray="8 5"/>'
    b += deny(750, 492)
    b += t(764, 496, "docker compose kill rabbitmq-2 → la cola conserva mayoría 2/3", size=11, fill=RED, anchor="start")
    for k in range(3):
        b += arrow([(165 + k * 240, 140), (165 + k * 240, 200)], "amqp", "", width=2)
        b += arrow([(890 + k * 220, 200), (890 + k * 220, 140)], "amqp", "", width=2)
    b += t(72, 238, "publicadores: lista de URLs AMQP, confirms y event_id estable; si el nodo cae, siguiente URL (backoff 0,5–5 s)",
           size=10.5, fill=ORANGE, anchor="start")
    b += t(1428, 238, "consumidores: rotan de nodo y vuelven a declarar la topología", size=10.5, fill=ORANGE, anchor="end")
    b += note(60, 560, 700, 160, "Tácticas", [
        "Redundancia activa: tres nodos atienden y cada cola tiene una réplica por nodo",
        "Detección: healthcheck por nodo; el cierre de la conexión AMQP avisa al cliente",
        "Conmutación por error en el cliente: lista de URLs, mismo sobre y espera del confirm",
        "Idempotencia: Analytics deduplica por event_id · Recuperación: el nodo vuelve y sincroniza"], size=11.5)
    b += note(780, 560, 660, 160, "Medida esperada y verificación", [
        "0 votes.cast perdidos con un nodo caído (aceptadas − contadas = 0)",
        "Con dos nodos caídos no hay mayoría: el publicador no recibe confirm y",
        "lo registra (0 confirmaciones falsas)",
        "Corridas baseline · one-down · two-down (run-all.sh)"], size=11.5)
    b += legend(20, 760, 1460, [("amqp", "AMQP (publicar / consumir)"), ("erlang", "Distribución Erlang / Raft"),
                                ("new", "Nuevo en P4"), ("deny", "Nodo caído")], cols=4)
    return svg(W, H, "espivota · Escenario C3: Cluster de RabbitMQ con colas quórum (Prototipo 4)", b)


# --------------------------------------------------------------------------------------------- Interop
def interop() -> str:
    H = 880
    b = comp(60, 80, 230, 60, "Administrador", "cliente de la API (JWT admin)", title_size=14)
    b += comp(360, 80, 380, 60, "WAF → lb-gateway → API Gateway", "ruta admin · JWT · sesión · rol · catálogo", title_size=13.5)
    b += arrow([(290, 110), (360, 110)], "https", "", lx=300, ly=100)
    b += t(325, 100, "HTTPS", size=10, fill=GREEN)
    b += t(560, 170, "POST /api/interop/elections/{id}/census-import  {codigo_padron}", size=11, fill=GREEN, anchor="start")
    b += arrow([(550, 140), (550, 230)], "https", "mTLS (gw-interop-net) · reenvía el token del admin", lx=560, ly=206)
    b += zone(200, 230, 700, 300, "interop-adapter · Adapter + Anti-Corruption Layer", NEW)
    b += sub(230, 270, 300, 40, "API REST/JSON (OpenAPI 3.1)", NEW)
    b += sub(570, 270, 300, 40, "importer.py · orquesta", NEW)
    b += sub(230, 340, 300, 54, "translator.py · ciudadano → votante", NEW)
    b += sub(570, 340, 300, 54, "validación en la frontera", NEW)
    b += lines(580, 410, ["documento 6–12 dígitos · sin duplicados", "defusedxml (sin XXE) · límite de tamaño"], size=10, fill="#555")
    b += sub(230, 440, 300, 54, "registry_client.py · SOAP 1.1 / XML", MAGENTA)
    b += sub(570, 440, 300, 54, "identity_client.py · REST/JSON", GREEN)
    b += arrow([(530, 290), (570, 290)], "plain", "")
    b += comp(1050, 400, 380, 110, "Registro externo de ciudadanos", ["sistema de terceros (simulado: soap-registry)",
                                                                      "WSDL: GET /soap?wsdl · ConsultarPadron"], dashed=True, title_size=14,
              sub_size=11)
    b += arrow([(380, 494), (380, 560), (1240, 560), (1240, 510)], "soap", "ConsultarPadron(codigoPadron) · SOAP/XML · mTLS (registry-net)",
               lx=640, ly=552)
    b += comp(1050, 230, 380, 110, "Identity (identity-1..3)", ["GET/POST /users", "GET/POST/PATCH /elections/{id}/voters"], title_size=14,
              sub_size=11)
    b += arrow([(870, 467), (960, 467), (960, 285), (1050, 285)], "https", "REST/JSON · mTLS (interop-net)", lx=968, ly=380)
    b += t(968, 396, "aplica users:write y census:write", size=10, fill=GREEN, anchor="start")
    b += db(1170, 120, 140, 70, "Auth DB · Census", "")
    b += arrow([(1240, 230), (1240, 190)], "db", "")
    b += note(60, 600, 660, 180, "Mapeo de respuestas (el vocabulario SOAP no sale del Adapter)", [
        "Padrón válido → 200 con reporte (documentos enmascarados ****5678)",
        "Fault «Padrón no encontrado» → 422 roll_not_found",
        "XML mal formado, Fault de servidor o fuera de contrato → 502 registry_error",
        "Registro caído o timeout (5 s) → 503 registry_unavailable",
        "Identity 401/403/404 → se propaga (sin privilegios propios)"], size=11.5)
    b += note(740, 600, 700, 180, "Medido (verify_interop.py · 17/17)", [
        "5 ciudadanos procesados en 55–390 ms; 4 inscritos, 1 no habilitado, 1 rechazado",
        "Repetir la importación: 0 duplicados (idempotente)",
        "El ciudadano importado vota de punta a punta (token ciego + papeleta)",
        "Un votante no puede importar (403); código malicioso → 403 del WAF",
        "0 líneas cambiadas en Identity y en el registro"], size=11.5)
    b += legend(20, 800, 1460, [("https", "HTTPS · REST/JSON · mTLS"), ("soap", "SOAP/XML · mTLS"), ("db", "Driver de BD"),
                                ("external", "Sistema externo"), ("new", "Nuevo en P4")], cols=5)
    return svg(W, H, "espivota · Escenario de interoperabilidad: importación del padrón desde un registro SOAP (Prototipo 4)", b)

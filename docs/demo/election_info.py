#!/usr/bin/env python3
"""Muestra toda la información de una elección, consultando cada servicio por el Gateway.

Busca la elección por nombre en Identity y reúne:
  - Identity:      datos de la urna, estado y padrón electoral
  - Ballot:        parámetros públicos y conteo de papeletas recibidas
  - Tally:         escrutinio oficial (si ya se lanzó)
  - Analytics:     informe, resultados y participación (servicio en Rust)
  - Notifications: notificaciones generadas por la elección

Uso:
    python3 docs/demo/election_info.py --name "Prueba"
    python3 docs/demo/election_info.py --name e2e            # coincidencia parcial
    python3 docs/demo/election_info.py --id 12 --json        # volcado JSON completo

Solo usa la biblioteca estándar. Necesita el stack levantado (docker compose up).
"""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone


class Gateway:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.token = None

    def call(self, method, path, body=None, auth=True):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base_url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if auth and self.token:
            request.add_header("Authorization", "Bearer " + self.token)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        except urllib.error.URLError as error:
            sys.exit(f"No se pudo conectar con el Gateway en {self.base_url}: {error.reason}")
        try:
            payload = json.loads(raw) if raw else None
        except ValueError:
            payload = raw.decode(errors="replace")
        return status, payload

    def get(self, path, auth=True):
        return self.call("GET", path, auth=auth)

    def login(self, username, password, mfa_code):
        status, challenge = self.call("POST", "/api/auth/login",
                                      {"username": username, "password": password}, auth=False)
        if status != 200 or not isinstance(challenge, dict) or "challenge_id" not in challenge:
            sys.exit(f"Login falló ({status}): {challenge}")
        status, session = self.call("POST", "/api/auth/login/mfa",
                                    {"challenge_id": challenge["challenge_id"], "code": mfa_code}, auth=False)
        if status != 200 or not isinstance(session, dict) or "access_token" not in session:
            sys.exit(f"MFA falló ({status}): {session}")
        self.token = session["access_token"]


def ok(status, payload):
    """Devuelve el cuerpo si la respuesta fue 2xx; si no, un dict con el error."""
    if 200 <= status < 300:
        return payload
    code = payload.get("error") if isinstance(payload, dict) else payload
    if isinstance(code, dict):
        code = code.get("code") or code.get("message")
    return {"_error": code or "error", "_status": status}


def find_election(gateway, name, election_id):
    status, elections = gateway.get("/api/elections")
    if status != 200 or not isinstance(elections, list):
        sys.exit(f"No se pudo listar las elecciones ({status}): {elections}")
    if election_id is not None:
        matches = [e for e in elections if str(e["id"]) == str(election_id)]
    else:
        wanted = name.casefold()
        matches = [e for e in elections if e["name"].casefold() == wanted]
        if not matches:
            matches = [e for e in elections if wanted in e["name"].casefold()]
    if not matches:
        sys.exit(f"No hay ninguna elección que coincida con {name or election_id!r}.")
    if len(matches) > 1:
        print(f"Hay {len(matches)} elecciones que coinciden con {name!r}; usa --id para elegir una:\n")
        for e in matches:
            print(f"  --id {e['id']:<4} {e['status']:<8} {e['name']}")
        sys.exit(2)
    return matches[0]


def collect(gateway, election):
    eid = str(election["id"])
    quoted = urllib.parse.quote(eid, safe="")
    data = {"election": election}
    data["status"] = ok(*gateway.get(f"/api/elections/{quoted}/status"))
    data["parameters"] = ok(*gateway.get(f"/api/elections/{quoted}/parameters"))
    data["voters"] = ok(*gateway.get(f"/api/identity/elections/{quoted}/voters"))
    users = ok(*gateway.get("/api/auth/users"))
    data["usernames"] = {str(u["id"]): u["username"] for u in users} if isinstance(users, list) else {}
    data["ballot_results"] = ok(*gateway.get(f"/api/ballots/elections/{quoted}/results", auth=False))
    data["tally"] = ok(*gateway.get(f"/api/tally/elections/{quoted}"))
    data["analytics"] = ok(*gateway.get(f"/api/analytics/elections/{quoted}"))
    data["turnout"] = ok(*gateway.get(f"/api/analytics/elections/{quoted}/turnout"))
    notifications = ok(*gateway.get("/api/notifications?recipientId=broadcast&limit=500"))
    marker = f'"{eid}"'
    data["notifications"] = ([n for n in notifications if marker in n.get("body", "")]
                             if isinstance(notifications, list) else notifications)
    return data


# --- Presentación -------------------------------------------------------------

def heading(title):
    print(f"\n\033[1m== {title} ==\033[0m")


def failed(section):
    if isinstance(section, dict) and "_error" in section:
        print(f"  (sin datos: {section['_error']}, HTTP {section['_status']})")
        return True
    return False


def epoch(value):
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (TypeError, ValueError):
        return value


def pct(value):
    return "—" if value is None else f"{value * 100:.1f} %"


def results_table(rows):
    total = sum(r.get("votes", 0) for r in rows) or 1
    width = max((len(r["option"]) for r in rows), default=6)
    for r in rows:
        votes = r.get("votes", 0)
        bar = "█" * round(20 * votes / total)
        print(f"  {r['option']:<{width}}  {votes:>5}  {bar}")


def show(data):
    e, eid = data["election"], str(data["election"]["id"])
    heading(f"Elección {eid}: {e['name']}")
    print(f"  Estado:     {e['status']}")
    print(f"  Apertura:   {e['starts_at']}")
    print(f"  Cierre:     {e['ends_at']}")
    print(f"  Creada:     {e['created_at']}")

    heading("Estado por servicio (Identity + Ballot)")
    if not failed(data["status"]):
        s = data["status"]
        print(f"  Identity: {s.get('identity_status')}   Ballot: {s.get('ballot_status')}   "
              f"Papeletas recibidas: {s.get('total_ballots')}")

    heading("Parámetros públicos de la urna")
    if not failed(data["parameters"]):
        p = data["parameters"]
        print(f"  Opciones:        {', '.join(p.get('options', []))}")
        print(f"  Ventana:         {epoch(p.get('opens_at'))} → {epoch(p.get('closes_at'))}")
        key = p.get("encryption_public_key") or ""
        print(f"  Llave de urna:   {key[:40]}… ({len(key)} caracteres)")
        token_key = p.get("token_key") or {}
        signature = p.get("signature") or {}
        print(f"  Llave de token:  kid {token_key.get('kid')} (firma ciega RSABSSA)")
        print(f"  Firma de parámetros: {signature.get('algorithm')} (key_id {signature.get('key_id')})")

    heading("Padrón electoral")
    if not failed(data["voters"]):
        voters = data["voters"]
        eligible = sum(1 for v in voters if v.get("is_eligible"))
        voted = sum(1 for v in voters if v.get("has_voted"))
        print(f"  Inscritos: {len(voters)}   Elegibles: {eligible}   Marcados como votantes: {voted}")
        for v in voters:
            name = data["usernames"].get(str(v["user_id"]), f"usuario {v['user_id']}")
            flags = ("elegible" if v.get("is_eligible") else "no elegible") + (", votó" if v.get("has_voted") else "")
            print(f"    - {name:<12} ({flags})")

    heading("Conteo de Ballot (papeletas en claro)")
    if not failed(data["ballot_results"]):
        b = data["ballot_results"]
        print(f"  Papeletas: {b.get('total_ballots')}   No legibles en claro: {b.get('invalid_ballots')}")
        results_table(b.get("results", []))

    heading("Escrutinio oficial (Tally)")
    if not failed(data["tally"]):
        t = data["tally"]
        print(f"  Papeletas: {t.get('total_ballots')}   Inválidas: {t.get('invalid_ballots')}   "
              f"Escrutada: {t.get('tallied_at')}")
        results_table(t.get("results", []))

    heading("Analytics (servicio en Rust)")
    if not failed(data["analytics"]):
        a = data["analytics"]
        totals, rates, outcome = a.get("totals", {}), a.get("rates", {}), a.get("outcome") or {}
        print(f"  Estado: {a.get('status')}   Ganador: {outcome.get('winner')}   Empate: {outcome.get('tie')}")
        print(f"  Válidas: {totals.get('valid_ballots')}   Inválidas: {totals.get('invalid_ballots')}   "
              f"Blancas: {totals.get('blank_ballots')}")
        print(f"  Participación: {pct(rates.get('turnout'))}   Válidos: {pct(rates.get('valid'))}")
        for r in a.get("results", []):
            print(f"    #{r.get('rank')} {r['option']:<20} {r['votes']:>5} votos  {pct(r.get('share_of_valid'))} de los válidos")
    if not isinstance(data["turnout"], dict) or "_error" not in data["turnout"]:
        t = data["turnout"]
        peak = t.get("peak") or {}
        print(f"  Hora pico: {peak.get('start')} ({peak.get('ballots')} papeletas)   "
              f"Coincide con Tally: {t.get('matches_tally')}")

    heading("Notificaciones")
    if not failed(data["notifications"]):
        if not data["notifications"]:
            print("  (ninguna)")
        for n in data["notifications"]:
            print(f"  {n.get('createdAt', '')[:19]}  {n.get('eventType'):<16} {n.get('title')}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Muestra toda la información de una elección.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--name", "-n", help="nombre de la elección (exacto o parcial, sin distinguir mayúsculas)")
    target.add_argument("--id", help="ID de la elección")
    parser.add_argument("--gateway", default="http://localhost:8088", help="URL del API Gateway")
    parser.add_argument("--user", default="admin1", help="usuario administrador (por defecto admin1)")
    parser.add_argument("--password", default="prueba123")
    parser.add_argument("--mfa", default="123456", help="código MFA")
    parser.add_argument("--json", action="store_true", help="imprime todos los datos en JSON")
    args = parser.parse_args()

    gateway = Gateway(args.gateway)
    gateway.login(args.user, args.password, args.mfa)
    election = find_election(gateway, args.name, args.id)
    data = collect(gateway, election)
    if args.json:
        data.pop("usernames", None)
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        show(data)


if __name__ == "__main__":
    main()

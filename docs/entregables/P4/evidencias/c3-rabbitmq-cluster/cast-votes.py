"""Carga de votos real para la evidencia C3 (clúster RabbitMQ).

Crea una urna, usuarios votantes y su inscripción en el padrón, y luego emite
papeletas cifradas por el flujo real (token ciego + RSA-OAEP/A256GCM) a través
del WAF y el Gateway. Cada petición se registra en un CSV para poder comparar
los votos aceptados por Ballot con los `votes.cast` que Analytics llegó a contar.

Modos (se ejecutan en pasos para poder tumbar un nodo entre ellos):

    # 1. Antes de la falla: urna + N usuarios + padrón
    python cast-votes.py --prepare --label one-down --votes 40 --out results/run1

    # 2. Durante la falla: emite las N papeletas
    python cast-votes.py --cast --label one-down --out results/run1

    # 3. Tras recuperar: cuántos votos cuenta Analytics
    python cast-votes.py --measure --label one-down --out results/run1

Variables:
    VOTACIONES_TLS_CA_FILE  CA de desarrollo para verificar el WAF (opcional).
    C3_GATEWAY              URL del Gateway/WAF (por defecto https://localhost:8088).

Requiere el mismo entorno que `docs/demo/e2e_vote.py`: el paquete `cryptography`
y `identity/tests/rsabssa_client.py`.
"""
import argparse
import base64
import csv
import json
import os
import secrets
import ssl
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "identity", "tests"))
import rsabssa_client as rsabssa  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

GATEWAY = os.environ.get("C3_GATEWAY", "https://localhost:8088")
TLS_CA_FILE = os.environ.get("VOTACIONES_TLS_CA_FILE")
TLS_CONTEXT = ssl.create_default_context(cafile=TLS_CA_FILE) if TLS_CA_FILE else None
PASSWORD = "prueba123"
MFA_CODE = "123456"
OPTIONS = ["candidata-1", "candidato-2", "voto-en-blanco"]


def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def ub64u(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def call(method, path, body=None, token=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(GATEWAY + path, data=data, method=method)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=TLS_CONTEXT) as response:
            raw, status = response.read(), response.status
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
    except Exception as error:  # timeouts y cortes de red también son resultados
        return 0, {"error": str(error)}
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = raw.decode(errors="replace")
    return status, parsed


def login(username):
    status, challenge = call("POST", "/api/auth/login", {"username": username, "password": PASSWORD})
    if status != 200:
        raise RuntimeError(f"login {username}: {status} {challenge}")
    status, token = call(
        "POST",
        "/api/auth/login/mfa",
        {"challenge_id": challenge["challenge_id"], "code": MFA_CODE},
    )
    if status != 200:
        raise RuntimeError(f"mfa {username}: {status} {token}")
    return token["access_token"]


def prepare(label, votes, out):
    admin = login("admin1")
    status, me = call("GET", "/api/auth/me", token=admin)
    if status != 200:
        raise RuntimeError(f"/api/auth/me: {status} {me}")

    urn = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = urn.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    urn_path = os.path.join(out, f"{label}.urn.pem")
    with open(urn_path, "w", encoding="utf-8") as handle:
        handle.write(pem)

    spki = urn.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    now = int(time.time())
    election_name = f"C3 {label} {now}"
    status, election = call(
        "POST",
        "/api/elections",
        {
            "name": election_name,
            "options": OPTIONS,
            "encryption_public_key": b64u(spki),
            "opens_at": now - 60,
            "closes_at": now + 6 * 3600,
            "open": True,
        },
        admin,
    )
    if status not in (200, 201):
        raise RuntimeError(f"create election: {status} {election}")
    election_id = election["election_id"]

    stamp = secrets.token_hex(4)
    voters = []
    for index in range(1, votes + 1):
        username = f"c3-{label}-{stamp}-{index}"
        status, created = call(
            "POST",
            "/api/auth/users",
            {"username": username, "password": PASSWORD, "role": "voter"},
            admin,
        )
        if status not in (200, 201):
            raise RuntimeError(f"create user {username}: {status} {created}")
        status, enrollment = call(
            "POST",
            f"/api/identity/elections/{election_id}/voters",
            {"user_id": created["id"]},
            admin,
        )
        if status not in (200, 201):
            raise RuntimeError(f"enroll {username}: {status} {enrollment}")
        voters.append({"username": username, "user_id": created["id"]})

    record = {
        "label": label,
        "election_id": election_id,
        "election_name": election_name,
        "gateway": GATEWAY,
        "voters": voters,
        "gateway_admin": "admin1",
        "prepared_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(os.path.join(out, f"{label}.election.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
    print(f"preparada la urna {election_id} con {len(voters)} votantes ({election_name})")


def cast_one(election, voter, token_key, urn_public):
    start = time.monotonic()
    row = {
        "voted_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "username": voter["username"],
        "election_id": election["election_id"],
        "status": 0,
        "elapsed_ms": 0,
        "error": "",
    }
    try:
        token = login(voter["username"])
        election_id = election["election_id"]
        nonce = secrets.token_bytes(32)
        message = rsabssa.TOKEN_DOMAIN + len(election_id.encode()).to_bytes(2, "big") + election_id.encode() + nonce
        prepared = secrets.token_bytes(32) + message
        blinded, inverse = rsabssa.blind(token_key, prepared)
        status, signed = call(
            "POST",
            "/api/identity/tokens/blind",
            {"election_id": election_id, "blinded_token": b64u(blinded)},
            token,
        )
        if status != 200:
            raise RuntimeError(f"blind: {status} {signed}")
        signature = rsabssa.finalize(token_key, prepared, ub64u(signed["blind_signature"]), inverse)
        envelope = b64u(
            json.dumps(
                {
                    "v": 1,
                    "kid": signed["kid"],
                    "election_id": election_id,
                    "nonce": b64u(nonce),
                    "prepared_message": b64u(prepared),
                    "signature": b64u(signature),
                },
                separators=(",", ":"),
            ).encode()
        )

        aes = AESGCM.generate_key(256)
        nonce12 = secrets.token_bytes(12)
        wrapped = urn_public.encrypt(
            aes,
            padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None),
        )
        ciphertext = json.dumps(
            {
                "alg": "RSA-OAEP-256+A256GCM",
                "key": b64u(wrapped),
                "nonce": b64u(nonce12),
                "ciphertext": b64u(AESGCM(aes).encrypt(nonce12, OPTIONS[0].encode(), None)),
            }
        ).encode()
        status, response = call(
            "POST",
            "/api/ballots",
            {
                "election_id": election_id,
                "token": envelope,
                "encrypted_vote": b64u(ciphertext),
                "proof": b64u(b"stub-benaloh-proof"),
            },
            timeout=30,
        )
        row["status"] = status
        if status not in (200, 201):
            row["error"] = json.dumps(response)[:300]
    except Exception as error:  # se registra y la corrida continúa
        row["error"] = str(error)[:300]
    row["elapsed_ms"] = round((time.monotonic() - start) * 1000)
    return row


def cast(label, out, concurrency):
    with open(os.path.join(out, f"{label}.election.json"), encoding="utf-8") as handle:
        election = json.load(handle)

    status, parameters = call("GET", f"/api/ballots/elections/{election['election_id']}/parameters")
    if status != 200:
        raise RuntimeError(f"parameters: {status} {parameters}")
    token_key = serialization.load_der_public_key(ub64u(parameters["token_keys"][0]["public_key_der"]))
    urn_public = serialization.load_der_public_key(ub64u(parameters["encryption_public_key"]))

    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        rows = list(
            pool.map(
                lambda voter: cast_one(election, voter, token_key, urn_public),
                election["voters"],
            )
        )
    elapsed = round(time.monotonic() - started, 3)

    csv_path = os.path.join(out, f"{label}.cast.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    accepted = sum(1 for row in rows if row["status"] in (200, 201))
    summary = {
        "label": label,
        "election_id": election["election_id"],
        "requests": len(rows),
        "accepted": accepted,
        "rejected": len(rows) - accepted,
        "elapsed_s": elapsed,
        "status": {str(code): sum(1 for row in rows if row["status"] == code) for code in {row["status"] for row in rows}},
        "p50_ms": _percentile([row["elapsed_ms"] for row in rows], 50),
        "p95_ms": _percentile([row["elapsed_ms"] for row in rows], 95),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(os.path.join(out, f"{label}.cast.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print(
        f"{label}: {accepted}/{len(rows)} papeletas aceptadas en {elapsed}s "
        f"(p50 {summary['p50_ms']} ms, p95 {summary['p95_ms']} ms)"
    )


def _percentile(values, percentile):
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(percentile / 100 * len(ordered) + 0.5)) - 1))
    return ordered[index]


def measure(label, out, timeout):
    with open(os.path.join(out, f"{label}.election.json"), encoding="utf-8") as handle:
        election = json.load(handle)
    token = login("votante1")
    deadline = time.monotonic() + timeout
    seen = 0
    polls = []
    while True:
        status, participation = call(
            "GET",
            f"/api/analytics/elections/{election['election_id']}/participation",
            token=token,
        )
        if status == 200:
            # El endpoint de participación devuelve el conteo en `ballots_received`.
            seen = participation.get("ballots_received", participation.get("total_ballots", 0))
            polls.append(seen)
        elif status not in (404, 503):
            polls.append(f"{status}: {participation}")
        if time.monotonic() >= deadline:
            break
        time.sleep(2)
    result = {
        "label": label,
        "election_id": election["election_id"],
        "analytics_total_ballots": seen,
        "polls": polls[-5:],
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(os.path.join(out, f"{label}.measure.json"), "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print(f"{label}: Analytics cuenta {seen} papeletas para {election['election_id']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--cast", action="store_true")
    mode.add_argument("--measure", action="store_true")
    parser.add_argument("--label", required=True)
    parser.add_argument("--votes", type=int, default=40)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--out", default=".")
    parser.add_argument("--timeout", type=int, default=90, help="segundos de espera al medir Analytics")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    if args.prepare:
        prepare(args.label, args.votes, args.out)
    elif args.cast:
        cast(args.label, args.out, args.concurrency)
    else:
        measure(args.label, args.out, args.timeout)


if __name__ == "__main__":
    main()

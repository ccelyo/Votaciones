"""Evidencia del escenario de interoperabilidad (Prototipo 4).

Registro externo SOAP/XML (soap-registry) -> interop-adapter (Adapter / ACL) -> Identity
(REST/JSON), todo a través del WAF y el Gateway, y el votante importado vota.

Uso (desde la raíz del repo, con el stack levantado):
    VOTACIONES_TLS_CA_FILE=.dev-certs/ca-public/ca.crt python3 docs/p4-interoperability/verify_interop.py [GATEWAY]
"""
import base64, json, os, secrets, ssl, sys, time, urllib.error, urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "identity", "tests"))
import rsabssa_client as rsabssa  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

GW = sys.argv[1] if len(sys.argv) > 1 else "https://localhost:8088"
CA = os.environ.get("VOTACIONES_TLS_CA_FILE")
CTX = ssl.create_default_context(cafile=CA) if CA else None
ROLL = "PADRON-2026-CONSEJO"
PASSED = FAILED = 0


def b64u(b): return base64.urlsafe_b64encode(b).rstrip(b"=").decode()
def ub64u(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    started = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    ms = round((time.monotonic() - started) * 1000)
    try:
        return code, (json.loads(raw) if raw else None), ms
    except ValueError:
        return code, raw.decode(errors="replace"), ms


def check(ok, message):
    global PASSED, FAILED
    PASSED, FAILED = PASSED + ok, FAILED + (not ok)
    print(f"  [{'OK' if ok else 'FALLA'}] {message}")


def login(user):
    _, c, _ = call("POST", "/api/auth/login", {"username": user, "password": "prueba123"})
    _, t, _ = call("POST", "/api/auth/login/mfa", {"challenge_id": c["challenge_id"], "code": "123456"})
    return t["access_token"]


print("1. Preparación: el administrador crea una elección abierta")
admin = login("admin1")
urn = rsa.generate_private_key(public_exponent=65537, key_size=2048)
spki = urn.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
now = int(time.time())
code, election, _ = call("POST", "/api/elections", {"name": f"Interop {now}", "options": ["si", "no"],
                         "encryption_public_key": b64u(spki), "opens_at": now - 60, "closes_at": now + 3600, "open": True}, admin)
check(code == 201, f"POST /api/elections -> {code}")
eid = election["election_id"]

print(f"2. Importación del padrón {ROLL} (SOAP/XML -> Adapter -> REST/JSON)")
code, report, ms = call("POST", f"/api/interop/elections/{eid}/census-import", {"codigo_padron": ROLL}, admin)
print("     " + json.dumps(report, ensure_ascii=False))
check(code == 200, f"POST /api/interop/elections/{eid}/census-import -> {code} en {ms} ms")
check(report.get("recibidos") == 5, "5 ciudadanos recibidos del registro externo")
check(report.get("inscritos") == 4, "4 inscritos en el padrón de Espivota")
check(report.get("no_habilitados") == 1, "1 inscrito como no elegible (habilitado=false en el registro)")
check([r["documento"] for r in report.get("rechazados", [])] == ["****C-99"],
      "1 rechazado por documento inválido, con el documento enmascarado")
check("Rojas" not in json.dumps(report) and "1012345678" not in json.dumps(report),
      "el reporte no expone nombres ni documentos completos")

print("3. Idempotencia: repetir la importación no duplica nada")
code, again, _ = call("POST", f"/api/interop/elections/{eid}/census-import", {"codigo_padron": ROLL}, admin)
check(code == 200 and again["inscritos"] == 0 and again["ya_inscritos"] == 4 and again["cuentas_creadas"] == 0,
      f"segunda importación: inscritos={again.get('inscritos')} ya_inscritos={again.get('ya_inscritos')} cuentas_creadas={again.get('cuentas_creadas')}")
code, voters, _ = call("GET", f"/api/identity/elections/{eid}/voters", token=admin)
check(code == 200 and len(voters) == 4, f"el padrón de la elección tiene {len(voters)} votantes")

print("4. El votante importado vota (token ciego + papeleta cifrada anónima)")
voter = login("ciudadano-1012345678")
code, elig, _ = call("GET", f"/api/identity/elections/{eid}/eligibility", token=voter)
check(code == 200, f"ciudadano-1012345678 inicia sesión y consulta su elegibilidad -> {code} {elig}")
_, params, _ = call("GET", f"/api/ballots/elections/{eid}/parameters")
token_pub = serialization.load_der_public_key(ub64u(params["token_keys"][0]["public_key_der"]))
nonce = secrets.token_bytes(32)
msg = rsabssa.TOKEN_DOMAIN + len(eid.encode()).to_bytes(2, "big") + eid.encode() + nonce
prepared = secrets.token_bytes(32) + msg
blinded, inv = rsabssa.blind(token_pub, prepared)
code, bs, _ = call("POST", "/api/identity/tokens/blind", {"election_id": eid, "blinded_token": b64u(blinded)}, voter)
check(code == 200, f"firma ciega del token -> {code}")
sig = rsabssa.finalize(token_pub, prepared, ub64u(bs["blind_signature"]), inv)
envelope = b64u(json.dumps({"v": 1, "kid": bs["kid"], "election_id": eid, "nonce": b64u(nonce),
                            "prepared_message": b64u(prepared), "signature": b64u(sig)}, separators=(",", ":")).encode())
urn_pub = serialization.load_der_public_key(ub64u(params["encryption_public_key"]))
aes, n12 = AESGCM.generate_key(256), secrets.token_bytes(12)
wrapped = urn_pub.encrypt(aes, padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
ct = json.dumps({"alg": "RSA-OAEP-256+A256GCM", "key": b64u(wrapped), "nonce": b64u(n12),
                 "ciphertext": b64u(AESGCM(aes).encrypt(n12, b"si", None))}).encode()
code, receipt, _ = call("POST", "/api/ballots", {"election_id": eid, "token": envelope,
                                                "encrypted_vote": b64u(ct), "proof": b64u(b"stub-benaloh-proof")})
check(code == 201 and "receipt" in (receipt or {}), f"POST /api/ballots -> {code} (recibo emitido)")

print("5. El ciudadano no habilitado en el registro no obtiene token")
blocked = login("ciudadano-1045678901")
blinded2, _ = rsabssa.blind(token_pub, secrets.token_bytes(32) + msg)
code, body, _ = call("POST", "/api/identity/tokens/blind", {"election_id": eid, "blinded_token": b64u(blinded2)}, blocked)
check(code in (403, 409), f"ciudadano-1045678901: firma ciega -> {code} {body}")

print("6. Errores y seguridad del Adapter")
code, body, _ = call("POST", f"/api/interop/elections/{eid}/census-import", {"codigo_padron": ROLL}, voter)
check(code == 403, f"un votante no puede importar -> {code}")
code, body, _ = call("POST", f"/api/interop/elections/{eid}/census-import", {"codigo_padron": "NO-EXISTE"}, admin)
check(code == 422 and (body or {}).get("error", {}).get("code") == "roll_not_found", f"padrón desconocido en el registro -> {code} {body}")
code, body, _ = call("POST", f"/api/interop/elections/{eid}/census-import", {"codigo_padron": "x' OR 1=1"}, admin)
check(code in (403, 422), f"código de padrón malicioso -> {code} (WAF o validación del contrato)")
code, body, _ = call("POST", "/api/interop/elections/999999/census-import", {"codigo_padron": ROLL}, admin)
check(code == 404, f"elección inexistente -> {code}, sin crear cuentas")

print(f"\nResumen: {PASSED} correctas, {FAILED} fallidas")
sys.exit(1 if FAILED else 0)

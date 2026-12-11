"""Lanzador con mTLS: `python run.py` (Adapter, 8000) o `python run.py registry` (mock SOAP, 8443)."""

import os
import ssl
import sys

import uvicorn


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "adapter"
    if target == "registry":
        app, port, prefix = "registry_mock.main:app", 8443, "REGISTRY_"
    else:
        app, port, prefix = "app.main:app", 8000, "INTEROP_"
    tls = {}
    if os.environ.get(f"{prefix}TLS_REQUIRED", "true") == "true":
        tls = {
            "ssl_certfile": os.environ[f"{prefix}TLS_CERT_FILE"],
            "ssl_keyfile": os.environ[f"{prefix}TLS_KEY_FILE"],
            "ssl_ca_certs": os.environ[f"{prefix}TLS_CA_FILE"],
            "ssl_cert_reqs": ssl.CERT_REQUIRED,
        }
    uvicorn.run(app, host="0.0.0.0", port=port, **tls)


if __name__ == "__main__":
    main()

"""Regenera contracts/openapi.json (contrato publicado del Adapter): `uv run python export_openapi.py`."""

import json
from pathlib import Path

from app.config import Settings
from app.main import create_app

CONTRACT = Path(__file__).parent / "contracts" / "openapi.json"


def generate() -> str:
    spec = create_app(Settings(tls_required=False)).openapi()
    # Ruta pública, tal como la ve un cliente a través del Gateway.
    spec["servers"] = [{"url": "https://localhost:8088/api/interop", "description": "Gateway (detrás del WAF)"}]
    return json.dumps(spec, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    CONTRACT.write_text(generate(), encoding="utf-8")
    print(f"escrito {CONTRACT}")

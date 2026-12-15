#!/usr/bin/env python3
"""Failover del Warm Spare de PostgreSQL (Prototipo 4, escenario C1).

Clústeres: auth (postgres + postgres-replica) y census (postgres-census +
postgres-census-replica). El primario de cada uno está en /ha/<clúster>.primary
(volumen pg-ha-state, ver entrypoint-ha.sh).

Uso (desde la raíz del repo, con el stack levantado):
    python postgres-ha/failover.py status           # rol, réplica y retraso de cada nodo
    python postgres-ha/failover.py auth             # promueve la réplica de Auth
    python postgres-ha/failover.py census           # promueve la réplica de Census
    python postgres-ha/failover.py all              # las dos
    python postgres-ha/failover.py rejoin auth      # devuelve el primario viejo como réplica

El failover es simétrico: siempre promueve el nodo que hoy es réplica. Pasos:
  1. Aislar (fencing): detiene el primario actual si sigue vivo, para que nunca
     haya dos primarios (split-brain).
  2. Registrar el nuevo primario en /ha/<clúster>.primary. Si el nodo viejo vuelve
     a arrancar, su entrypoint lo lee y se reincorpora como réplica (pg_rewind).
  3. Promover la réplica con pg_promote() y esperar a que acepte escrituras.
Identity no se reinicia ni cambia su DATABASE_URL: la URL ya lista los dos nodos
con target_session_attrs=read-write y se reconecta sola al nuevo primario.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

CLUSTERS = {
    "auth": ("postgres", "postgres-replica"),
    "census": ("postgres-census", "postgres-census-replica"),
}


def compose(*args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise RuntimeError(f"docker compose {' '.join(args)}: {proc.stderr.strip()}")
    return proc


def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["docker", *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )


_NAMES: dict[str, str] = {}


def container(service: str) -> str | None:
    """Nombre del contenedor de un nodo. Se pregunta a Compose una sola vez: con todo
    el stack levantado cada `docker compose ...` tarda segundos, y `docker`, décimas."""
    if service not in _NAMES:
        nodes = [n for pair in CLUSTERS.values() for n in pair]
        out = compose("ps", "-a", "--format", "{{.Service}} {{.Name}}", *nodes, check=False).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2:
                _NAMES[parts[0]] = parts[1]
    return _NAMES.get(service)


def running(service: str) -> bool:
    name = container(service)
    return bool(name) and docker("inspect", "-f", "{{.State.Running}}", name).stdout.strip() == "true"


def node_exec(service: str, *cmd: str, timeout: float = 30) -> subprocess.CompletedProcess | None:
    name = container(service)
    if not name:
        return None
    try:
        return docker("exec", name, *cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def sql(service: str, query: str, timeout: float = 30) -> str | None:
    """Ejecuta SQL en un nodo con el usuario y la base de su clúster. None si no responde."""
    script = 'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -XAtqc "$1"'
    proc = node_exec(service, "sh", "-c", script, "_", query, timeout=timeout)
    return proc.stdout.strip() if proc is not None and proc.returncode == 0 else None


def role(service: str) -> str:
    if not running(service):
        return "detenido"
    rec = sql(service, "select pg_is_in_recovery()")
    return {"f": "primario", "t": "réplica"}.get(rec or "", "sin respuesta")


def recorded_primary(cluster: str) -> str | None:
    for node in CLUSTERS[cluster]:
        if running(node):
            proc = node_exec(node, "cat", f"/ha/{cluster}.primary")
            if proc is not None and proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
    return None


def other(cluster: str, node: str) -> str:
    a, b = CLUSTERS[cluster]
    return b if node == a else a


def wait_role(service: str, wanted: str, timeout: float) -> bool:
    want = {"primario": "f", "réplica": "t"}[wanted]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sql(service, "select pg_is_in_recovery()", timeout=10) == want:
            return True
        time.sleep(1)
    return False


def wait_streaming(primary: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sql(primary, "select count(*) from pg_stat_replication where state = 'streaming'") not in (None, "0"):
            return True
        time.sleep(1)
    return False


def failover(cluster: str, log=print) -> float:
    """Promueve la réplica del clúster. Devuelve los segundos que tardó."""
    started = time.monotonic()
    old = recorded_primary(cluster) or CLUSTERS[cluster][0]
    new = other(cluster, old)
    log(f"[{cluster}] primario registrado: {old} · se promueve: {new}")
    if not running(new):
        raise RuntimeError(f"{new} no está corriendo: no hay réplica para promover")
    # 1. Fencing: el primario viejo no puede seguir aceptando escrituras.
    if running(old):
        log(f"[{cluster}] 1/3 aislando {old} (docker stop)")
        docker("stop", container(old))
    else:
        log(f"[{cluster}] 1/3 {old} ya está caído")
    # 2 y 3 en una sola llamada: registrar el nuevo primario ANTES de promover (si
    # el viejo arranca ahora, ya se reincorpora como réplica) y promover.
    # pg_promote(true, 60) espera a que el nodo acepte escrituras.
    log(f"[{cluster}] 2/3 registrando {new} como primario en /ha/{cluster}.primary")
    log(f"[{cluster}] 3/3 promoviendo {new} (pg_promote)")
    script = (
        f'echo {new} > /ha/{cluster}.primary && '
        'PGPASSWORD="$POSTGRES_PASSWORD" psql -h 127.0.0.1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -XAtq '
        '-c "select case when pg_is_in_recovery() then pg_promote(true, 60) else true end"'
    )
    proc = node_exec(new, "sh", "-c", script, timeout=90)
    if proc is None or proc.returncode != 0 or proc.stdout.strip() != "t":
        detail = "" if proc is None else (proc.stderr.strip() or proc.stdout.strip())
        raise RuntimeError(f"no se pudo promover {new}: {detail or 'sin respuesta'}")
    took = time.monotonic() - started
    log(f"[{cluster}] {new} es el nuevo primario ({took:.1f} s). Identity se reconecta sola.")
    return took


def rejoin(cluster: str, log=print) -> None:
    """Arranca el nodo que no es primario; su entrypoint lo reincorpora como réplica."""
    primary = recorded_primary(cluster)
    if not primary:
        raise RuntimeError(f"[{cluster}] no hay primario registrado en marcha")
    standby = other(cluster, primary)
    log(f"[{cluster}] reincorporando {standby} como réplica de {primary}")
    compose("up", "-d", "--no-deps", standby, timeout=300)
    _NAMES.pop(standby, None)  # por si Compose recreó el contenedor
    if not wait_role(standby, "réplica", 180):
        raise RuntimeError(f"{standby} no volvió como réplica (docker compose logs {standby})")
    if not wait_streaming(primary, 60):
        raise RuntimeError(f"{standby} arrancó pero no está replicando")
    log(f"[{cluster}] {standby} replica de nuevo desde {primary}")


def status(log=print) -> None:
    for cluster, nodes in CLUSTERS.items():
        log(f"{cluster}: primario registrado = {recorded_primary(cluster) or '?'}")
        for node in nodes:
            r = role(node)
            extra = ""
            if r == "primario":
                rows = sql(node, "select application_name || ' ' || state || ' (retraso ' || "
                                 "coalesce(pg_wal_lsn_diff(sent_lsn, replay_lsn), 0) || ' bytes)' "
                                 "from pg_stat_replication")
                extra = f" → réplicas: {rows.replace(chr(10), ', ') if rows else 'ninguna'}"
            elif r == "réplica":
                lag = sql(node, "select coalesce(extract(epoch from now() - pg_last_xact_replay_timestamp())::int, 0)")
                extra = f" → última transacción replicada hace {lag} s" if lag is not None else ""
            log(f"  {node:<24} {r}{extra}")


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # consola de Windows (cp1252)
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    try:
        if argv[0] == "status":
            status()
        elif argv[0] == "rejoin":
            for cluster in (CLUSTERS if len(argv) < 2 or argv[1] == "all" else [argv[1]]):
                rejoin(cluster)
        elif argv[0] in CLUSTERS or argv[0] == "all":
            for cluster in (CLUSTERS if argv[0] == "all" else [argv[0]]):
                failover(cluster)
        else:
            print(__doc__)
            return 2
    except (RuntimeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

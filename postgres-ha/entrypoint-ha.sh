#!/bin/sh
# Entrypoint de un nodo PostgreSQL con Warm Spare (Prototipo 4, escenario C1).
#
# Cada clúster (Auth y Census) tiene dos nodos con esta misma imagen. Quién es el
# primario lo dice el archivo /ha/<clúster>.primary, en un volumen que montan los
# dos nodos. Solo lo escriben este script (la primera vez) y postgres-ha/failover.py
# (al promover). Al arrancar:
#
#   - Si el archivo dice que el primario soy yo: arranco como primario. Si mis
#     datos eran de una réplica (se cayó a mitad de un failover), quito
#     standby.signal y arranco promovido.
#   - Si dice que es el otro nodo: arranco como réplica (hot standby) del otro.
#       * Sin datos: copia completa con pg_basebackup.
#       * Con datos de réplica: arranco y sigo replicando.
#       * Con datos de primario (soy el primario viejo que vuelve tras un
#         failover): NO arranco como primario, porque habría dos (split-brain).
#         Me reincorporo como réplica con pg_rewind y, si falla, con una copia
#         completa.
#
# Variables: HA_CLUSTER, HA_NODE, HA_PEER, HA_INITIAL_ROLE (primary|replica),
# HA_REPL_SUBNET, REPLICATION_USER, REPLICATION_PASSWORD, y las POSTGRES_* de la
# imagen oficial. Los nodos se hablan por la red de replicación con el alias
# <nodo>-repl, que solo existe en esa red.
set -eu

: "${HA_CLUSTER:?}" "${HA_NODE:?}" "${HA_PEER:?}" "${HA_REPL_SUBNET:?}"
: "${REPLICATION_PASSWORD:?}" "${POSTGRES_USER:?}" "${POSTGRES_PASSWORD:?}"
HA_INITIAL_ROLE="${HA_INITIAL_ROLE:-replica}"
REPLICATION_USER="${REPLICATION_USER:-replicator}"
POSTGRES_DB="${POSTGRES_DB:-$POSTGRES_USER}"
PGDATA="${PGDATA:-/var/lib/postgresql/data}"
STATE="/ha/$HA_CLUSTER.primary"
PEER_HOST="$HA_PEER-repl"
REPL_CONNINFO="host=$PEER_HOST port=5432 user=$REPLICATION_USER password=$REPLICATION_PASSWORD application_name=$HA_NODE"
SOURCE_CONNINFO="host=$PEER_HOST port=5432 user=$POSTGRES_USER password=$POSTGRES_PASSWORD dbname=$POSTGRES_DB"

log() { echo "[postgres-ha $HA_NODE] $*" >&2; }
as_pg() { su-exec postgres "$@"; }

peer_is_primary() {
  [ "$(PGCONNECT_TIMEOUT=3 psql "$SOURCE_CONNINFO" -XAtc 'select pg_is_in_recovery()' 2>/dev/null)" = f ]
}

wait_for_primary() {
  i=0
  until peer_is_primary; do
    [ $((i % 10)) -eq 0 ] && log "esperando a que $HA_PEER responda como primario..."
    i=$((i + 1))
    sleep 1
  done
}

reset_pgdata() {
  mkdir -p "$PGDATA"
  find "$PGDATA" -mindepth 1 -delete
  chown postgres:postgres "$PGDATA"
  chmod 700 "$PGDATA"
}

# Marca el directorio como réplica de $HA_PEER (standby.signal + primary_conninfo).
set_standby() {
  auto="$PGDATA/postgresql.auto.conf"
  touch "$auto"
  sed -i '/^primary_conninfo/d' "$auto"
  echo "primary_conninfo = '$REPL_CONNINFO'" >> "$auto"
  touch "$PGDATA/standby.signal"
  chown postgres:postgres "$auto" "$PGDATA/standby.signal"
}

clone_from_peer() {
  attempt=1
  while :; do
    reset_pgdata
    log "copia completa desde $HA_PEER (pg_basebackup, intento $attempt)"
    # -R escribe standby.signal y primary_conninfo; set_standby lo deja explícito.
    if as_pg pg_basebackup -d "$REPL_CONNINFO" -D "$PGDATA" -X stream -c fast -R; then
      set_standby
      return 0
    fi
    [ "$attempt" -ge 30 ] && { log "no pude copiar desde $HA_PEER"; exit 1; }
    attempt=$((attempt + 1))
    sleep 2
  done
}

# pg_rewind exige wal_log_hints. El CMD ya lo pasa con -c, pero antes de comparar,
# pg_rewind termina la recuperación del nodo caído con `postgres --single`, que no
# recibe esos flags: por eso también queda en postgresql.auto.conf.
ensure_wal_log_hints() {
  auto="$PGDATA/postgresql.auto.conf"
  [ -s "$PGDATA/PG_VERSION" ] || return 0
  touch "$auto"
  grep -q "^wal_log_hints" "$auto" || echo "wal_log_hints = 'on'" >> "$auto"
  chown postgres:postgres "$auto"
}

rejoin_old_primary() {
  log "tengo datos de primario pero el primario es $HA_PEER: me reincorporo como réplica (pg_rewind)"
  ensure_wal_log_hints
  if as_pg pg_rewind -D "$PGDATA" --source-server="$SOURCE_CONNINFO"; then
    set_standby
  else
    log "pg_rewind falló: hago una copia completa"
    clone_from_peer
  fi
}

# En segundo plano: crea (o actualiza) el rol de replicación y autoriza la
# replicación desde la red de réplicas. Es idempotente y sirve también para un
# volumen que ya existía antes del Prototipo 4. En una réplica no hace nada.
ensure_replication_setup() {
  hba="$PGDATA/pg_hba.conf"
  line="host replication $REPLICATION_USER $HA_REPL_SUBNET scram-sha-256"
  export PGPASSWORD="$POSTGRES_PASSWORD"  # solo en este subproceso
  for _ in $(seq 1 180); do
    if as_pg pg_isready -q -U "$POSTGRES_USER" -d postgres 2>/dev/null && [ -f "$hba" ]; then
      if as_pg psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres -Xq \
          -v ruser="$REPLICATION_USER" -v rpass="$REPLICATION_PASSWORD" <<'SQL'
SELECT pg_is_in_recovery() AS in_recovery \gset
\if :in_recovery
\quit
\endif
SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'ruser') AS missing \gset
\if :missing
CREATE ROLE :"ruser" WITH REPLICATION LOGIN PASSWORD :'rpass';
\else
ALTER ROLE :"ruser" WITH REPLICATION LOGIN PASSWORD :'rpass';
\endif
SQL
      then
        if ! grep -qF "$line" "$hba"; then
          echo "$line" >> "$hba"
          as_pg psql -U "$POSTGRES_USER" -d postgres -XAtqc 'select pg_reload_conf()' >/dev/null
        fi
        log "replicación habilitada para $REPLICATION_USER desde $HA_REPL_SUBNET"
        return 0
      fi
    fi
    sleep 1
  done
  log "AVISO: no pude configurar la replicación"
}

primary="$(cat "$STATE" 2>/dev/null || true)"
if [ -z "$primary" ]; then
  if [ "$HA_INITIAL_ROLE" = primary ]; then
    echo "$HA_NODE" > "$STATE"
    primary="$HA_NODE"
  else
    primary="$HA_PEER"
  fi
fi

if [ "$primary" = "$HA_NODE" ]; then
  if [ -f "$PGDATA/standby.signal" ]; then
    log "el estado dice que soy el primario: quito standby.signal y arranco promovido"
    rm -f "$PGDATA/standby.signal"
  fi
  log "rol: PRIMARIO del clúster $HA_CLUSTER"
  ensure_wal_log_hints
  ensure_replication_setup &
elif [ -s "$PGDATA/PG_VERSION" ] && [ -f "$PGDATA/standby.signal" ]; then
  log "rol: RÉPLICA de $HA_PEER (datos existentes)"
  set_standby
  ensure_wal_log_hints
else
  log "rol: RÉPLICA de $HA_PEER"
  wait_for_primary
  if [ -s "$PGDATA/PG_VERSION" ]; then
    rejoin_old_primary
  else
    clone_from_peer
  fi
fi

exec docker-entrypoint.sh "$@"

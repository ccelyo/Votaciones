#!/usr/bin/env bash
# Guarda el estado del clúster C3: nodos, colas, réplicas quórum y conexiones.
#
#   bash inspect-cluster.sh <prefijo-de-salida>
#
# Ejemplo:
#   bash inspect-cluster.sh results/run1/one-down
# escribe results/run1/one-down.cluster-status.txt, .queues.txt, .quorum-status.txt
# y .connections.txt. No falla si un nodo está caído: lo registra.
set -uo pipefail

PREFIX=${1:?prefijo de salida}
DIR=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$DIR/../../../../.." && pwd)
cd "$ROOT"

run() { docker compose exec -T "$@" 2>&1 || true; }

{
  echo "# generado: $(date -u +%FT%TZ) · commit $(git rev-parse --short HEAD)"
  for node in rabbitmq-1 rabbitmq-2 rabbitmq-3; do
    echo
    echo "## $node"
    run "$node" rabbitmq-diagnostics -q ping
    run "$node" rabbitmqctl -q cluster_status
  done
} > "$PREFIX.cluster-status.txt"

{
  echo "# colas de los tres nodos (nombre, tipo, durable, réplicas)"
  for node in rabbitmq-1 rabbitmq-2 rabbitmq-3; do
    echo
    echo "## $node"
    run "$node" rabbitmqctl -q list_queues name type durable members
  done
} > "$PREFIX.queues.txt"

{
  echo "# estado quórum por cola (líder y miembros)"
  queues=$(run rabbitmq-1 rabbitmqctl -q list_queues name type | awk '$2 == "quorum" {print $1}')
  if [ -z "$queues" ]; then
    echo "sin colas quórum visibles desde rabbitmq-1"
  else
    for queue in $queues; do
      echo
      echo "## $queue"
      run rabbitmq-1 rabbitmq-queues -q quorum_status "$queue"
    done
  fi
} > "$PREFIX.quorum-status.txt"

{
  echo "# conexiones AMQP por nodo"
  for node in rabbitmq-1 rabbitmq-2 rabbitmq-3; do
    echo
    echo "## $node"
    run "$node" rabbitmqctl -q list_connections name peer_host state
  done
} > "$PREFIX.connections.txt"

echo "estado guardado en $PREFIX.{cluster-status,queues,quorum-status,connections}.txt"

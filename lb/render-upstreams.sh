#!/bin/sh
# Escribe /etc/nginx/upstreams/<LB_POOL_FILE>.conf a partir de variables de entorno.
#
#   LB_POOL_FILE   gateway | identity   (nombre del archivo)
#   LB_POOL_NAME   gateway_pool | identity_pool   (nombre del upstream en nginx.conf)
#   LB_BACKENDS    "gateway-1:8088 gateway-2:8088 gateway-3:8088"
#
# Sin argumentos NO sobrescribe un archivo que ya exista: así, si el descubrimiento
# de servicios (consul-template) monta o genera su propio archivo en ese directorio,
# el balanceador lo respeta. Con --force lo reescribe (lo usa lb/scripts/set-replicas.sh
# para probar con 1, 2 o 3 réplicas sin recrear el contenedor).
set -eu

DIR=/etc/nginx/upstreams
FILE="$DIR/${LB_POOL_FILE:?falta LB_POOL_FILE}.conf"
NAME="${LB_POOL_NAME:?falta LB_POOL_NAME}"
BACKENDS="${LB_BACKENDS:?falta LB_BACKENDS}"

mkdir -p "$DIR"
if [ -f "$FILE" ] && [ "${1:-}" != "--force" ]; then
  echo "lb: $FILE ya existe; se conserva"
  exit 0
fi

TMP="$FILE.tmp"
{
  echo "# Generado por render-upstreams.sh: no editar a mano (se reescribe al arrancar o con set-replicas.sh)."
  echo "# consul-template puede reemplazar este archivo y recargar nginx (nginx -s reload)."
  echo "upstream $NAME {"
  echo "    zone $NAME 64k;"
  echo "    least_conn;"
  for backend in $BACKENDS; do
    # resolve: nginx vuelve a resolver el nombre por DNS (no cae si la réplica aún
    # no existe y sigue su IP si se recrea). max_fails/fail_timeout: la réplica que
    # falla dos veces seguidas sale de rotación 5 s y se vuelve a probar sola.
    echo "    server $backend resolve max_fails=2 fail_timeout=5s;"
  done
  echo "    keepalive 64;"
  echo "    keepalive_timeout 60s;"
  echo "}"
} > "$TMP"
mv "$TMP" "$FILE"
echo "lb: $FILE -> $BACKENDS"

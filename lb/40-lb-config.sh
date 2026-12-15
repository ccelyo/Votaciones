#!/bin/sh
# Se ejecuta al arrancar el contenedor (mecanismo /docker-entrypoint.d de la imagen
# oficial de nginx): elige el perfil (gateway o identity) y genera la lista de
# réplicas si nadie la proporcionó.
set -eu

PROFILE="${LB_PROFILE:?define LB_PROFILE=gateway|identity}"
cp "/etc/nginx/profiles/${PROFILE}.conf" /etc/nginx/nginx.conf
/usr/local/bin/render-upstreams

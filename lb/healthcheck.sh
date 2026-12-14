#!/bin/sh
# Sano = nginx escucha y el upstream tiene al menos una instancia sana de Consul.
# Sin instancias sanas el balanceador queda unhealthy (y lo dice), aunque escuche.
grep -q 'instance=' /etc/nginx/stream.d/backend.conf 2>/dev/null && nc -z 127.0.0.1 "${LB_PORT}"

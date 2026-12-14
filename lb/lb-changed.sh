#!/bin/sh
# Lo ejecuta consul-template tras cada render: deja en el log qué instancias
# quedaron en el upstream (evidencia del escenario de Service Discovery).
# La hora exacta la pone Docker: docker compose logs -t lb-gateway | grep upstream-update
instances=$(grep -o 'instance=[^ ]*' /etc/nginx/stream.d/backend.conf | cut -d= -f2 | tr '\n' ' ')
echo "upstream-update service=${LB_SERVICE} healthy=[${instances% }]"

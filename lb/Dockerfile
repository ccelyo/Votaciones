# Balanceador de carga (Prototipo 4, D1). Una sola imagen para los dos balanceadores:
#   lb-gateway  LB_PROFILE=gateway
#   lb-identity LB_PROFILE=identity
#
# `resolve` en los `server` de un upstream (nginx open source) llegó en nginx 1.27.3.
FROM nginx:1.28-alpine

# curl solo para el healthcheck de Docker (mTLS contra /lb-healthz).
RUN apk add --no-cache curl \
    && mkdir -p /etc/nginx/profiles /etc/nginx/upstreams

COPY gateway/nginx.conf  /etc/nginx/profiles/gateway.conf
COPY identity/nginx.conf /etc/nginx/profiles/identity.conf
COPY render-upstreams.sh /usr/local/bin/render-upstreams
COPY 40-lb-config.sh     /docker-entrypoint.d/40-lb-config.sh
RUN chmod +x /usr/local/bin/render-upstreams /docker-entrypoint.d/40-lb-config.sh

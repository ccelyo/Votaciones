# Balanceador nginx (capa 4) alimentado por Consul con consul-template.
# Prototipo 4: D1 Load Balancer + C2 Service Discovery. Una sola imagen para
# lb-gateway y lb-identity; cambian LB_SERVICE y LB_PORT (docker-compose.yml).
FROM hashicorp/consul-template:0.39.1 AS consul-template

FROM nginx:1.27.3-alpine
COPY --from=consul-template /bin/consul-template /usr/local/bin/consul-template
RUN rm -f /etc/nginx/conf.d/default.conf && mkdir -p /etc/nginx/stream.d /etc/lb
COPY nginx.conf /etc/nginx/nginx.conf
COPY upstream.ctmpl consul-template.hcl /etc/lb/
COPY lb-changed.sh /usr/local/bin/lb-changed
COPY healthcheck.sh /usr/local/bin/lb-healthcheck
RUN sed -i 's/\r$//' /usr/local/bin/lb-changed /usr/local/bin/lb-healthcheck \
 && chmod +x /usr/local/bin/lb-changed /usr/local/bin/lb-healthcheck
HEALTHCHECK --interval=3s --timeout=2s --retries=40 CMD ["/usr/local/bin/lb-healthcheck"]
ENTRYPOINT []
CMD ["consul-template", "-config", "/etc/lb/consul-template.hcl"]

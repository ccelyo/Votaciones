# Sidecar de auto-registro en Consul (Prototipo 4, Service Discovery). Ver register.sh.
FROM alpine:3.20
RUN apk add --no-cache curl
COPY register.sh /register.sh
RUN sed -i 's/\r$//' /register.sh && chmod +x /register.sh
ENTRYPOINT ["/register.sh"]

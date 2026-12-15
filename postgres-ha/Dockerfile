# Nodo PostgreSQL con Warm Spare (Prototipo 4, escenario de confiabilidad C1).
# La misma imagen sirve para el primario y para la réplica: el rol lo decide
# entrypoint-ha.sh al arrancar, según el estado compartido en /ha.
FROM postgres:16-alpine

COPY entrypoint-ha.sh /usr/local/bin/entrypoint-ha.sh
# Con core.autocrlf=true, Git en Windows puede dejar el script con CRLF.
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint-ha.sh \
 && chmod +x /usr/local/bin/entrypoint-ha.sh \
 && mkdir -p /ha

ENTRYPOINT ["entrypoint-ha.sh"]
# wal_log_hints permite reincorporar con pg_rewind un primario caído;
# wal_keep_size guarda WAL para que la réplica se ponga al día tras un corte.
CMD ["postgres", "-c", "wal_log_hints=on", "-c", "wal_keep_size=256MB", "-c", "max_wal_senders=10", "-c", "hot_standby=on"]

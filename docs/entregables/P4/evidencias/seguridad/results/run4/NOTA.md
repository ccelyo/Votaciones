# Nota sobre `run4`

- Topología integrada en `main` (`e6e79ec`) con D1, D2 y C2. **No incluye C1 ni C3**, por lo que esta corrida no valida la arquitectura final.
- `09-p4-sessions-cb.txt` tiene 1 falla de **script**: esperaba un acierto de caché en una ruta de tally, que responde `no-store`. El paso se corrigió y se repitió en [`../run4-cache/`](../run4-cache/) con 33/0.
- `01-secure-channel-repeticion.txt` repite el Secure Channel (7 min, 85/0/2) porque la primera ejecución tardó 4733 s por lentitud del entorno.
- `00-condiciones.txt` no muestra la configuración del CB por un error del orquestador al buscar los contenedores, que tienen nombres con prefijo de hash. Ya está corregido; `run4-cache/00-condiciones.txt` la muestra.
- Detalle y clasificación completos: [README](../../README.md#corrida-run4-arquitectura-integrada-en-main-d1-d2-y-c2).

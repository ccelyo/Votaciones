# Serie 2 (2026-12-14 UTC): serie de referencia

Serie válida para la documentación, con los scripts corregidos tras la serie 1:
los tiempos de recuperación se miden desde el `unpause` (marca guardada en
`*.unpause-epoch.txt`) y la reconfiguración de las réplicas usa
`reconfigure-gateways.sh`, que terminó sin errores y restauró la configuración por defecto.

Commit medido: `bbc0dd5`. Condiciones de cada corrida en `*.conditions.txt`;
tabla completa en `RESUMEN.md` (generada con `summarize.py`).

Comparación principal: `off-3s` frente a `on-3s-noretry` (mismo timeout de 3 s, sin
reintentos), que aísla el efecto del Circuit Breaker.

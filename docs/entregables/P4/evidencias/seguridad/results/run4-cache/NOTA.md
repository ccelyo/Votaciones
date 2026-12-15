# Nota sobre `run4-cache`

Repite solo `09-p4-sessions-cb` y `10-e2e`, sobre el mismo stack de [`run4`](../run4/) y con el script corregido. Ese script:

- comprueba la caché en `/api/elections/{id}/parameters`;
- verifica que la ruta `no-store` de tally nunca se sirve desde la caché.

Resultado: **33 correctas, 0 fallidas**, y E2E OK (elección 12). Ninguna protección se modificó entre ambas corridas.

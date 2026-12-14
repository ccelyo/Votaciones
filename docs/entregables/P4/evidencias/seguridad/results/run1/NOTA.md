# Corrida 1: no válida como resultado (entorno)

Esta corrida se conserva como registro. Sus fallas son del entorno Windows, no de la arquitectura:

- **Schannel.** El curl de Git for Windows consulta la revocación del certificado, y la CA local no publica CRL. Por eso se obtuvo:
  - WAF 0/25;
  - 3 sondas del host en segmentación con 000;
  - el modo en vivo de reverse-proxy sin sesión de administrador.
- **Consola cp1252.** `rbac_live.py` terminó con `UnicodeEncodeError`.
- **`\r\n` de Python.** Provocó el falso `GATEWAY_SESSION_CHECK='identity'`.
- **CLI Java.** Maven corre sin conexión y no tiene las dependencias.

La corrida válida es `../run3/`. Ver el README de la carpeta.

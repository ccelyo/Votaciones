# Corrida 2: no válida como resultado (entorno)

Esta corrida ya tenía activas las adaptaciones de `run-all.sh`. Aun así, las 3 sondas del host del script de segmentación dieron 000. La causa: con `MSYS_NO_PATHCONV=1`, `CURL_HOME=/tmp/...` deja de traducirse para `curl.exe`, el archivo `.curlrc` no se carga y Schannel vuelve a fallar por la revocación.

Se corrigió exportando `CURL_HOME` como ruta de Windows (`cygpath -m`). El resto de los resultados coincide con la corrida 3, que es la válida (`../run3/`).

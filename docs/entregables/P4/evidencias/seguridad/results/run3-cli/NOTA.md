# Corrida complementaria de `run3`

Esta corrida repite solo los pasos de reverse-proxy y el E2E, con el mismo commit y la misma configuración que `run3`. La diferencia es que ya estaban descargadas las dependencias de Maven de `admin-cli`, en `~/.m2`, y compilado el jar (`admin-cli/target/`, ignorado por git).

Resuelve la única falla de `run3`, que era del entorno. Los demás pasos de `run3` no se repitieron, porque no dependen de la CLI.

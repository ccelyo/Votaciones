# Serie 1 (2026-12-13): datos válidos y error conocido

Esta serie se conserva como primera repetición. Son válidos: códigos HTTP, latencias de
la carga, intentos hacia Analytics, rechazos del circuito, transiciones y su
`t_from_load_start_s`, y las rutas de control.

**No son válidos** los tiempos de recuperación de `*.recovery.json` (`first_200_s`,
`stable_200_s`): `recovery.py` los medía desde el inicio del sondeo, que empezó unos 3 s
después del `unpause` (arranque de Python y login), no desde el `unpause`. En las
corridas sin el patrón ni siquiera se guardó la hora del `unpause`. Los tiempos de
cierre por réplica de `*.analysis.json` (`t_from_unpause_s`) sí usan la marca del
`unpause`, pero esa marca se tomaba antes de ejecutar el comando.

Además, al terminar esta serie la restauración automática dejó las réplicas del Gateway
sin arrancar (carrera entre la recreación de `gateway-3` y su sidecar). Se restauraron a
mano y se corrigió con `reconfigure-gateways.sh`. La serie 2 (`../run2`) usa los scripts
corregidos.

"""Laboratorio 7: ESTIMA, desde el cliente, si el balanceador envía cada petición
a la réplica con menos peticiones en curso (comportamiento de least_conn).

No es una medición interna de Nginx. Nginx OSS no expone su contador de
conexiones activas por servidor del upstream (eso requiere el módulo de API de
NGINX Plus). Este script lo aproxima desde fuera.

Cómo se estima
  1. Lanza N peticiones GET /api/hello con C hilos (solo biblioteca estándar).
  2. Para cada petición i registra t0_i (perf_counter justo antes de urlopen,
     es decir, antes de abrir la conexión TCP con Nginx), t1_i (después de leer
     y decodificar el cuerpo) y la instancia que respondió.
  3. Toma [t0_j, t1_j] como el intervalo en que la petición j ocupó una
     conexión con su réplica. La "carga" de la réplica X en el instante t0_i es
     el número de peticiones j atendidas por X con t0_j < t0_i < t1_j.
  4. Cuenta la petición i como "a la réplica menos ocupada" si su réplica tenía
     el mínimo de esa carga en t0_i (en caso de empate, vale cualquiera).

Limitaciones
  - El intervalo del cliente contiene al de Nginx: Nginx incrementa su contador
    al elegir la réplica (después de recibir la petición) y lo decrementa al
    terminar con la conexión al upstream (antes de que la respuesta llegue al
    cliente). En los bordes la estimación sobrecuenta peticiones activas.
  - Se compara en el instante de envío del cliente, no en el de selección de
    Nginx. La planificación de hilos y el GIL de Python pueden alterar el orden
    en que las peticiones llegan a Nginx.
  - Solo se conoce la réplica que respondió. Si Nginx reintentara en otra
    (proxy_next_upstream), la primera elección no sería visible. En las
    corridas documentadas no hubo errores.
  - Supone que todo el tráfico hacia los backends proviene de este cliente.
  - Los empates cuentan como acierto, así que un algoritmo que ignore la carga
    no da 33 %: Round Robin da ~68 %. La métrica sirve para comparar
    algoritmos, no es una tasa de acierto absoluta.
  - Supone un único worker de Nginx (verificado: la configuración de la guía no
    define worker_processes, así que vale 1). Con varios workers sin `zone`,
    cada uno lleva sus propios contadores.

Uso: python check_least_conn.py [N=300] [C=10] [URL=http://localhost/api/hello]
"""
import json
import sys
import threading
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

N = int(sys.argv[1]) if len(sys.argv) > 1 else 300
C = int(sys.argv[2]) if len(sys.argv) > 2 else 10
URL = sys.argv[3] if len(sys.argv) > 3 else "http://localhost/api/hello"
INSTANCES = ("backend_1", "backend_2", "backend_3")

lock = threading.Lock()
records = []  # (t_envio, t_respuesta, instancia)


def one(_):
    t0 = time.perf_counter()
    with urllib.request.urlopen(URL, timeout=10) as r:
        body = json.load(r)
    t1 = time.perf_counter()
    with lock:
        records.append((t0, t1, body["instance"]))


with ThreadPoolExecutor(max_workers=C) as pool:
    list(pool.map(one, range(N)))

to_min = 0
excess = []  # peticiones activas de la elegida menos el mínimo
for t0, _, inst in records:
    active = {i: 0 for i in INSTANCES}
    for s0, s1, other in records:
        if s0 < t0 < s1:  # en curso cuando se envió esta petición
            active[other] += 1
    low = min(active.values())
    to_min += active[inst] == low
    excess.append(active[inst] - low)

counts = Counter(r[2] for r in records)
print(f"peticiones={N} concurrencia={C} url={URL}")
for i in INSTANCES:
    print(f"  {i}: {counts[i]} peticiones")
print(f"[estimación desde el cliente] enviadas a una réplica con el mínimo de peticiones activas: "
      f"{to_min}/{N} ({100 * to_min / N:.1f} %)")
print(f"exceso medio sobre el mínimo al despachar: {sum(excess) / N:.2f} "
      f"(máx {max(excess)})")

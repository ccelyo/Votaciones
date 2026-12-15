"""Genera las vistas y figuras de escenario del Prototipo 4.

Uso (desde la raíz del repo):  python docs/entregables/P4/p4views/build.py [nombre ...]
Escribe <nombre>.svg y <nombre>.html en docs/entregables/P4/.
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import write  # noqa: E402

OUT = Path(__file__).resolve().parent.parent
FIGS = {
    "cc-view-p4": ("cc", "Vista de componentes y conectores · espivota P4"),
    "deployment-view-p4": ("deployment", "Vista de despliegue · espivota P4"),
    "layered-view-p4": ("layers", "Vista por capas · espivota P4"),
    "layered-internal-p4": ("layers:build_internal", "Capas internas de cada componente · espivota P4"),
    "perf-1-load-balancer-p4": ("scenarios:load_balancer", "Escenario D1 · Load Balancer · espivota P4"),
    "perf-2-cache-aside-p4": ("scenarios:cache_aside", "Escenario D2 · Cache-Aside · espivota P4"),
    "conf-1-replication-p4": ("scenarios:replication", "Escenario C1 · Replication · espivota P4"),
    "conf-2-service-discovery-p4": ("scenarios:service_discovery", "Escenario C2 · Service Discovery · espivota P4"),
    "conf-3-cluster-p4": ("scenarios:cluster", "Escenario C3 · Cluster · espivota P4"),
    "interop-1-adapter-p4": ("scenarios:interop", "Escenario de interoperabilidad · espivota P4"),
}


def main(names):
    for name in names or FIGS:
        mod, title = FIGS[name]
        mod, _, fn = mod.partition(":")
        svg = getattr(importlib.import_module(mod), fn or "build")()
        write(OUT, name, title, svg, f"Figura generada con docs/entregables/P4/p4views/build.py ({mod}.py).")
        print("escrito", OUT / f"{name}.svg")


if __name__ == "__main__":
    main(sys.argv[1:])

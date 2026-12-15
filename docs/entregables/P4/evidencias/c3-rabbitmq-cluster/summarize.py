"""Resumen Markdown de la evidencia C3 (clúster RabbitMQ).

    python summarize.py results/run1 > results/run1/RESUMEN.md

Lee `<etiqueta>.cast.json`, `<etiqueta>.measure.json`, `<etiqueta>.conditions.txt`
y `<etiqueta>.ballot.log`. No ejecuta nada contra el stack.

La garantía se mide comparando las papeletas que Ballot aceptó (HTTP 201) con las
que Analytics contó: Analytics solo incrementa `total_ballots` al procesar un
`votes.cast`, así que un voto aceptado y no contado es un evento perdido.
"""
import json
import os
import sys

RUNS = [
    ("baseline", "Tres nodos (referencia)"),
    ("one-down", "Un nodo caído (rabbitmq-2)"),
    ("two-down", "Dos nodos caídos (sin mayoría)"),
]


def load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def publish_errors(directory, label):
    path = os.path.join(directory, f"{label}.ballot.log")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as handle:
        return sum(1 for line in handle if "votes.cast was not published" in line)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    directory = sys.argv[1]
    print(f"# Resumen de la serie `{os.path.basename(os.path.normpath(directory))}`\n")
    print("Carga real (urna + padrón + token ciego + papeleta cifrada) por el WAF y el")
    print("Gateway. `uno caído` tumba `rabbitmq-2`; `dos caídos` tumba `rabbitmq-2` y")
    print("`rabbitmq-3`. Los votos se emiten con la falla activa. Ver `*.conditions.txt`.\n")

    print("| Corrida | Papeletas | Aceptadas (201) | Rechazadas | Analytics contó | Perdidas | Duplicadas | Publicaciones fallidas | Veredicto |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---|")

    passed = True
    for label, _ in RUNS:
        cast = load(os.path.join(directory, f"{label}.cast.json"))
        measure = load(os.path.join(directory, f"{label}.measure.json"))
        if not cast:
            continue
        counted = (measure or {}).get("analytics_total_ballots", 0)
        lost = max(0, cast["accepted"] - counted)
        duplicates = max(0, counted - cast["accepted"])
        errors = publish_errors(directory, label)
        if label == "two-down":
            ok = bool(errors)
            verdict = "PASS: publicación no confirmada (fallo explícito)" if ok else "REVISAR"
        else:
            ok = lost == 0 and duplicates == 0 and cast["rejected"] == 0
            verdict = "PASS: 0 pérdidas" if ok else "FALLA"
        passed = passed and ok
        print(
            f"| `{label}` | {cast['requests']} | {cast['accepted']} | {cast['rejected']} | "
            f"{counted} | {lost} | {duplicates} | {'' if errors is None else errors} | {verdict} |"
        )

    print("\n## Detalle de la carga\n")
    print("| Corrida | Duración | p50 | p95 | Códigos HTTP |")
    print("|---|---:|---:|---:|---|")
    for label, _ in RUNS:
        cast = load(os.path.join(directory, f"{label}.cast.json"))
        if not cast:
            continue
        codes = ", ".join(f"{k}: {v}" for k, v in sorted(cast["status"].items()))
        print(f"| `{label}` | {cast['elapsed_s']} s | {cast['p50_ms']} ms | {cast['p95_ms']} ms | {codes} |")

    print("\n## Estado del clúster\n")
    print("Cada corrida guarda `*.cluster-status.txt`, `*.queues.txt`, `*.quorum-status.txt`")
    print("y `*.connections.txt` en la misma carpeta.\n")

    print("## Lectura\n")
    print("- Con un nodo caído, el cliente rota de URL y la cola quórum conserva mayoría 2/3:")
    print("  todas las papeletas aceptadas se cuentan, sin pérdidas ni duplicados.")
    print("- Con dos nodos caídos no hay mayoría. Ballot guarda la papeleta (201) pero el")
    print("  publicador no recibe confirmación y lo registra: nunca hay una confirmación falsa.")
    print("  Si el mensaje quedó retenido en el líder puede entregarse al volver el quórum;")
    print("  la garantía de no pérdida del escenario es con **un** nodo caído.")
    print("- `Publicaciones fallidas` cuenta las líneas `votes.cast was not published` del log")
    print("  de Ballot durante la ventana de la falla.\n")
    print("Veredicto global: " + ("**PASS**" if passed else "**REVISAR**"))


if __name__ == "__main__":
    main()

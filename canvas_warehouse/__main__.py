"""Punto de entrada: `python -m canvas_warehouse <subcomando> [opciones]`.

Cada subcomando es el `main(argv)` de un módulo del paquete. Las opciones que
siguen al subcomando se le pasan intactas, así que `--help` funciona en los
dos niveles:

    python -m canvas_warehouse --help
    python -m canvas_warehouse provisioning --help
"""

import argparse
import sys
from importlib import import_module
from typing import Optional, Sequence

# subcomando -> (módulo, descripción). El módulo se importa solo al usarse:
# diccionario-cd2 necesita openpyxl y provisioning un token de Canvas, y
# ninguno debería exigirse para correr el otro.
SUBCOMANDOS = {
    "provisioning": (
        "provisioning",
        "Extrae el provisioning de Canvas, lo carga en DuckDB y aplica las vistas.",
    ),
    "sistema-evaluacion": (
        "sistema_evaluacion",
        "Carga el catálogo del Sistema de Evaluación y valida su integridad.",
    ),
    "diccionario-cd2": (
        "diccionario_cd2",
        "Genera el Excel del diccionario de Canvas Data 2.",
    ),
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    parser = argparse.ArgumentParser(
        prog="python -m canvas_warehouse",
        description="Warehouse de Canvas sobre DuckDB.",
    )
    parser.add_argument("subcomando", choices=SUBCOMANDOS,
                        help="; ".join(f"{k}: {d}" for k, (_, d) in SUBCOMANDOS.items()))

    # Solo se parsea el primer argumento: el resto es del subcomando.
    args = parser.parse_args(argv[:1])
    modulo, _ = SUBCOMANDOS[args.subcomando]
    return import_module(f".{modulo}", __package__).main(argv[1:]) or 0


if __name__ == "__main__":
    sys.exit(main())

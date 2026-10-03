"""Warehouse de Canvas: extracción masiva desde Canvas y carga a DuckDB.

Paquete aparte de canvas_toolkit a propósito: el warehouse depende del
toolkit (reutiliza su cliente HTTP), nunca al revés. Así el pipeline de datos
se puede leer, probar y, si algún día hace falta, separar del catálogo de
scripts sin tocar a ninguno de los dos.

Uso desde consola:
    python -m canvas_warehouse provisioning --term 1328
    python -m canvas_warehouse sistema-evaluacion
    python -m canvas_warehouse diccionario-cd2
"""

from pathlib import Path

from .extract import CanvasReports, ReporteError
from .load import (
    cargar_csv,
    cargar_directorio,
    conectar,
    ruta_warehouse,
    aplicar_vistas,
)

# Los .sql viajan dentro del paquete: la capa de transformación es parte del
# pipeline, no un archivo suelto que cada script busca por ruta relativa.
SQL_DIR = Path(__file__).resolve().parent / "sql"

__all__ = [
    "CanvasReports",
    "ReporteError",
    "SQL_DIR",
    "cargar_csv",
    "cargar_directorio",
    "conectar",
    "ruta_warehouse",
    "aplicar_vistas",
]

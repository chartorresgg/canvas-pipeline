"""Capa de warehouse: extracción masiva desde Canvas y carga a DuckDB."""

from .reports import CanvasReports, ReporteError
from .loader import (
    cargar_csv,
    cargar_directorio,
    conectar,
    ruta_warehouse,
    aplicar_vistas,
)

__all__ = [
    "CanvasReports",
    "ReporteError",
    "cargar_csv",
    "cargar_directorio",
    "conectar",
    "ruta_warehouse",
    "aplicar_vistas",
]

"""Utilidades de consola compartidas por los scripts operativos.

Solo contiene lo que estaba copiado 3+ veces entre scripts: banners,
selección de períodos, dry-run, listado de cursos por término y conversión
de fechas Canvas (UTC) a hora de Colombia.
"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .client import CanvasClient
from .config import config

# Canvas entrega timestamps en UTC; Colombia es UTC-5 todo el año (sin DST).
OFFSET_COLOMBIA = timedelta(hours=5)

BAR = "─" * 60


def titulo(texto: str) -> None:
    print("\n" + BAR)
    print(texto)
    print(BAR)


def extraer_nombre_curso(nombre_completo: str) -> str:
    """Los nombres de curso vienen como 'Bloque/Materia-[Grupo]'; interesa
    solo lo que sigue al último '/'."""
    if nombre_completo and "/" in nombre_completo:
        return nombre_completo.rsplit("/", 1)[-1].strip()
    return nombre_completo or ""


def a_fecha_local(iso_str: Optional[str]) -> Optional[datetime]:
    """Timestamp ISO en UTC (formato Canvas) -> datetime naive hora Colombia."""
    if not iso_str:
        return None
    dt_utc = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return (dt_utc - OFFSET_COLOMBIA).replace(tzinfo=None)


def formatear_fecha(iso_str: Optional[str], default: str = "No definida") -> str:
    """Timestamp ISO -> 'YYYY-MM-DD HH:MM:SS' legible, o el default."""
    if not iso_str or iso_str == default:
        return default
    try:
        return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return str(iso_str)


def pedir_periodos() -> List[str]:
    """Pide por consola uno o más IDs de término Canvas (numéricos)."""
    print("\nIngrese uno o más IDs de período separados por coma.")
    print("Ejemplo:  1163   o   1163,1164,1165")
    while True:
        raw = input("Período(s): ").strip()
        ids = [p.strip() for p in raw.split(",") if p.strip().isdigit()]
        if ids:
            return ids
        print("❌ Ingrese al menos un ID numérico válido.")


def preguntar_modo() -> bool:
    """Selector dry-run / ejecución real. Devuelve True si es simulación."""
    print("\n¿Cómo deseas ejecutar el proceso?")
    print("  1) 🧪 Simulación (dry-run) — valida todo, sin hacer cambios en Canvas")
    print("  2) 🚀 Ejecución real — aplica los cambios en Canvas")
    while True:
        opcion = input("\nElige una opción [1/2]: ").strip()
        if opcion == "1":
            return True
        if opcion == "2":
            confirm = input("⚠️  Esto hará cambios reales en Canvas. ¿Confirmas? (s/n): ").strip().lower()
            if confirm in ("s", "si", "sí", "y", "yes"):
                return False
            print("Cancelado, vuelve a elegir.")
        else:
            print("Opción inválida, ingresa 1 o 2.")


def listar_cursos_por_termino(client: CanvasClient, term_id: Any,
                               account_id: Any = None) -> List[Dict]:
    """Todos los cursos de un término (una sola llamada paginada)."""
    account_id = account_id or config.CANVAS_ACCOUNT_ID
    return list(client.paginate(
        f"accounts/{account_id}/courses",
        params={"enrollment_term_id": term_id, "per_page": 100},
        operation=f"Listar cursos del término {term_id}",
    ))

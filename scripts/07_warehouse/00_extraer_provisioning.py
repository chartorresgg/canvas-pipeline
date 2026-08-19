"""Prueba de concepto del pipeline ELT: Canvas -> CSV -> DuckDB.

Descarga el informe `provisioning_csv` de uno o varios períodos (users,
courses, enrollments, terms, sections, admins), lo carga crudo en DuckDB y
aplica la capa de vistas. Es la alternativa automatizada a bajar los mismos
informes a mano desde Cuenta > Configuración > Informes.

Uso:
    python scripts/07_warehouse/00_extraer_provisioning.py --term 1331
    python scripts/07_warehouse/00_extraer_provisioning.py --term 1331 --term 1328
    python scripts/07_warehouse/00_extraer_provisioning.py --term 1331 --solo-cargar
"""

import argparse
import sys
from pathlib import Path

from canvas_toolkit import CanvasClient, get_logger
from canvas_toolkit.io_utils import find_project_root, generate_timestamp
from canvas_toolkit.warehouse import (
    CanvasReports,
    ReporteError,
    aplicar_vistas,
    cargar_directorio,
    conectar,
    ruta_warehouse,
)

logger = get_logger("warehouse_provisioning")

# Tablas del provisioning que alimentan el modelo. Se piden explícitamente en
# vez de "todas" porque groups/outcomes engordan el ZIP sin usarse todavía.
# `accounts` es obligatoria: views.sql la usa para resolver la facultad de
# cada curso, y sin ella la capa de vistas falla al aplicarse.
TABLAS = ("users", "accounts", "courses", "enrollments", "terms", "sections", "admins")


def parsear_argumentos() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extrae el provisioning de Canvas y lo carga en DuckDB.",
    )
    parser.add_argument(
        "--term", action="append", dest="terms", metavar="ID",
        help="ID Canvas del período. Repetible. Si se omite, toda la cuenta "
             "(cuidado: puede tardar mucho).",
    )
    parser.add_argument(
        "--solo-cargar", action="store_true",
        help="No llama a Canvas; carga los CSV ya descargados más recientes.",
    )
    parser.add_argument(
        "--roles", default="TeacherEnrollment,StudentEnrollment,TaEnrollment",
        help="Roles a incluir en las matrículas, separados por coma. Sin este "
             "filtro Canvas puede devolver solo estudiantes, y entonces todos "
             "los cursos parecerían no tener docente "
             "(default: %(default)s).",
    )
    parser.add_argument(
        "--timeout", type=int, default=1800,
        help="Segundos máximos de espera por informe (default: 1800).",
    )
    return parser.parse_args()


def carpeta_descarga(root: Path, term_id: str | None) -> Path:
    etiqueta = f"term_{term_id}" if term_id else "cuenta_completa"
    return root / "data" / "07_warehouse" / f"{etiqueta}_{generate_timestamp()}"


def ultima_descarga(root: Path) -> Path | None:
    base = root / "data" / "07_warehouse"
    if not base.exists():
        return None
    carpetas = sorted((d for d in base.iterdir() if d.is_dir()), reverse=True)
    return carpetas[0] if carpetas else None


def extraer(reports: CanvasReports, root: Path, terms: list[str] | None,
            timeout: int, roles: str = "") -> list[Path]:
    """Genera y descarga el provisioning de cada período pedido."""
    parametros_base: dict = {tabla: True for tabla in TABLAS}
    if roles:
        parametros_base["enrollment_filter"] = roles
    archivos: list[Path] = []

    objetivos = terms or [None]
    for term_id in objetivos:
        parametros = dict(parametros_base)
        if term_id:
            parametros["enrollment_term_id"] = term_id

        destino = carpeta_descarga(root, term_id)
        etiqueta = f"período {term_id}" if term_id else "cuenta completa"
        logger.info(f"Generando provisioning de {etiqueta}...")

        descargados = reports.generar(
            "provisioning_csv", destino,
            parameters=parametros, timeout=timeout,
        )
        archivos.extend(descargados)

    return archivos


def main() -> int:
    args = parsear_argumentos()
    root = find_project_root(__file__)

    if args.solo_cargar:
        carpeta = ultima_descarga(root)
        if carpeta is None:
            logger.error("No hay descargas previas en data/07_warehouse/")
            return 1
        archivos = sorted(carpeta.glob("*.csv"))
        logger.info(f"Cargando {len(archivos)} CSV desde {carpeta.name}")
    else:
        client = CanvasClient()
        if not client.validate_token():
            logger.error("Token de Canvas inválido; abortando.")
            return 1
        try:
            archivos = extraer(CanvasReports(client), root, args.terms,
                               args.timeout, args.roles)
        except ReporteError as e:
            logger.error(f"Falló la generación del informe: {e}")
            return 1

    if not archivos:
        logger.error("No se obtuvo ningún CSV; nada que cargar.")
        return 1

    db_path = ruta_warehouse(root)
    con = conectar(db_path)
    try:
        resumen = cargar_directorio(con, archivos)
        vistas = Path(__file__).parent / "views.sql"
        aplicar_vistas(con, vistas,
                       requeridas=[f"raw_{t}" for t in TABLAS])
    except RuntimeError as e:
        logger.error(str(e))
        return 1
    finally:
        con.close()

    print("\n=== CARGA COMPLETADA ===")
    print(f"Base de datos: {db_path}")
    for tabla, filas in sorted(resumen.items()):
        aviso = "  <- vacía" if filas == 0 else ""
        print(f"  {tabla:<28} {filas:>10,} filas{aviso}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

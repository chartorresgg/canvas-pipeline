"""Pipeline ELT del provisioning: Canvas -> CSV -> DuckDB.

Descarga el informe `provisioning_csv` de uno o varios períodos (users,
courses, enrollments, terms, sections, admins), lo carga crudo en DuckDB y
aplica la capa de vistas. Es la alternativa automatizada a bajar los mismos
informes a mano desde Cuenta > Configuración > Informes.

Uso:
    python -m canvas_warehouse provisioning --term 1331
    python -m canvas_warehouse provisioning --term 1331 --term 1328
    python -m canvas_warehouse provisioning --solo-cargar
"""

import argparse
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable, Optional, Sequence

import duckdb

from canvas_toolkit import CanvasClient, get_logger
from canvas_toolkit.io_utils import find_project_root, generate_timestamp

from . import SQL_DIR
from .extract import CanvasReports, ReporteError
from .load import (
    PREFIJO_RAW,
    aplicar_vistas,
    cargar_directorio,
    claves_repetidas,
    conectar,
    nombre_tabla,
    ruta_warehouse,
    tablas_destino,
    transaccion,
)

SQL_VISTAS = SQL_DIR / "views.sql"

logger = get_logger("warehouse_provisioning")

# Tablas del provisioning que alimentan el modelo. Se piden explícitamente en
# vez de "todas" porque groups/outcomes engordan el ZIP sin usarse todavía.
# `accounts` es obligatoria: views.sql la usa para resolver la facultad de
# cada curso, y sin ella la capa de vistas falla al aplicarse.
TABLAS = ("users", "accounts", "courses", "enrollments", "terms", "sections", "admins")

# Tablas que Canvas entrega COMPLETAS en cada descarga, aunque se pida un
# período: `enrollment_term_id` solo filtra cursos, secciones y matrículas.
# Comprobado el 18-ago-2026: las descargas de 1328 y 1331 traían los mismos
# ~256.550 usuarios y los mismos 1.085 períodos, pero 1331 venía sin cursos.
# Al cargar varias descargas juntas, estas tablas se toman de una sola; si
# se anexaran, cada usuario quedaría repetido y cada matrícula se contaría
# una vez por descarga en los informes.
TABLAS_GLOBALES = ("users", "accounts", "terms", "admins")

# Clave de cada dimensión: tiene que identificar una sola fila. Se comprueba
# en cada carga porque los datos de Canvas no siempre cumplen lo que el
# modelo supone: users.csv trae una fila por login, y dim_usuario repetía
# personas hasta que se corrigió.
CLAVES_DIMENSIONES = {
    "dim_periodo": "periodo_id",
    "dim_curso": "curso_id",
    "dim_usuario": "usuario_id",
    "dim_cuenta": "cuenta_id",
}

# Sufijo de fecha que carpeta_descarga() pone a cada descarga.
_FECHA_CARPETA = re.compile(r"_(\d{8}_\d{6})$")


def parsear_argumentos(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m canvas_warehouse provisioning",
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
        "--carpeta", action="append", dest="carpetas", metavar="NOMBRE",
        help="Con --solo-cargar: carpeta de data/warehouse/raw/ a cargar, en "
             "vez de la más reciente. Repetible para cargar varios períodos.",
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
    return parser.parse_args(argv)


def carpeta_raw(root: Path) -> Path:
    """Donde quedan los CSV crudos descargados, junto a la base."""
    return root / "data" / "warehouse" / "raw"


def carpeta_descarga(root: Path, term_id: str | None) -> Path:
    etiqueta = f"term_{term_id}" if term_id else "cuenta_completa"
    return carpeta_raw(root) / f"{etiqueta}_{generate_timestamp()}"


def fecha_descarga(carpeta: Path) -> datetime:
    """Cuándo se hizo una descarga, leído del sufijo de su carpeta.

    No se ordena por nombre: `term_1331_…` queda después de `term_1328_…`
    alfabéticamente aunque se haya descargado antes, y así se llegó a elegir
    una descarga vieja y vacía como "la última". Tampoco por fecha de
    modificación, que cambia al copiar o mover la carpeta. Si el nombre no
    trae fecha, se usa la de modificación como último recurso.
    """
    m = _FECHA_CARPETA.search(carpeta.name)
    if m:
        return datetime.strptime(m.group(1), "%Y%m%d_%H%M%S")
    return datetime.fromtimestamp(carpeta.stat().st_mtime)


def ultima_descarga(root: Path) -> Path | None:
    base = carpeta_raw(root)
    if not base.exists():
        return None
    carpetas = [d for d in base.iterdir() if d.is_dir()]
    return max(carpetas, key=fecha_descarga) if carpetas else None


def seleccionar_archivos(archivos: Iterable[Path]) -> list[Path]:
    """Quita las copias repetidas de las tablas globales.

    De cada tabla de TABLAS_GLOBALES se conservan solo los archivos de la
    descarga más reciente que la trae (una descarga vieja puede no tenerla:
    la de 1331 vino sin accounts.csv). Las demás tablas se conservan de todas
    las descargas, porque cada una trae los cursos y matrículas de su período.
    """
    archivos = sorted(archivos)
    globales = {PREFIJO_RAW + t for t in TABLAS_GLOBALES}

    origen: dict[str, Path] = {}
    for a in archivos:
        tabla = nombre_tabla(a)
        if tabla in globales:
            actual = origen.get(tabla)
            if actual is None or fecha_descarga(a.parent) > fecha_descarga(actual):
                origen[tabla] = a.parent

    return [a for a in archivos
            if nombre_tabla(a) not in origen or a.parent == origen[nombre_tabla(a)]]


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


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parsear_argumentos(argv)
    root = find_project_root()

    if args.carpetas and not args.solo_cargar:
        logger.error("--carpeta solo tiene sentido junto con --solo-cargar")
        return 1

    if args.solo_cargar:
        if args.carpetas:
            carpetas = [carpeta_raw(root) / nombre for nombre in args.carpetas]
            no_existen = [c.name for c in carpetas if not c.is_dir()]
            if no_existen:
                logger.error(f"No existen en {carpeta_raw(root)}: {', '.join(no_existen)}")
                return 1
        else:
            ultima = ultima_descarga(root)
            if ultima is None:
                logger.error(f"No hay descargas previas en {carpeta_raw(root)}")
                return 1
            carpetas = [ultima]
        archivos = sorted(a for c in carpetas for a in c.glob("*.csv"))
        logger.info(f"Cargando {len(archivos)} CSV desde "
                    f"{', '.join(c.name for c in carpetas)}")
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

    archivos = seleccionar_archivos(archivos)

    # Se valida antes de abrir la base: si falta una tabla, no se reemplaza
    # nada. Antes se cargaba primero y se comprobaba después, así que una
    # descarga incompleta ya había pisado raw_courses cuando llegaba el error.
    requeridas = [PREFIJO_RAW + t for t in TABLAS]
    faltantes = sorted(set(requeridas) - tablas_destino(archivos))
    if faltantes:
        logger.error(f"La descarga no trae {', '.join(faltantes)}; no se "
                     "cargó nada y la base quedó como estaba.")
        return 1

    db_path = ruta_warehouse(root)
    con = conectar(db_path)
    try:
        with transaccion(con):
            resumen = cargar_directorio(con, archivos)
            aplicar_vistas(con, SQL_VISTAS, requeridas=requeridas)
            repetidas = claves_repetidas(con, CLAVES_DIMENSIONES)
            if repetidas:
                detalle = ", ".join(f"{v}: {n}" for v, n in repetidas.items())
                raise RuntimeError(
                    f"Claves repetidas en las dimensiones ({detalle}); los "
                    "informes contarían filas de más.")
    except (RuntimeError, duckdb.Error) as e:
        logger.error(f"{e} -- Se revirtió la carga: la base quedó como estaba.")
        return 1
    finally:
        con.close()

    print("\n=== CARGA COMPLETADA ===")
    print(f"Base de datos: {db_path}")
    for tabla, filas in sorted(resumen.items()):
        aviso = "  <- vacía" if filas == 0 else ""
        print(f"  {tabla:<28} {filas:>10,} filas{aviso}")
    return 0


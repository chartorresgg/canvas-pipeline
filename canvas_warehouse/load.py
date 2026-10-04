"""Carga de CSV crudos a DuckDB.

El pipeline es ELT, no ETL: los CSV entran a la base tal como los entrega
Canvas, sin transformar, en tablas con prefijo `raw_`. Las reglas de negocio
viven después en vistas SQL (ver sql/views.sql). Así un cambio de criterio se
arregla reescribiendo una vista, sin volver a descargar nada de Canvas, y el
dato crudo siempre queda disponible para auditar de dónde salió una cifra.
"""

import csv
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator, Optional

import duckdb

from canvas_toolkit.logging_setup import get_logger

logger = get_logger("canvas_warehouse")

# Nombre de tabla por archivo del provisioning. Canvas entrega los CSV con
# nombres estables dentro del ZIP; lo que cambia es el sufijo del período.
PREFIJO_RAW = "raw_"


def ruta_warehouse(project_root: Path) -> Path:
    destino = project_root / "data" / "warehouse"
    destino.mkdir(parents=True, exist_ok=True)
    return destino / "canvas.duckdb"


def conectar(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(db_path))


def nombre_tabla(csv_path: Path) -> str:
    """Deriva el nombre de tabla del archivo del provisioning.

    Canvas nombra los archivos como `users.csv`, `courses.csv`… pero a veces
    añade sufijos (`enrollments_1.csv` cuando parte una tabla grande en varios
    archivos). Se recorta el sufijo numérico para que todos los fragmentos de
    una misma tabla caigan en la misma tabla destino.
    """
    base = csv_path.stem.lower()
    partes = base.rsplit("_", 1)
    if len(partes) == 2 and partes[1].isdigit():
        base = partes[0]
    return f"{PREFIJO_RAW}{base}"


def _columnas_csv(csv_path: Path) -> list[str]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        cabecera = next(csv.reader(fh), [])
    return [c.strip() for c in cabecera]


def cargar_csv(con: duckdb.DuckDBPyConnection, csv_path: Path,
               tabla: Optional[str] = None, reemplazar: bool = True) -> int:
    """Carga un CSV en una tabla y devuelve el número de filas resultante.

    Todas las columnas se leen como VARCHAR a propósito. Los IDs de Canvas y
    los SIS IDs son identificadores, no cantidades: si DuckDB los infiriera
    como enteros, un SIS ID con ceros a la izquierda perdería los ceros y
    dejaría de casar con el mismo código en otra tabla. El tipado real se
    aplica en la capa de vistas, donde se sabe qué significa cada columna.
    """
    tabla = tabla or nombre_tabla(csv_path)
    columnas = _columnas_csv(csv_path)
    if not columnas:
        logger.warning(f"{csv_path.name} no tiene cabecera; se omite")
        return 0

    lector = (
        "read_csv(?, header=true, all_varchar=true, "
        "sample_size=-1, ignore_errors=false)"
    )

    if reemplazar:
        con.execute(f'CREATE OR REPLACE TABLE "{tabla}" AS SELECT * FROM {lector}',
                    [str(csv_path)])
    else:
        existe = con.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
            [tabla],
        ).fetchone()[0]
        if existe:
            con.execute(f'INSERT INTO "{tabla}" SELECT * FROM {lector}', [str(csv_path)])
        else:
            con.execute(f'CREATE TABLE "{tabla}" AS SELECT * FROM {lector}', [str(csv_path)])

    filas = con.execute(f'SELECT count(*) FROM "{tabla}"').fetchone()[0]
    logger.info(f"{csv_path.name} -> {tabla}: {filas:,} filas, {len(columnas)} columnas")
    return filas


def cargar_directorio(con: duckdb.DuckDBPyConnection,
                      archivos: Iterable[Path]) -> dict[str, int]:
    """Carga varios CSV agrupando por tabla destino.

    Cuando Canvas parte una tabla en varios archivos, el primero crea la tabla
    y los siguientes se anexan — de ahí que `reemplazar` solo aplique al
    primer fragmento de cada grupo.
    """
    resumen: dict[str, int] = {}
    vistos: set[str] = set()

    for csv_path in sorted(archivos):
        if csv_path.suffix.lower() != ".csv":
            continue
        tabla = nombre_tabla(csv_path)
        primero = tabla not in vistos
        vistos.add(tabla)
        resumen[tabla] = cargar_csv(con, csv_path, tabla, reemplazar=primero)

    return resumen


def tablas_destino(archivos: Iterable[Path]) -> set[str]:
    """Tablas raw_* que producirá cargar estos archivos, sin tocar la base.

    Sirve para validar ANTES de cargar: si falta una tabla que las vistas
    necesitan, hay que enterarse antes de reemplazar nada.
    """
    return {nombre_tabla(a) for a in archivos if a.suffix.lower() == ".csv"}


@contextmanager
def transaccion(con: duckdb.DuckDBPyConnection) -> Iterator[duckdb.DuckDBPyConnection]:
    """Todo lo de dentro se aplica entero o no se aplica.

    Una carga reemplaza varias tablas y después recrea las vistas. Si algo
    falla a mitad (un CSV malformado, una vista que no compila), sin
    transacción la base queda con unas tablas nuevas y otras viejas: un estado
    que no corresponde a ninguna descarga. DuckDB revierte también el DDL
    (CREATE OR REPLACE TABLE/VIEW), así que con ROLLBACK la base queda
    exactamente como estaba.
    """
    con.execute("BEGIN TRANSACTION")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def claves_repetidas(con: duckdb.DuckDBPyConnection,
                     claves: dict[str, str]) -> dict[str, int]:
    """Cuántos valores repetidos tiene la clave de cada vista: {vista: n}.

    Solo devuelve las vistas con repeticiones. Una dimensión con la clave
    repetida multiplica las filas de todo lo que se une a ella, y el error no
    se ve hasta que alguien cuadra una cifra a mano.
    """
    repetidas = {}
    for vista, clave in claves.items():
        n = con.execute(
            f'SELECT count(*) FROM (SELECT "{clave}" FROM "{vista}" '
            f'GROUP BY "{clave}" HAVING count(*) > 1)'
        ).fetchone()[0]
        if n:
            repetidas[vista] = n
    return repetidas


def tablas_existentes(con: duckdb.DuckDBPyConnection) -> set[str]:
    filas = con.execute(
        "SELECT table_name FROM information_schema.tables"
    ).fetchall()
    return {f[0] for f in filas}


def aplicar_vistas(con: duckdb.DuckDBPyConnection, sql_path: Path,
                   requeridas: Iterable[str] = ()) -> None:
    """Ejecuta el archivo de vistas SQL contra la base.

    Comprueba primero que estén las tablas que las vistas necesitan: si falta
    alguna, DuckDB abortaría a mitad del archivo con un "Table does not exist"
    que no dice qué hacer, y encima dejaría media capa de vistas creada. Aquí
    se falla antes y con el nombre de lo que falta.
    """
    if not sql_path.exists():
        logger.warning(f"No se encontró {sql_path}; se omite la capa de vistas")
        return

    faltantes = sorted(set(requeridas) - tablas_existentes(con))
    if faltantes:
        raise RuntimeError(
            "No se puede aplicar la capa de vistas: faltan las tablas "
            f"{', '.join(faltantes)}. Verifica que el informe se haya pedido "
            "con esas tablas y que el período tenga datos."
        )

    con.execute(sql_path.read_text(encoding="utf-8"))
    logger.info(f"Capa de vistas aplicada desde {sql_path.name}")

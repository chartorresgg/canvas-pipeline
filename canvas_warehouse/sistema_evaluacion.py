"""
Carga el catálogo del Sistema de Evaluación al warehouse.

A diferencia del provisioning (`provisioning.py`), esta carga no habla con Canvas:
los CSV de `data/00_sistema_evaluacion/` son la transcripción de los tres PDF
oficiales de lineamiento, mantenidos a mano y versionados en git. Son el
"debe ser" contra el que más adelante se compararán los cursos reales.

Por eso se versionan como CSV y no como tablas dentro del .duckdb: el archivo
de base es binario y está ignorado por git, así que un cambio de puntaje de
150 a 160 pasaría inadvertido. En CSV el commit lo muestra línea a línea.

La carga es idempotente: reemplaza las tablas `raw_se_*` y vuelve a crear las
vistas. Ejecutarlo dos veces deja el mismo resultado.

Al terminar imprime SIEMPRE el cuadro de integridad. Si alguna regla sale en
FALLA el script devuelve código 1, porque un catálogo inconsistente que se
carga en silencio es peor que uno que no se carga: la primera validación
contra Canvas arrastraría el error sin que nadie lo note.

Uso:
    python -m canvas_warehouse sistema-evaluacion
"""

from typing import Optional, Sequence

from canvas_toolkit.io_utils import find_project_root
from canvas_toolkit.logging_setup import get_logger

from . import SQL_DIR
from .load import aplicar_vistas, cargar_csv, conectar, ruta_warehouse, transaccion

logger = get_logger("sistema_evaluacion")

# Archivo -> tabla cruda. El nombre de la tabla no se deriva del archivo (como
# hace load.nombre_tabla para el provisioning) porque estos CSV ya se llaman
# como la vista que producen: dejar que `dim_plan_evaluacion.csv` creara la
# tabla `raw_dim_plan_evaluacion` mezclaría dos capas en un mismo nombre.
CATALOGO = {
    "dim_modelo_evaluacion.csv":   "raw_se_modelo_evaluacion",
    "dim_tipo_actividad.csv":      "raw_se_tipo_actividad",
    "dim_plan_evaluacion.csv":     "raw_se_plan_evaluacion",
    "dim_plan_aplicabilidad.csv":  "raw_se_plan_aplicabilidad",
    "fact_actividad_plan.csv":     "raw_se_actividad_plan",
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    # Sin opciones propias; se acepta argv para que el despachador de
    # `python -m canvas_warehouse` llame igual a todos los subcomandos.
    root = find_project_root()
    origen = root / "data" / "00_sistema_evaluacion"

    faltantes = [n for n in CATALOGO if not (origen / n).exists()]
    if faltantes:
        logger.error(
            f"Faltan archivos del catálogo en {origen}: {', '.join(faltantes)}"
        )
        return 1

    db_path = ruta_warehouse(root)
    con = conectar(db_path)
    try:
        resumen = {}
        # Las cinco tablas y sus vistas se aplican enteras o no se aplican:
        # un CSV malformado a mitad no debe dejar un catálogo mezclado.
        with transaccion(con):
            for archivo, tabla in CATALOGO.items():
                resumen[tabla] = cargar_csv(con, origen / archivo, tabla)

            aplicar_vistas(con, SQL_DIR / "sistema_evaluacion.sql",
                           requeridas=list(CATALOGO.values()))

        print("\n=== CATÁLOGO DEL SISTEMA DE EVALUACIÓN ===")
        print(f"Base de datos: {db_path}\n")
        for tabla, filas in sorted(resumen.items()):
            print(f"  {tabla:<28} {filas:>6,} filas")

        print("\n--- Planes ---")
        planes = con.execute("""
            SELECT modelo_id, plan_id, niveles, tipologias,
                   duracion_semanas, total_actividades, puntaje_calculado
            FROM rpt_plan_resumen
            ORDER BY modelo_id, plan_id
        """).fetchall()
        for m, p, niv, tip, sem, act, pts in planes:
            print(f"  {p:<20} {niv:<18} {tip:<28} "
                  f"{sem:>2}s {act:>2} act {pts:>4} pts")

        print("\n--- Integridad ---")
        fallas = 0
        for regla, estado, inc, detalle in con.execute(
                "SELECT regla, estado, incidencias, detalle "
                "FROM rpt_se_integridad ORDER BY estado DESC, regla").fetchall():
            marca = "OK  " if estado == "OK" else "FALLA"
            print(f"  [{marca}] {regla}")
            if estado != "OK":
                fallas += 1
                print(f"          {inc} incidencia(s): {detalle}")

        if fallas:
            print(f"\n{fallas} regla(s) en FALLA. El catálogo NO es utilizable "
                  "para validar hasta corregirlas.")
            return 1

        print("\nTodas las reglas de integridad pasan.")
        return 0
    finally:
        con.close()


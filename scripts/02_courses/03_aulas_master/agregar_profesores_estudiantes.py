#!/usr/bin/env python3
"""Agrega profesor, correo y estudiantes activos a un Excel de cursos.

Solo lectura en Canvas. Sirve para cualquier Excel que tenga una columna con
el curso: el ID suelto (96700) o la URL (https://poli.instructure.com/courses/96700).
Pensado para los informes que se consolidan a mano, como el censo de
simuladores, pero no depende de ellos.

Por cada hoja que tenga una columna de curso, inserta después de esa columna
(o después de «NOMBRE CURSO» / «nombre_curso» si existe):
    PROFESOR             nombres, separados por « | » si hay varios
    CORREO PROFESOR      en el mismo orden que los nombres
    ESTUDIANTES ACTIVOS  matrículas de estudiante activas, una por persona

Las hojas sin columna de curso se copian tal cual. El archivo original NO se
toca: se escribe una copia <nombre>_con_profesores.xlsx al lado.

Uso:
    python scripts/02_courses/03_aulas_master/agregar_profesores_estudiantes.py [ruta.xlsx]
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional

import pandas as pd
from colorama import Fore, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasAPIError, CanvasClient
from canvas_toolkit.cli import extraer_course_id, titulo
from canvas_toolkit.docencia import consultar_docencia

init(autoreset=True)

# Columnas donde se busca el curso, en orden de preferencia. Si ninguna está,
# se prueba cualquier columna cuyo contenido sea casi todo IDs o URLs de curso.
CANDIDATAS_CURSO = ("curso_id", "course_id", "id curso", "url curso", "url")
CANDIDATAS_NOMBRE = ("nombre curso", "nombre_curso")

COL_PROFESOR = "PROFESOR"
COL_CORREO = "CORREO PROFESOR"
COL_ESTUDIANTES = "ESTUDIANTES ACTIVOS"
COL_ERROR = "ERROR CONSULTA"

HILOS = 6
TIMEOUT_HTTP = 30


def _ids(serie: pd.Series) -> pd.Series:
    return serie.map(lambda v: extraer_course_id(str(int(v)) if isinstance(v, float)
                                                 and v.is_integer() else str(v))
                     if pd.notna(v) else None)


def columna_de_curso(df: pd.DataFrame) -> Optional[str]:
    """La columna que identifica el curso, o None si la hoja no tiene."""
    por_nombre = {str(c).strip().lower(): c for c in df.columns}
    for candidata in CANDIDATAS_CURSO:
        if candidata in por_nombre and _ids(df[por_nombre[candidata]]).notna().mean() >= 0.8:
            return por_nombre[candidata]
    # Respaldo solo entre columnas cuyo nombre habla del curso: una columna
    # de conteos (items_modulo) también es "casi todo números".
    for columna in df.columns:
        nombre = str(columna).lower()
        if not any(p in nombre for p in ("curso", "course", "url")):
            continue
        if len(df) and _ids(df[columna]).notna().mean() >= 0.8:
            return columna
    return None


def _posicion(df: pd.DataFrame, columna_curso: str) -> int:
    por_nombre = {str(c).strip().lower(): c for c in df.columns}
    for candidata in CANDIDATAS_NOMBRE:
        if candidata in por_nombre:
            return df.columns.get_loc(por_nombre[candidata]) + 1
    return df.columns.get_loc(columna_curso) + 1


def consultar_todos(client: CanvasClient, ids) -> Dict[str, dict]:
    def uno(course_id: str) -> dict:
        try:
            return consultar_docencia(client, course_id).como_columnas()
        except CanvasAPIError as e:
            return {"error": f"HTTP {e.status_code or 'sin respuesta'}"}
        except Exception as e:  # noqa: BLE001 — un curso no detiene el resto
            return {"error": f"{type(e).__name__}: {e}"}

    ids = sorted(set(ids))
    with ThreadPoolExecutor(HILOS) as pool:
        resultados = list(tqdm(pool.map(uno, ids), total=len(ids),
                               desc="  Consultando cursos", unit="curso"))
    return dict(zip(ids, resultados))


def enriquecer(df: pd.DataFrame, columna_curso: str, datos: Dict[str, dict]) -> pd.DataFrame:
    df = df.drop(columns=[c for c in (COL_PROFESOR, COL_CORREO, COL_ESTUDIANTES, COL_ERROR)
                          if c in df.columns])
    ids = _ids(df[columna_curso])
    filas = [datos.get(i, {}) if i else {"error": "sin ID de curso"} for i in ids]
    pos = _posicion(df, columna_curso)
    df.insert(pos, COL_PROFESOR, [f.get("profesor", "") for f in filas])
    df.insert(pos + 1, COL_CORREO, [f.get("correo_profesor", "") for f in filas])
    df.insert(pos + 2, COL_ESTUDIANTES, [f.get("estudiantes_activos") for f in filas])
    errores = [f.get("error", "") for f in filas]
    if any(errores):
        df[COL_ERROR] = errores
    return df


def main() -> None:
    ruta = sys.argv[1] if len(sys.argv) > 1 else input("Ruta del Excel: ").strip().strip('"')
    origen = Path(ruta)
    if not origen.is_file():
        print(Fore.RED + f"❌ No existe el archivo: {origen}")
        sys.exit(1)

    titulo(f"👩‍🏫 Profesores y estudiantes — {origen.name}")
    hojas = pd.read_excel(origen, sheet_name=None)

    columnas = {nombre: columna_de_curso(df) for nombre, df in hojas.items()}
    for nombre, columna in columnas.items():
        print(Fore.WHITE + f"  Hoja «{nombre}»: "
              + (f"curso en la columna «{columna}»" if columna else "sin columna de curso, se copia igual"))
    ids = {i for nombre, columna in columnas.items() if columna
           for i in _ids(hojas[nombre][columna]) if i}
    if not ids:
        print(Fore.YELLOW + "⚠️  Ninguna hoja tiene una columna con IDs o URLs de curso.")
        return

    datos = consultar_todos(CanvasClient(timeout=TIMEOUT_HTTP), ids)

    destino = origen.with_name(f"{origen.stem}_con_profesores.xlsx")
    with pd.ExcelWriter(destino, engine="openpyxl") as writer:
        for nombre, df in hojas.items():
            if columnas[nombre]:
                df = enriquecer(df, columnas[nombre], datos)
            df.to_excel(writer, sheet_name=nombre, index=False)

    errores = sum(1 for d in datos.values() if "error" in d)
    sin_profesor = sum(1 for d in datos.values()
                       if d.get("profesor") == "Sin profesor asignado")
    print(Fore.GREEN + f"\n✅ Archivo generado: {destino}")
    print(Fore.WHITE + f"   {len(datos)} curso(s) consultado(s), "
                       f"{sum(d.get('estudiantes_activos') or 0 for d in datos.values())} "
                       f"estudiantes activos en total")
    if sin_profesor:
        print(Fore.YELLOW + f"   ⚠️  {sin_profesor} curso(s) sin profesor asignado")
    if errores:
        print(Fore.RED + f"   ⚠️  {errores} curso(s) no se pudieron consultar (columna «{COL_ERROR}»)")


if __name__ == "__main__":
    main()

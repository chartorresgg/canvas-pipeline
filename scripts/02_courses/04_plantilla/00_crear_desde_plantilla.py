#!/usr/bin/env python3
"""
Crea cursos en Canvas a partir de un Excel y copia el contenido de un curso plantilla.

Consolida la funcionalidad de:
  - 13 - CrearSemilleros.py    (cursos desde Excel + migración de contenido)
  - 9_CreateCourse.py          (cursos de inducción hardcodeados)
  - 11 - CrearMódulosInducción.py (módulos de inducción hardcodeados)

Excel de entrada (cursos_plantilla.xlsx en la misma carpeta):
  Columna requerida : NOMBRE_CURSO
  Columnas opcionales: ID_SIS, ACCOUNT_ID, TERM_ID, SOURCE_COURSE_ID

Al arrancar pregunta el modo: simulación (dry-run), que comprueba en Canvas la
cuenta, el curso plantilla y que el ID SIS esté libre, sin crear nada; o
ejecución real, que pide confirmación.

Los valores opcionales por columna se completan con los defaults que se
ingresan de forma interactiva al iniciar el script.
"""

import sys
from urllib.parse import quote
import pandas as pd
from pathlib import Path
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient, config
from canvas_toolkit.cli import preguntar_modo
from canvas_toolkit.io_utils import generate_timestamp, save_excel

init(autoreset=True)

BAR = "─" * 60
EXCEL_FILE = Path(__file__).resolve().parent / "cursos_plantilla.xlsx"


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def crear_curso(client: CanvasClient, nombre: str, account_id: str,
                sis_id: str | None, term_id: str | None) -> dict | None:
    payload: dict = {"course": {"name": nombre}}
    if sis_id:
        payload["course"]["sis_course_id"] = sis_id
    if term_id:
        payload["course"]["enrollment_term_id"] = int(term_id)

    response = client.request("POST", f"accounts/{account_id}/courses", json=payload)
    if response.status_code in (200, 201):
        return response.json()
    print(Fore.RED + f"  ❌ Error al crear '{nombre}': HTTP {response.status_code}")
    return None


def iniciar_migracion(client: CanvasClient, course_id: int, source_id: str) -> dict | None:
    payload = {
        "migration_type": "course_copy_importer",
        "settings": {"source_course_id": int(source_id)},
    }
    response = client.request("POST", f"courses/{course_id}/content_migrations", json=payload)
    if response.status_code in (200, 201):
        return response.json()
    print(Fore.RED + f"  ❌ Error al iniciar migración para curso {course_id}: HTTP {response.status_code}")
    return None


def _pedir(prompt: str, default: str = "") -> str:
    sufijo = f" [{default}]" if default else ""
    valor = input(Fore.YELLOW + f"{prompt}{sufijo}: " + Style.RESET_ALL).strip()
    return valor if valor else default


def _valor_fila(row, col: str, default: str) -> str:
    """Devuelve el valor de la columna si existe y no está vacío, o el default."""
    val = row.get(col, "")
    # Una columna numérica con celdas vacías llega como decimal: 1343.0
    if isinstance(val, float) and val.is_integer():
        val = int(val)
    val = str(val).strip()
    return val if val and val.lower() != "nan" else default


def problemas_de_fila(client: CanvasClient, account_id: str, source_id: str,
                      sis_id: str | None, term_id: str | None, sis_vistos: set,
                      cache: dict) -> list[str]:
    """Lo que impediría crear el curso. Solo lee de Canvas; vacío = todo bien."""
    def existe(endpoint: str) -> bool:
        if endpoint not in cache:
            cache[endpoint] = client.request("GET", endpoint).status_code == 200
        return cache[endpoint]

    problemas = []
    if not existe(f"accounts/{account_id}"):
        problemas.append(f"La cuenta {account_id} no existe o no es accesible")
    if not existe(f"courses/{source_id}"):
        problemas.append(f"El curso plantilla {source_id} no existe o no es accesible")
    if term_id and not term_id.isdigit():
        problemas.append(f"TERM_ID debe ser un número: {term_id}")
    if sis_id:
        if sis_id in sis_vistos:
            problemas.append(f"ID_SIS repetido en el Excel: {sis_id}")
        elif existe(f"courses/sis_course_id:{quote(sis_id, safe='')}"):
            problemas.append(f"Ya existe un curso con el ID_SIS {sis_id}")
        sis_vistos.add(sis_id)
    return problemas


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Crear cursos desde plantilla")

    if not EXCEL_FILE.exists():
        print(Fore.RED + f"❌ No se encontró: {EXCEL_FILE}")
        print(Fore.WHITE + "   Crea el archivo con al menos la columna NOMBRE_CURSO.")
        sys.exit(1)

    try:
        df = pd.read_excel(EXCEL_FILE)
    except Exception as e:
        print(Fore.RED + f"❌ Error al leer Excel: {e}")
        sys.exit(1)

    df.columns = [str(c).strip().upper() for c in df.columns]

    if "NOMBRE_CURSO" not in df.columns:
        print(Fore.RED + "❌ El Excel debe tener la columna NOMBRE_CURSO.")
        sys.exit(1)

    print(Fore.WHITE + f"\n  Cursos en el Excel: {len(df)}")
    print(Fore.WHITE + f"  Columnas: {', '.join(df.columns)}")

    titulo("⚙️  Valores por defecto")
    print(Fore.WHITE + "(Se aplican a filas sin esa columna o con valor vacío)\n")
    default_account = _pedir("Account ID", config.CANVAS_ACCOUNT_ID)
    default_source  = _pedir("Source Course ID (plantilla / blueprint)")
    default_term    = _pedir("Term ID          (Enter para omitir)")

    if not default_source:
        print(Fore.RED + "❌ Source Course ID es obligatorio.")
        sys.exit(1)

    dry_run = preguntar_modo()
    client = CanvasClient()
    resultados = []
    sis_vistos: set = set()
    cache: dict = {}

    titulo(f"{'🧪 Simulando' if dry_run else '🚀 Procesando'} {len(df)} curso(s)...")
    barra = tqdm(df.iterrows(), total=len(df), desc="Creando", unit="curso",
                  bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")

    for _, row in barra:
        nombre     = _valor_fila(row, "NOMBRE_CURSO",     "")
        sis_id     = _valor_fila(row, "ID_SIS",           "") or None
        account_id = _valor_fila(row, "ACCOUNT_ID",       default_account)
        term_id    = _valor_fila(row, "TERM_ID",          default_term)   or None
        source_id  = _valor_fila(row, "SOURCE_COURSE_ID", default_source)

        if not nombre:
            tqdm.write(Fore.YELLOW + "  ⚠️  Fila sin NOMBRE_CURSO — omitida")
            resultados.append({"NOMBRE_CURSO": "", "ID_SIS": "", "ACCOUNT_ID": account_id,
                                "SOURCE_COURSE_ID": source_id, "NUEVO_ID": "",
                                "RESULTADO": "Omitida", "ERROR": "Sin nombre"})
            continue

        if dry_run:
            problemas = problemas_de_fila(client, account_id, source_id, sis_id,
                                          term_id, sis_vistos, cache)
            tqdm.write(Fore.RED + f"  ❌ {nombre}: {'; '.join(problemas)}" if problemas
                       else Fore.MAGENTA + f"  🧪 [SIMULADO] Se crearía: {nombre}")
            resultados.append({"NOMBRE_CURSO": nombre, "ID_SIS": sis_id or "",
                                "ACCOUNT_ID": account_id, "SOURCE_COURSE_ID": source_id,
                                "NUEVO_ID": "", "RESULTADO": "Fallo" if problemas else "Simulado",
                                "ERROR": "; ".join(problemas)})
            continue

        curso = crear_curso(client, nombre, account_id, sis_id, term_id)
        if not curso:
            resultados.append({"NOMBRE_CURSO": nombre, "ID_SIS": sis_id or "",
                                "ACCOUNT_ID": account_id, "SOURCE_COURSE_ID": source_id,
                                "NUEVO_ID": "", "RESULTADO": "Fallo", "ERROR": "No se pudo crear el curso"})
            continue

        nuevo_id = curso["id"]
        tqdm.write(Fore.GREEN + f"  ✅ Creado: {nombre} (ID {nuevo_id})")

        migracion = iniciar_migracion(client, nuevo_id, source_id)
        if migracion:
            tqdm.write(Fore.WHITE + f"     ↳ Migración {migracion.get('id')} iniciada — "
                                     f"estado: {migracion.get('workflow_state', '?')}")
            resultado, error = "Exitoso", ""
        else:
            resultado, error = "Parcial (sin migración)", "No se pudo iniciar la migración de contenido"

        resultados.append({
            "NOMBRE_CURSO":    nombre,
            "ID_SIS":          sis_id or "",
            "ACCOUNT_ID":      account_id,
            "SOURCE_COURSE_ID": source_id,
            "NUEVO_ID":        nuevo_id,
            "RESULTADO":       resultado,
            "ERROR":           error,
        })

    barra.close()

    output_dir = Path(__file__).resolve().parents[3] / "data" / "02_courses" / "plantilla"
    output_dir.mkdir(parents=True, exist_ok=True)
    reporte = output_dir / f"cursos_creados_{generate_timestamp()}{'_simulado' if dry_run else ''}.xlsx"
    save_excel(resultados, reporte, sheet_name="Resultados")

    exitosos = sum(1 for r in resultados if r["RESULTADO"] in ("Exitoso", "Simulado"))
    titulo(f"📊 Resumen: {exitosos}/{len(resultados)} "
           f"{'se crearían (simulación: no se creó nada)' if dry_run else 'exitosos'}")
    print(Fore.GREEN + f"📊 Reporte: {reporte}")
    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

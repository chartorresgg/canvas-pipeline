#!/usr/bin/env python3
"""
Aplica fechas de actividades a los cursos de un periodo de Canvas, a partir
de una plantilla de offsets relativos (semana/día respecto al inicio de
clases) en vez de fechas absolutas fijas como activitiesmaster.csv.

Detecta automáticamente qué cursos del término son nuevos (no se les ha
aplicado fechas todavía) usando un registro local por término, sin tener
que releer curso por curso en cada corrida -- solo UNA llamada paginada
para listar los cursos del término, comparada contra el registro.

Fuentes (solo lectura, nunca se modifican). Por defecto ambas viven junto a
este script; se pueden reubicar con la variable de entorno FECHAS_SOURCE_DIR:
- Plantilla de actividades: "Calendario de actividades - Oferta Académica
  Virtual.xlsx". Cada hoja tiene actividades de ejemplo ya fechadas para un
  periodo de referencia que inicia clases el 2026-05-05; el offset de cada
  actividad respecto a esa fecha es lo que se reproyecta sobre el periodo real.
- Periodos: terms_power_bi.csv, columna "ID TERM CANVAS" (= canvas_term_id),
  de donde se obtiene el nivel de estudio (Pregrado/Posgrado, decide qué hoja
  usar) y la fecha real de inicio/fin de clases del periodo (reemplaza el
  ancla 2026-05-05).

Nota: se ignora la columna MODELO INSTRUCCIONAL de la plantilla -- se aplica
la misma lista de actividades a todos los cursos del término, sin distinguir
Escenarios/Tradicional/Unidades.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import generate_timestamp, save_excel

init(autoreset=True)

ACCOUNT_ID = 1
BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)

# Los dos insumos viven por defecto junto a este script. Se puede apuntar a
# otra carpeta con la variable de entorno FECHAS_SOURCE_DIR (mismo patrón que
# DOCENTES_SOURCE_DIR en 01_enrollment_docentes.py).
SCRIPT_DIR = Path(__file__).resolve().parent
FECHAS_SOURCE_DIR = Path(os.getenv("FECHAS_SOURCE_DIR", str(SCRIPT_DIR)))

PLANTILLA_FILE = FECHAS_SOURCE_DIR / "Calendario de actividades - Oferta Académica Virtual.xlsx"
TERMS_POWER_BI_FILE = FECHAS_SOURCE_DIR / "terms_power_bi.csv"

MODELOS_EXCLUIDOS: set = set()


@dataclass(frozen=True)
class ActividadPlantilla:
    tipo: str
    nombre: str
    offset_inicio: timedelta
    offset_fin: timedelta


@dataclass(frozen=True)
class Periodo:
    canvas_term_id: int
    nivel_estudio: str
    inicio_clases: datetime
    fin_clases: datetime
    name_term: str


# ── Plantilla de actividades ─────────────────────────────────────────────

def _hoja_para_nivel(nivel_estudio: str) -> str:
    nivel = nivel_estudio.strip().lower()
    if nivel == "pregrado":
        return "Pregrado"
    if nivel == "posgrado":
        return "Posgrado"
    raise ValueError(f"Nivel de estudio no soportado: '{nivel_estudio}' (se esperaba Pregrado/Posgrado)")


def _es_marcador_bloque(nombre: Any, modelo: Any) -> Optional[str]:
    """Si la fila es un título de bloque, devuelve 'segundo' o 'transversal';
    si es una fila normal, devuelve None.

    Las dos hojas marcan los bloques de forma distinta, así que se revisan
    ambas columnas: Pregrado los pone en MODELO ('2° BLOQUE' / 'BLOQUE
    TRANSVERSAL') y Posgrado en el nombre ('ACTIVIDADES DE SEGUNDO BLOQUE' /
    'ACTIVIDADES DE BLOQUE TRANSVERSAL')."""
    for campo in (str(nombre).strip().lower(), str(modelo).strip().lower()):
        if "bloque transversal" in campo:
            return "transversal"
        if "segundo bloque" in campo or campo in ("2° bloque", "2 bloque"):
            return "segundo"
    return None


def cargar_plantilla_actividades(nivel_estudio: str, plantilla_file: Path = PLANTILLA_FILE,
                                  semanas_periodo: int = 8) -> List[ActividadPlantilla]:
    """Carga la hoja Pregrado/Posgrado y devuelve las actividades como
    offsets relativos al inicio de clases de referencia de esa hoja.

    El ancla no es una constante fija: se deriva de la propia hoja (la
    actividad más temprana, llevada a su martes de referencia), de modo que
    si se actualiza el periodo base de la plantilla el cálculo sigue siendo
    correcto. Pregrado arranca 2026-05-05 y Posgrado 2026-09-22, por ejemplo.

    Cada hoja tiene tres bloques separados por filas de título:
      - Bloque 1 (semanas 1-8): siempre se incluye.
      - Segundo bloque (duplicado para otro periodo): siempre se ignora.
      - Bloque transversal (semanas 1-16): se incluye solo si semanas_periodo >= 16.
    """
    hoja = _hoja_para_nivel(nivel_estudio)
    fila_encabezado = 3 if hoja == "Pregrado" else 4
    df = pd.read_excel(plantilla_file, sheet_name=hoja, header=fila_encabezado)
    df.columns = [str(c).strip() for c in df.columns]

    if hoja == "Pregrado":
        col_nombre, col_tipo, col_modelo = "ACTIVIDAD", "TIPO DE ACTIVIDAD", "MODELO INSTRUCCIONAL"
        col_inicio, col_fin = "INICIO", "FECHA FIN"
    else:
        col_nombre, col_tipo, col_modelo = "NOMBRE DE LA ACTIVIDAD", "TIPO DE ACTIVIDAD", "MODELO INSTRUCCIONAL"
        col_inicio, col_fin = "INICIO", "FIN"

    bloque_actual = "primero"  # "primero" | "segundo" | "transversal"

    # Primer paso: recolectar las actividades incluidas con sus fechas
    # absolutas. El ancla se calcula después, a partir de la más temprana.
    crudas = []  # (tipo, nombre, inicio, fin)
    vistos = set()

    for _, row in df.iterrows():
        nombre = row.get(col_nombre)
        tipo = row.get(col_tipo)
        inicio = row.get(col_inicio)
        fin = row.get(col_fin)
        modelo = row.get(col_modelo)

        if str(modelo).strip().lower() in MODELOS_EXCLUIDOS:
            continue

        # Detectar filas de título de bloque (en cualquiera de las dos hojas)
        marcador = _es_marcador_bloque(nombre, modelo)
        if marcador:
            bloque_actual = marcador
            continue

        # Ignorar siempre el segundo bloque (duplicado de otro periodo)
        if bloque_actual == "segundo":
            continue

        # Ignorar el bloque transversal si el periodo es de 8 semanas
        if bloque_actual == "transversal" and semanas_periodo < 16:
            continue

        if pd.isna(nombre) or pd.isna(tipo) or pd.isna(inicio) or pd.isna(fin):
            continue

        # Saltar filas de encabezado repetidas dentro de la hoja
        if str(inicio).strip().upper() == col_inicio.upper():
            continue

        nombre = str(nombre).strip()
        tipo = str(tipo).strip()
        # Se normaliza a solo fecha (sin hora): en Posgrado, INICIO/FIN no
        # traen hora real (quedan en 00:00:00); la hora correcta para
        # Canvas se fija aparte en calcular_fechas_actividades.
        inicio = pd.to_datetime(inicio).normalize()
        fin = pd.to_datetime(fin).normalize()

        clave = (tipo, nombre, inicio, fin)
        if clave in vistos:
            continue
        vistos.add(clave)
        crudas.append((tipo, nombre, inicio, fin))

    if not crudas:
        return []

    # El ancla de la plantilla = martes de la semana 1 de su periodo de
    # referencia, tomado como la actividad más temprana llevada a su martes.
    ancla = _martes_de_referencia(min(inicio for _, _, inicio, _ in crudas))

    return [
        ActividadPlantilla(
            tipo=tipo, nombre=nombre,
            offset_inicio=inicio - ancla, offset_fin=fin - ancla,
        )
        for tipo, nombre, inicio, fin in crudas
    ]


# ── Resolución de periodo ────────────────────────────────────────────────

def resolver_periodo(canvas_term_id: int, terms_file: Path = TERMS_POWER_BI_FILE) -> Periodo:
    df = pd.read_csv(terms_file, encoding="utf-8")
    df.columns = [str(c).strip() for c in df.columns]

    fila = df[df["ID TERM CANVAS"] == canvas_term_id]
    if fila.empty:
        raise ValueError(f"canvas_term_id {canvas_term_id} no encontrado en {terms_file.name}")

    fila = fila.iloc[0]
    return Periodo(
        canvas_term_id=canvas_term_id,
        nivel_estudio=str(fila["NIVEL DE ESTUDIO"]).strip(),
        inicio_clases=pd.to_datetime(fila["INICIO DE CLASES"]),
        fin_clases=pd.to_datetime(fila["FIN DE CLASES"]),
        name_term=str(fila["NAME TERM"]).strip(),
    )


# ── Cálculo de fechas reales del periodo ─────────────────────────────────

HORA_INICIO_ACTIVIDAD = "05:00:00"
HORA_FIN_ACTIVIDAD = "04:55:59"

# El "reloj" de actividades (semana 1, semana 2, ...) siempre arranca en
# martes, sin importar qué día caiga INICIO DE CLASES -- igual al ancla de
# la plantilla (2026-05-05, también martes). Por eso el cálculo de offsets
# no se hace contra INICIO DE CLASES directamente, sino contra el martes
# inmediatamente anterior o igual a esa fecha.
DIA_SEMANA_ANCLA = 1  # lunes=0 ... martes=1 ... domingo=6


def _martes_de_referencia(fecha: datetime) -> datetime:
    fecha = fecha.normalize() if hasattr(fecha, "normalize") else pd.Timestamp(fecha).normalize()
    dias_desde_martes = (fecha.weekday() - DIA_SEMANA_ANCLA) % 7
    return fecha - timedelta(days=dias_desde_martes)


def calcular_fechas_actividades(periodo: Periodo, plantilla_file: Path = PLANTILLA_FILE) -> pd.DataFrame:
    """Reproyecta la plantilla de actividades sobre la fecha real de inicio
    de clases del periodo. Devuelve un DataFrame con el mismo esquema que
    activitiesmaster.csv (tipo, nombre, fecha_inicio, fecha_fin).

    La hora se fija a HORA_INICIO_ACTIVIDAD/HORA_FIN_ACTIVIDAD (igual al
    patrón ya usado en activitiesmaster.csv) en vez de heredar la hora de
    la plantilla, porque en la hoja Posgrado INICIO/FIN no traen hora real.

    El ancla de offsets es el martes inmediatamente anterior o igual a
    INICIO DE CLASES (ver DIA_SEMANA_ANCLA), no INICIO DE CLASES en sí,
    porque las semanas de actividades siempre arrancan en martes."""
    duracion_dias = (pd.Timestamp(periodo.fin_clases) - pd.Timestamp(periodo.inicio_clases)).days
    semanas_periodo = round(duracion_dias / 7)
    actividades = cargar_plantilla_actividades(periodo.nivel_estudio, plantilla_file, semanas_periodo)
    inicio_clases = _martes_de_referencia(periodo.inicio_clases)

    filas = []
    for act in actividades:
        fecha_inicio = inicio_clases + act.offset_inicio
        fecha_fin = inicio_clases + act.offset_fin
        filas.append({
            "tipo": act.tipo,
            "nombre": act.nombre,
            "fecha_inicio": f"{fecha_inicio.strftime('%Y-%m-%d')}T{HORA_INICIO_ACTIVIDAD}Z",
            "fecha_fin": f"{fecha_fin.strftime('%Y-%m-%d')}T{HORA_FIN_ACTIVIDAD}Z",
        })

    return pd.DataFrame(filas)


OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "04_activities" / "assignments"


# ── Registro de cursos procesados ────────────────────────────────────────

def registro_path(canvas_term_id: int, output_dir: Path) -> Path:
    return output_dir / f"procesados_{canvas_term_id}.csv"

def cargar_registro_procesados(canvas_term_id: int, output_dir: Path) -> set:
    """Devuelve el conjunto de course_id ya procesados para este término.
    Vacío si es la primera vez que se corre el script para ese término."""
    path = registro_path(canvas_term_id, output_dir)
    if not path.exists():
        return set()
    df = pd.read_csv(path)
    return set(df["course_id"].astype(int))


def cursos_pendientes(cursos_del_termino: List[dict], procesados: set) -> List[dict]:
    """Dada la lista completa de cursos del término (obtenida con UNA sola
    llamada paginada a accounts/{id}/courses, sin releer curso por curso) y
    el conjunto de course_id ya registrados, devuelve solo los cursos
    nuevos que faltan procesar."""
    return [c for c in cursos_del_termino if c["id"] not in procesados]


def registrar_procesados(canvas_term_id: int, output_dir: Path, cursos: List[dict]) -> None:
    path = registro_path(canvas_term_id, output_dir)
    nuevas_filas = pd.DataFrame([{
        "course_id": c["id"],
        "sis_course_id": c.get("sis_course_id", ""),
        "fecha_procesado": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    } for c in cursos])

    if path.exists():
        existentes = pd.read_csv(path)
        nuevas_filas = pd.concat([existentes, nuevas_filas], ignore_index=True)

    output_dir.mkdir(parents=True, exist_ok=True)
    nuevas_filas.to_csv(path, index=False)


# ── Integración con Canvas ───────────────────────────────────────────────

def listar_cursos_termino(client: CanvasClient, canvas_term_id: int) -> List[Dict[str, Any]]:
    """Lista TODOS los cursos del término con una sola llamada paginada
    (sin releer curso por curso), igual al patrón ya usado en
    06_auditoria_cursos.py (CanvasAPI.obtener_cursos_por_periodo)."""
    return list(client.paginate(
        f"accounts/{ACCOUNT_ID}/courses",
        params={"enrollment_term_id": canvas_term_id, "per_page": 100},
        operation=f"Listar cursos del término {canvas_term_id}",
    ))


def aplicar_fechas_a_curso(client: CanvasClient, course_id: int,
                            df_actividades: pd.DataFrame) -> List[Dict[str, Any]]:
    """Aplica las fechas calculadas a las actividades de un curso, emparejando
    por nombre exacto (case-insensitive, trim) -- mismo criterio de
    aplicar_fechas_a_curso en 06_auditoria_cursos.py."""
    actividades_canvas = list(client.paginate(
        f"courses/{course_id}/assignments",
        operation=f"Listar actividades del curso {course_id}",
    ))

    aplicadas = []
    for _, act in df_actividades.iterrows():
        nombre = act["nombre"].strip().lower()
        actividad = next(
            (a for a in actividades_canvas if a.get("name") and a["name"].strip().lower() == nombre),
            None,
        )
        if not actividad:
            continue

        resultado = client.put(
            f"courses/{course_id}/assignments/{actividad['id']}",
            data={
                "assignment[unlock_at]": act["fecha_inicio"],
                "assignment[due_at]": act["fecha_fin"],
                "assignment[lock_at]": act["fecha_fin"],
            },
            operation=f"Actualizar fechas '{actividad['name']}' en curso {course_id}",
        )
        aplicadas.append({
            "actividad": actividad["name"],
            "fecha_inicio": act["fecha_inicio"],
            "fecha_fin": act["fecha_fin"],
            "success": resultado is not None,
        })

    return aplicadas


# ── Menú interactivo ──────────────────────────────────────────────────────

def preguntar_modo() -> bool:
    """Pregunta al usuario si desea simular (dry-run) o ejecutar de verdad."""
    print(Fore.CYAN + "\n¿Cómo deseas ejecutar el proceso?")
    print(Fore.WHITE + "  1) 🧪 Simulación (dry-run) — valida todo, sin hacer cambios en Canvas")
    print(Fore.WHITE + "  2) 🚀 Ejecución real — aplica los cambios en Canvas")

    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2]: " + Style.RESET_ALL).strip()
        if opcion == "1":
            return True
        if opcion == "2":
            confirm = input(Fore.RED + "⚠️  Esto hará cambios reales en Canvas. ¿Confirmas? (s/n): "
                                        + Style.RESET_ALL).strip().lower()
            if confirm in ("s", "si", "sí", "y", "yes"):
                return False
            print(Fore.YELLOW + "Cancelado, vuelve a elegir.")
        else:
            print(Fore.RED + "Opción inválida, ingresa 1 o 2.")


def procesar_cursos(client: CanvasClient, cursos: List[Dict[str, Any]], df_actividades: pd.DataFrame,
                     canvas_term_id: int, dry_run: bool) -> List[Dict[str, Any]]:
    resultados = []
    barra = tqdm(cursos, desc="Procesando cursos", unit="curso",
                  bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")

    for curso in barra:
        course_id = curso["id"]
        nombre_curso = curso.get("name", "Sin nombre")

        if dry_run:
            tqdm.write(Fore.MAGENTA + f"   🧪 [SIMULADO] Curso {course_id} — {nombre_curso}: "
                                       f"se aplicarían {len(df_actividades)} actividades")
            continue

        aplicadas = aplicar_fechas_a_curso(client, course_id, df_actividades)
        for item in aplicadas:
            resultados.append({
                "Curso_ID": course_id,
                "Curso_Nombre": nombre_curso,
                "Actividad": item["actividad"],
                "Fecha_Inicio": item["fecha_inicio"],
                "Fecha_Fin": item["fecha_fin"],
                "Resultado": "Éxito" if item["success"] else "Fallo",
            })
        tqdm.write(Fore.GREEN + f"   ✅ Curso {course_id} — {nombre_curso}: "
                                 f"{len(aplicadas)}/{len(df_actividades)} actividades emparejadas")

    barra.close()

    if not dry_run and cursos:
        registrar_procesados(canvas_term_id, OUTPUT_DIR, cursos)

    return resultados


def guardar_reporte(resultados: List[Dict[str, Any]], canvas_term_id: int, dry_run: bool) -> Optional[Path]:
    if not resultados:
        return None
    sufijo = "_simulado" if dry_run else ""
    timestamp = generate_timestamp()
    path = OUTPUT_DIR / f"fechas_aplicadas_{canvas_term_id}_{timestamp}{sufijo}.xlsx"
    save_excel(resultados, path, sheet_name="Resultados")
    return path


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Aplicar fechas de actividades por periodo")

    canvas_term_id = int(input(Fore.YELLOW + "\nIngrese el canvas_term_id: " + Style.RESET_ALL).strip())

    periodo = resolver_periodo(canvas_term_id)
    print(Fore.WHITE + f"\nPeriodo {periodo.canvas_term_id} — {periodo.name_term}")
    print(Fore.WHITE + f"  Nivel de estudio: {periodo.nivel_estudio}")
    print(Fore.WHITE + f"  Inicio de clases: {periodo.inicio_clases.date()}")
    print(Fore.WHITE + f"  Fin de clases:    {periodo.fin_clases.date()}")

    df_actividades = calcular_fechas_actividades(periodo)
    print(Fore.WHITE + f"\nActividades calculadas desde la plantilla: {len(df_actividades)}")

    client = CanvasClient()
    cursos = listar_cursos_termino(client, canvas_term_id)
    print(Fore.WHITE + f"Cursos encontrados en el término: {len(cursos)}")

    procesados = cargar_registro_procesados(canvas_term_id, OUTPUT_DIR)
    nuevos = cursos_pendientes(cursos, procesados)
    print(Fore.WHITE + f"  • Cursos nuevos (sin fechas aplicadas aún): {len(nuevos)}")
    print(Fore.WHITE + f"  • Cursos ya procesados anteriormente:       {len(cursos) - len(nuevos)}")

    print(Fore.CYAN + "\n¿Qué deseas hacer?")
    print(Fore.WHITE + "  1) Aplicar fechas solo a los cursos NUEVOS")
    print(Fore.WHITE + "  2) Aplicar fechas a TODOS los cursos del término")
    print(Fore.WHITE + "  3) Salir")

    opcion = input(Fore.YELLOW + "\nElige una opción [1/2/3]: " + Style.RESET_ALL).strip()
    if opcion == "3":
        print(Fore.YELLOW + "Operación cancelada.")
        return
    if opcion not in ("1", "2"):
        print(Fore.RED + "Opción inválida.")
        return

    cursos_objetivo = nuevos if opcion == "1" else cursos
    if not cursos_objetivo:
        print(Fore.YELLOW + "No hay cursos para procesar.")
        return

    dry_run = preguntar_modo()
    modo = "🧪 SIMULACIÓN (dry-run)" if dry_run else "🚀 EJECUCIÓN REAL"
    titulo(f"{modo} — {len(cursos_objetivo)} curso(s) del término {canvas_term_id}")

    resultados = procesar_cursos(client, cursos_objetivo, df_actividades, canvas_term_id, dry_run)

    reporte = guardar_reporte(resultados, canvas_term_id, dry_run)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte de Excel: {reporte}")

    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

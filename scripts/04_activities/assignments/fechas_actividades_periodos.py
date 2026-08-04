#!/usr/bin/env python3
"""
Aplica fechas de actividades a los cursos de un periodo de Canvas, a partir
de una plantilla de offsets relativos (semana/día respecto al inicio de
clases) en vez de fechas absolutas fijas como activitiesmaster.csv.

Detecta automáticamente qué cursos del término son nuevos (no se les ha
aplicado fechas todavía) usando un registro local por término, sin tener
que releer curso por curso en cada corrida -- solo UNA llamada paginada
para listar los cursos del término, comparada contra el registro.

Lo primero que se elige es el NIVEL DE ESTUDIO (Pregrado o Posgrado): todo lo
que sigue queda acotado a ese nivel, y se puede volver para cambiarlo. Dentro
del nivel hay dos modos de uso:
1. Lote: procesa de una vez todos los periodos de ese nivel cuyo INICIO DE
   CLASES va de hace DIAS_RETROSPECTIVA días en adelante (los futuros y los
   que acaban de empezar), sin teclear ningún periodo. Siempre simula primero
   y pide confirmación antes de escribir.
2. Periodo específico: se indica el INGRESO y se procesa solo ese. Un INGRESO
   de otro nivel se rechaza.

Fuentes (solo lectura, nunca se modifican). Por defecto ambas viven junto a
este script; se pueden reubicar con la variable de entorno FECHAS_SOURCE_DIR:
- Plantilla de actividades: "Calendario de actividades - Oferta Académica
  Virtual.xlsx". Cada hoja tiene actividades de ejemplo ya fechadas para un
  periodo de referencia que inicia clases el 2026-05-05; el offset de cada
  actividad respecto a esa fecha es lo que se reproyecta sobre el periodo real.
- Periodos: terms_power_bi.csv. El periodo se elige por su INGRESO (primera
  columna, p. ej. "202680-K1"), de donde se obtienen el canvas_term_id
  ("ID TERM CANVAS"), el nivel de estudio (Pregrado/Posgrado, decide qué hoja
  usar) y la fecha real de inicio/fin de clases del periodo (reemplaza el
  ancla 2026-05-05).

Nota: se ignora la columna MODELO INSTRUCCIONAL de la plantilla -- se aplica
la misma lista de actividades a todos los cursos del término, sin distinguir
Escenarios/Tradicional/Unidades.

El modo simulación (dry-run) hace el mismo emparejamiento contra Canvas que la
ejecución real, pero solo con lecturas: reporta cuántas actividades coinciden,
cuáles no existen en el curso y cuáles cambiarían de fecha. Un curso solo se
marca como procesado si al menos una actividad se aplicó con éxito.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient, CanvasAPIError
from canvas_toolkit.io_utils import generate_timestamp, save_csv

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
    ingreso: str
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


@lru_cache(maxsize=None)
def cargar_plantilla_actividades(nivel_estudio: str, plantilla_file: Path = PLANTILLA_FILE,
                                  semanas_periodo: int = 8) -> List[ActividadPlantilla]:
    """Carga la hoja Pregrado/Posgrado y devuelve las actividades como
    offsets relativos al inicio de clases de referencia de esa hoja.

    El resultado se cachea: en una corrida en lote la misma hoja se pide una
    vez por periodo, y sin caché se releería el Excel (y se repetiría el
    aviso de nombres duplicados) tantas veces como periodos haya. Las
    ActividadPlantilla son inmutables, así que compartir la lista es seguro.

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

    crudas = _resolver_colisiones_de_nombre(crudas)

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


def _resolver_colisiones_de_nombre(crudas: List[tuple]) -> List[tuple]:
    """Deja una sola fila por nombre de actividad, avisando de las descartadas.

    El emparejamiento con Canvas es por nombre (ver aplicar_plan), así que dos
    filas con el MISMO nombre y fechas distintas se traducen en dos PUT al
    mismo assignment: ganaba la última, que es la que está más abajo en la hoja
    -- no necesariamente la correcta. Hoy pasa en Pregrado con 'Unidad 2 -
    Actividad de entrega 1' y 'Unidad 4 - Actividad de entrega 2', que
    aparecen tanto en el bloque de 8 semanas como más adelante.

    Se conserva la PRIMERA aparición (la del bloque más temprano, que es la
    que corresponde al periodo que se está fechando) y se avisa por consola
    para que se corrija en el Excel. Las filas idénticas ya se filtraron
    antes con 'vistos', así que lo que llega aquí son colisiones reales."""
    por_nombre: Dict[str, tuple] = {}
    descartadas: List[Tuple[tuple, tuple]] = []  # (conservada, descartada)

    for fila in crudas:
        clave = fila[1].strip().lower()
        if clave in por_nombre:
            descartadas.append((por_nombre[clave], fila))
            continue
        por_nombre[clave] = fila

    if descartadas:
        print(Fore.YELLOW + f"\n⚠️  {len(descartadas)} actividad(es) de la plantilla tienen un nombre "
                            "repetido con fechas distintas. Se conserva la primera aparición:")
        for conservada, descartada in descartadas:
            print(Fore.YELLOW + f"   • '{descartada[1]}': se usa "
                                f"{conservada[2].date()} → {conservada[3].date()} "
                                f"(se ignora {descartada[2].date()} → {descartada[3].date()})")

    return list(por_nombre.values())


# ── Resolución de periodo ────────────────────────────────────────────────

def cargar_terms(terms_file: Path = TERMS_POWER_BI_FILE) -> pd.DataFrame:
    """Lee terms_power_bi.csv una sola vez por corrida. Antes se releía en
    cada llamada; ahora el menú permite encadenar varios periodos.

    Se usa utf-8-sig porque el archivo trae BOM: con 'utf-8' el nombre de la
    primera columna llegaría como '﻿INGRESO' y str.strip() no quita el
    BOM (no lo considera espacio)."""
    df = pd.read_csv(terms_file, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    # Clave de búsqueda normalizada: el usuario escribe el INGRESO a mano
    # ("202680-k1"), y en el archivo viene en mayúsculas.
    df["_ingreso_norm"] = df["INGRESO"].astype(str).str.strip().str.upper()
    return df


NIVELES = ("Pregrado", "Posgrado")


def filtrar_por_nivel(df_terms: pd.DataFrame, nivel: Optional[str]) -> pd.DataFrame:
    """Filas del nivel de estudio indicado. Con nivel=None devuelve todo."""
    if not nivel:
        return df_terms
    columna = df_terms["NIVEL DE ESTUDIO"].astype(str).str.strip().str.lower()
    return df_terms[columna == nivel.strip().lower()]


class IngresoNoEncontrado(ValueError):
    """El INGRESO no está en terms_power_bi.csv."""

    def __init__(self, ingreso: str, sugerencias: List[str]):
        self.ingreso = ingreso
        self.sugerencias = sugerencias
        super().__init__(f"El ingreso '{ingreso}' no existe en {TERMS_POWER_BI_FILE.name}")


class IngresoDeOtroNivel(ValueError):
    """El INGRESO existe, pero pertenece a un nivel de estudio distinto del
    que se está operando. Se rechaza para que trabajar en Pregrado nunca
    toque un periodo de Posgrado ni al revés."""

    def __init__(self, ingreso: str, nivel_real: str, nivel_esperado: str):
        self.ingreso = ingreso
        self.nivel_real = nivel_real
        self.nivel_esperado = nivel_esperado
        super().__init__(f"El ingreso '{ingreso}' es de {nivel_real}, no de {nivel_esperado}")


class IngresoSinTermCanvas(ValueError):
    """El INGRESO existe pero su fila no tiene ID TERM CANVAS: hay 41 filas
    así en el archivo (periodos aún no creados en Canvas)."""

    def __init__(self, ingreso: str):
        self.ingreso = ingreso
        super().__init__(f"El ingreso '{ingreso}' no tiene ID TERM CANVAS asignado")


def _sugerir_ingresos(ingreso: str, df: pd.DataFrame, limite: int = 8) -> List[str]:
    """INGRESOs que contienen lo tecleado, para ayudar cuando hay un typo o
    solo se recuerda el semestre ('202680' -> los de ese periodo)."""
    if not ingreso:
        return []
    coincidencias = df[df["_ingreso_norm"].str.contains(ingreso, regex=False, na=False)]
    return list(coincidencias["INGRESO"].astype(str).str.strip())[:limite]


def resolver_periodo(ingreso: str, df_terms: Optional[pd.DataFrame] = None,
                      nivel: Optional[str] = None) -> Periodo:
    """Busca el periodo por INGRESO (primera columna de terms_power_bi.csv,
    p. ej. '202680-K1') y devuelve sus datos, incluido el canvas_term_id.

    Los INGRESO son únicos en el archivo, así que basta la primera fila. Si se
    indica 'nivel', un INGRESO de otro nivel se rechaza con un error propio:
    la búsqueda se hace sobre todo el archivo justamente para poder decir
    'existe, pero es de Posgrado' en vez de un 'no existe' engañoso."""
    df = cargar_terms() if df_terms is None else df_terms
    clave = str(ingreso).strip().upper()

    fila = df[df["_ingreso_norm"] == clave]
    if fila.empty:
        # Las sugerencias sí se acotan al nivel: no tiene sentido proponer un
        # ingreso que después se va a rechazar.
        raise IngresoNoEncontrado(ingreso, _sugerir_ingresos(clave, filtrar_por_nivel(df, nivel)))

    fila = fila.iloc[0]
    nivel_real = str(fila["NIVEL DE ESTUDIO"]).strip()
    if nivel and nivel_real.lower() != nivel.strip().lower():
        raise IngresoDeOtroNivel(ingreso, nivel_real, nivel)

    if pd.isna(fila["ID TERM CANVAS"]):
        raise IngresoSinTermCanvas(ingreso)

    return _fila_a_periodo(fila)


def _fila_a_periodo(fila: pd.Series) -> Periodo:
    return Periodo(
        ingreso=str(fila["INGRESO"]).strip(),
        canvas_term_id=int(fila["ID TERM CANVAS"]),
        nivel_estudio=str(fila["NIVEL DE ESTUDIO"]).strip(),
        inicio_clases=pd.to_datetime(fila["INICIO DE CLASES"]),
        fin_clases=pd.to_datetime(fila["FIN DE CLASES"]),
        name_term=str(fila["NAME TERM"]).strip(),
    )


# Cuánto se mira hacia atrás en el modo lote: además de los periodos que aún
# no empiezan, se incluyen los que arrancaron hace poco, porque sus cursos se
# siguen creando en Canvas durante las primeras semanas de clase.
DIAS_RETROSPECTIVA = 14


def seleccionar_periodos_vigentes(df_terms: pd.DataFrame,
                                   hoy: Optional[pd.Timestamp] = None,
                                   nivel: Optional[str] = None
                                   ) -> Tuple[List[Periodo], List[str]]:
    """Periodos con INICIO DE CLASES desde hace DIAS_RETROSPECTIVA en
    adelante, ordenados por fecha de inicio y acotados al nivel de estudio.

    'Futuros' + 'iniciados hace <= 2 semanas' es un único rango contiguo, así
    que basta una comparación. Devuelve también los INGRESO descartados por no
    tener ID TERM CANVAS, para avisarlos en vez de omitirlos en silencio."""
    # Se usa timedelta de la librería estándar y no pd.Timedelta: con NumPy 2.x
    # este último emite un DeprecationWarning al recibir un entero "pelado"
    # (unidad genérica), y el aviso salía en pantalla en cada menú.
    hoy = pd.Timestamp.now().normalize() if hoy is None else pd.Timestamp(hoy).normalize()
    desde = hoy - timedelta(days=DIAS_RETROSPECTIVA)

    df = filtrar_por_nivel(df_terms, nivel).copy()
    df["_inicio"] = pd.to_datetime(df["INICIO DE CLASES"], errors="coerce")
    seleccion = df[df["_inicio"].notna() & (df["_inicio"] >= desde)].sort_values(
        ["_inicio", "INGRESO"])

    periodos: List[Periodo] = []
    sin_term: List[str] = []
    for _, fila in seleccion.iterrows():
        if pd.isna(fila["ID TERM CANVAS"]):
            sin_term.append(str(fila["INGRESO"]).strip())
            continue
        periodos.append(_fila_a_periodo(fila))

    return periodos, sin_term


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


@dataclass(frozen=True)
class PlanCurso:
    """Lo que se haría en un curso, calculado SOLO con lecturas (GET). Es la
    misma base para la simulación y para la ejecución real, de modo que el
    dry-run refleje exactamente lo que ocurriría."""
    course_id: int
    coincidencias: List[Dict[str, Any]]  # actividades de la plantilla halladas en Canvas
    faltantes: List[str]                 # de la plantilla, sin assignment con ese nombre
    extras: List[str]                    # assignments del curso ausentes en la plantilla


def _normalizar(nombre: Any) -> str:
    return str(nombre).strip().lower()


def planificar_fechas_curso(client: CanvasClient, course_id: int,
                             df_actividades: pd.DataFrame) -> PlanCurso:
    """Empareja la plantilla con los assignments del curso sin escribir nada.

    El emparejamiento es por nombre exacto (case-insensitive, trim) -- mismo
    criterio de aplicar_fechas_a_curso en 06_auditoria_cursos.py. Además de
    las coincidencias devuelve las actividades de la plantilla que no existen
    en el curso y las del curso que no están en la plantilla, que son las dos
    señales que antes se perdían en silencio."""
    actividades_canvas = list(client.paginate(
        f"courses/{course_id}/assignments",
        operation=f"Listar actividades del curso {course_id}",
    ))

    por_nombre: Dict[str, Dict[str, Any]] = {}
    for actividad in actividades_canvas:
        if actividad.get("name"):
            por_nombre.setdefault(_normalizar(actividad["name"]), actividad)

    coincidencias: List[Dict[str, Any]] = []
    faltantes: List[str] = []
    nombres_plantilla = set()

    for _, act in df_actividades.iterrows():
        nombre = _normalizar(act["nombre"])
        nombres_plantilla.add(nombre)

        actividad = por_nombre.get(nombre)
        if not actividad:
            faltantes.append(act["nombre"])
            continue

        # Las fechas actuales se conservan (no solo se comparan): alimentan
        # las columnas antes/después del reporte y el snapshot de reversión.
        # Canvas devuelve las fechas en el mismo formato ISO que se envía, así
        # que basta comparar el texto: ante cualquier diferencia de formato el
        # peor caso es reportar un cambio que en realidad no lo es -- se hará
        # un PUT de más, nunca se omitirá uno necesario.
        unlock_actual = actividad.get("unlock_at")
        due_actual = actividad.get("due_at")
        lock_actual = actividad.get("lock_at")
        coincidencias.append({
            "assignment_id": actividad["id"],
            "actividad": actividad["name"],
            "fecha_inicio": act["fecha_inicio"],
            "fecha_fin": act["fecha_fin"],
            "unlock_actual": unlock_actual,
            "due_actual": due_actual,
            "lock_actual": lock_actual,
            "cambia": (unlock_actual != act["fecha_inicio"]
                       or due_actual != act["fecha_fin"]
                       or lock_actual != act["fecha_fin"]),
        })

    extras = [a["name"] for a in actividades_canvas
              if a.get("name") and _normalizar(a["name"]) not in nombres_plantilla]

    return PlanCurso(course_id=course_id, coincidencias=coincidencias,
                     faltantes=faltantes, extras=extras)


def aplicar_plan(client: CanvasClient, plan: PlanCurso) -> List[Dict[str, Any]]:
    """Ejecuta los PUT del plan, saltando las actividades que ya tienen las
    fechas correctas. Devuelve cada coincidencia con 'success' y 'omitido'.

    Reescribir una fecha idéntica no cambia nada en Canvas pero cuesta un
    request: en una re-corrida del mismo periodo eso era casi el 100% del
    tráfico de escritura. Una actividad omitida cuenta como correcta (no es
    un fallo), así que el curso igual se registra como procesado."""
    aplicadas = []
    for coincidencia in plan.coincidencias:
        if not coincidencia["cambia"]:
            aplicadas.append({**coincidencia, "success": True, "omitido": True})
            continue

        resultado = client.put(
            f"courses/{plan.course_id}/assignments/{coincidencia['assignment_id']}",
            data={
                "assignment[unlock_at]": coincidencia["fecha_inicio"],
                "assignment[due_at]": coincidencia["fecha_fin"],
                "assignment[lock_at]": coincidencia["fecha_fin"],
            },
            operation=f"Actualizar fechas '{coincidencia['actividad']}' en curso {plan.course_id}",
        )
        aplicadas.append({**coincidencia, "success": resultado is not None, "omitido": False})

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


MAX_NOMBRES_EN_REPORTE = 10


def _resumir_nombres(nombres: List[str]) -> str:
    """Los nombres faltantes/extra pueden ser decenas por curso; en la celda
    del Excel se muestran los primeros y se cuenta el resto."""
    if not nombres:
        return ""
    visibles = "; ".join(nombres[:MAX_NOMBRES_EN_REPORTE])
    restantes = len(nombres) - MAX_NOMBRES_EN_REPORTE
    return f"{visibles} (+{restantes} más)" if restantes > 0 else visibles


@dataclass
class ResultadoProceso:
    """Todo lo que produce una corrida, listo para volcarse al reporte."""
    actividades: List[Dict[str, Any]] = field(default_factory=list)  # detalle por actividad
    cursos: List[Dict[str, Any]] = field(default_factory=list)       # resumen por curso
    cobertura: List[Dict[str, Any]] = field(default_factory=list)    # plantilla vs. Canvas
    snapshot: List[Dict[str, Any]] = field(default_factory=list)     # fechas previas (reversión)

    def extend(self, otro: "ResultadoProceso", extra: Optional[Dict[str, Any]] = None) -> None:
        """Acumula otro resultado, opcionalmente añadiendo columnas fijas
        (INGRESO y término) al inicio de cada fila, para el modo lote."""
        extra = extra or {}
        for campo in ("actividades", "cursos", "cobertura", "snapshot"):
            getattr(self, campo).extend({**extra, **fila} for fila in getattr(otro, campo))


def _construir_cobertura(df_actividades: pd.DataFrame, cursos_con_actividad: Counter,
                          extras_por_nombre: Counter, nombres_extra: Dict[str, str],
                          cursos_revisados: int) -> List[Dict[str, Any]]:
    """Cobertura de la plantilla a nivel de TÉRMINO, no de curso.

    Que a un curso le falten 44 de 49 actividades es normal: la plantilla
    junta los tres modelos instruccionales y cada curso usa solo el suyo. Lo
    que sí es señal de un nombre mal escrito es una actividad de la plantilla
    que no aparece en NINGÚN curso del término. Y al revés, una actividad que
    existe en los cursos pero no está en la plantilla es una actividad que
    quedó sin fecha."""
    filas = []

    for _, act in df_actividades.iterrows():
        cursos = cursos_con_actividad.get(_normalizar(act["nombre"]), 0)
        filas.append({
            "Origen": "Plantilla",
            "Actividad": act["nombre"],
            "Tipo": act["tipo"],
            "Cursos_Con_La_Actividad": cursos,
            "Cursos_Revisados": cursos_revisados,
            "Observacion": ("⚠️ No aparece en ningún curso — revisar el nombre"
                            if cursos == 0 else ""),
        })

    for clave, cursos in extras_por_nombre.most_common():
        filas.append({
            "Origen": "Solo en Canvas",
            "Actividad": nombres_extra[clave],
            "Tipo": "",
            "Cursos_Con_La_Actividad": cursos,
            "Cursos_Revisados": cursos_revisados,
            "Observacion": "Quedó sin fecha — no está en la plantilla",
        })

    return filas


def procesar_cursos(client: CanvasClient, cursos: List[Dict[str, Any]], df_actividades: pd.DataFrame,
                     canvas_term_id: int, dry_run: bool) -> ResultadoProceso:
    """Calcula el plan de cada curso (solo lecturas) y, si no es simulación,
    lo aplica.

    Solo se registran como procesados los cursos con al menos una actividad
    correcta al final: antes se registraban todos, así que un curso donde no
    coincidía ninguna actividad -- o donde fallaban todos los PUT -- quedaba
    marcado como hecho y no volvía a aparecer como pendiente."""
    salida = ResultadoProceso()
    cursos_a_registrar: List[Dict[str, Any]] = []
    total_plantilla = len(df_actividades)

    # Acumuladores para la cobertura del término.
    cursos_con_actividad: Counter = Counter()
    extras_por_nombre: Counter = Counter()
    nombres_extra: Dict[str, str] = {}
    cursos_revisados = 0

    barra = tqdm(cursos, desc="Procesando cursos", unit="curso",
                  bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")

    for curso in barra:
        course_id = curso["id"]
        nombre_curso = curso.get("name", "Sin nombre")

        try:
            plan = planificar_fechas_curso(client, course_id, df_actividades)
        except CanvasAPIError as e:
            # Un curso ilegible no debe tumbar la corrida completa ni contarse
            # como procesado; se deja constancia y se sigue con los demás.
            tqdm.write(Fore.RED + f"   ❌ Curso {course_id} — {nombre_curso}: "
                                   f"no se pudieron leer sus actividades ({e})")
            salida.cursos.append({
                "Curso_ID": course_id, "Curso_Nombre": nombre_curso,
                "Actividades_Plantilla": total_plantilla, "Coincidencias": 0,
                "Aplicadas_OK": 0, "Omitidas": 0, "Fallidas": 0, "Sin_Cambios": 0,
                "Actividades_Sin_Fecha": "",
                "Estado": "Error al leer el curso", "Registrado": "No",
            })
            continue

        cursos_revisados += 1
        cursos_con_actividad.update(_normalizar(c["actividad"]) for c in plan.coincidencias)
        for nombre in set(_normalizar(n) for n in plan.extras):
            extras_por_nombre[nombre] += 1
        for nombre in plan.extras:
            nombres_extra.setdefault(_normalizar(nombre), nombre)

        if dry_run:
            filas = [dict(c, success=None, omitido=None) for c in plan.coincidencias]
        else:
            filas = aplicar_plan(client, plan)

        for item in filas:
            if item["success"] is None:
                estado_actividad = "Cambiaría" if item["cambia"] else "Sin cambios"
            elif item["omitido"]:
                estado_actividad = "Omitida (ya estaba)"
            else:
                estado_actividad = "Éxito" if item["success"] else "Fallo"

            salida.actividades.append({
                "Curso_ID": course_id,
                "Curso_Nombre": nombre_curso,
                "Actividad": item["actividad"],
                "Inicio_Anterior": item["unlock_actual"],
                "Fin_Anterior": item["due_actual"],
                "Fecha_Inicio": item["fecha_inicio"],
                "Fecha_Fin": item["fecha_fin"],
                "Resultado": estado_actividad,
            })

            # El snapshot solo tiene sentido para lo que realmente se escribió:
            # es el estado al que habría que volver para deshacer el cambio.
            if item["success"] and not item["omitido"]:
                salida.snapshot.append({
                    "course_id": course_id,
                    "assignment_id": item["assignment_id"],
                    "actividad": item["actividad"],
                    "unlock_at_anterior": item["unlock_actual"],
                    "due_at_anterior": item["due_actual"],
                    "lock_at_anterior": item["lock_actual"],
                    "unlock_at_nuevo": item["fecha_inicio"],
                    "due_at_nuevo": item["fecha_fin"],
                    "lock_at_nuevo": item["fecha_fin"],
                })

        n_coincidencias = len(plan.coincidencias)
        n_sin_cambios = sum(1 for f in filas if not f["cambia"])
        n_fallidas = sum(1 for f in filas if f["success"] is False)
        n_omitidas = sum(1 for f in filas if f["omitido"])
        n_escritas = sum(1 for f in filas if f["success"] and not f["omitido"])

        if n_coincidencias == 0:
            estado = "Sin coincidencias"
        elif dry_run:
            estado = "Simulado"
        elif n_fallidas == 0 and n_escritas == 0:
            estado = "Ya estaba al día"
        elif n_fallidas == 0:
            estado = "Aplicado"
        elif n_escritas == 0 and n_omitidas == 0:
            estado = "Todos los PUT fallaron"
        else:
            estado = "Aplicado con fallos"

        # Una actividad omitida ya tiene la fecha correcta, así que cuenta
        # como éxito para decidir si el curso queda registrado.
        registrado = not dry_run and (n_escritas + n_omitidas) > 0
        if registrado:
            cursos_a_registrar.append(curso)

        salida.cursos.append({
            "Curso_ID": course_id, "Curso_Nombre": nombre_curso,
            "Actividades_Plantilla": total_plantilla, "Coincidencias": n_coincidencias,
            "Aplicadas_OK": n_escritas, "Omitidas": n_omitidas, "Fallidas": n_fallidas,
            "Sin_Cambios": n_sin_cambios,
            "Actividades_Sin_Fecha": _resumir_nombres(plan.extras),
            "Estado": estado, "Registrado": "Sí" if registrado else "No",
        })

        if n_coincidencias == 0:
            tqdm.write(Fore.YELLOW + f"   ⚠️  Curso {course_id} — {nombre_curso}: "
                                      "0 actividades emparejadas, NO se registra como procesado")
        elif dry_run:
            tqdm.write(Fore.MAGENTA + f"   🧪 [SIMULADO] Curso {course_id} — {nombre_curso}: "
                                       f"{n_coincidencias}/{total_plantilla} emparejadas, "
                                       f"con cambio de fecha: {n_coincidencias - n_sin_cambios}")
        else:
            icono, color = ("✅", Fore.GREEN) if n_fallidas == 0 else ("⚠️ ", Fore.YELLOW)
            tqdm.write(color + f"   {icono} Curso {course_id} — {nombre_curso}: "
                               f"{n_escritas} escrita(s), {n_omitidas} ya estaba(n), "
                               f"{n_fallidas} fallida(s) de {n_coincidencias} emparejadas")

    barra.close()

    salida.cobertura = _construir_cobertura(df_actividades, cursos_con_actividad,
                                             extras_por_nombre, nombres_extra, cursos_revisados)

    if cursos_a_registrar:
        registrar_procesados(canvas_term_id, OUTPUT_DIR, cursos_a_registrar)

    return salida


def _escribir_reporte(path: Path, hojas: Dict[str, List[Dict[str, Any]]]) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path) as writer:
        for nombre, filas in hojas.items():
            pd.DataFrame(filas).to_excel(writer, sheet_name=nombre, index=False)
    return path


def guardar_snapshot(salida: ResultadoProceso, etiqueta: str) -> Optional[Path]:
    """Guarda las fechas que tenían las actividades ANTES de escribirlas.

    Es el archivo con el que se puede revertir un lote que salió mal: trae el
    par (course_id, assignment_id) y los tres campos previos. Solo se genera
    en ejecución real y solo con lo que efectivamente se modificó."""
    if not salida.snapshot:
        return None

    path = OUTPUT_DIR / f"snapshot_{etiqueta}_{generate_timestamp()}.csv"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    save_csv(salida.snapshot, path)
    return path


def guardar_reporte(salida: ResultadoProceso, canvas_term_id: int,
                     dry_run: bool) -> Optional[Path]:
    """Reporte de un periodo: detalle por actividad (con fechas antes y
    después), resumen por curso y cobertura de la plantilla. Se guarda también
    en dry-run (antes la simulación no generaba ningún archivo)."""
    if not salida.cursos:
        return None

    sufijo = "_simulado" if dry_run else ""
    path = OUTPUT_DIR / f"fechas_aplicadas_{canvas_term_id}_{generate_timestamp()}{sufijo}.xlsx"
    return _escribir_reporte(path, {
        "Resultados": salida.actividades,
        "Resumen por curso": salida.cursos,
        "Cobertura plantilla": salida.cobertura,
    })


def guardar_reporte_lote(salida: ResultadoProceso, por_periodo: List[Dict[str, Any]],
                          dry_run: bool) -> Optional[Path]:
    """Un solo archivo para toda la corrida en lote, con el INGRESO como
    columna en cada hoja y una hoja adicional de resumen por periodo. Los
    procesados_<term>.csv siguen siendo uno por periodo."""
    if not por_periodo:
        return None

    sufijo = "_simulado" if dry_run else ""
    path = OUTPUT_DIR / f"fechas_lote_{generate_timestamp()}{sufijo}.xlsx"
    return _escribir_reporte(path, {
        "Resultados": salida.actividades,
        "Resumen por curso": salida.cursos,
        "Resumen por periodo": por_periodo,
        "Cobertura plantilla": salida.cobertura,
    })


def _imprimir_cobertura(cobertura: List[Dict[str, Any]]) -> None:
    """Las dos señales que sí ameritan revisión, separadas del ruido de que a
    cada curso le 'falten' las actividades de los otros modelos."""
    if not cobertura:
        return

    # En el lote hay una fila por (periodo, actividad); se agrega por nombre
    # para que "no aparece en ningún curso" signifique en ningún curso de la
    # corrida completa, no de un periodo suelto.
    totales: Counter = Counter()
    origen_de: Dict[str, str] = {}
    for c in cobertura:
        clave = c["Actividad"]
        totales[clave] += c["Cursos_Con_La_Actividad"]
        origen_de.setdefault(clave, c["Origen"])

    de_plantilla = [n for n, o in origen_de.items() if o == "Plantilla"]
    huerfanas = [{"Actividad": n} for n in de_plantilla if totales[n] == 0]
    sin_fecha = sorted(
        ({"Actividad": n, "Cursos_Con_La_Actividad": totales[n]}
         for n, o in origen_de.items() if o == "Solo en Canvas"),
        key=lambda c: -c["Cursos_Con_La_Actividad"])

    print(Fore.CYAN + "\n  Cobertura de la plantilla:")
    print(Fore.WHITE + f"    • {len(de_plantilla) - len(huerfanas)}/{len(de_plantilla)} "
                       "actividades de la plantilla se encontraron en algún curso")

    if huerfanas:
        print(Fore.YELLOW + f"    • ⚠️  {len(huerfanas)} no aparecieron en NINGÚN curso "
                            "(posible nombre mal escrito):")
        for c in huerfanas[:MAX_NOMBRES_EN_REPORTE]:
            print(Fore.YELLOW + f"         - {c['Actividad']}")
        if len(huerfanas) > MAX_NOMBRES_EN_REPORTE:
            print(Fore.YELLOW + f"         … y {len(huerfanas) - MAX_NOMBRES_EN_REPORTE} más "
                                "(ver la hoja 'Cobertura plantilla')")

    if sin_fecha:
        total_apariciones = sum(c["Cursos_Con_La_Actividad"] for c in sin_fecha)
        print(Fore.YELLOW + f"    • 📌 {len(sin_fecha)} actividad(es) distintas existen en los "
                            f"cursos pero no en la plantilla, y quedaron SIN FECHA "
                            f"({total_apariciones} apariciones). Las más frecuentes:")
        for c in sin_fecha[:5]:
            print(Fore.YELLOW + f"         - {c['Actividad']} "
                                f"({c['Cursos_Con_La_Actividad']} curso(s))")


def imprimir_resumen(salida: ResultadoProceso, dry_run: bool) -> None:
    """Cierre en consola con lo que hay que mirar antes de dar por buena la
    corrida: cursos sin coincidencias, con fallos, actividades de la plantilla
    que no aparecieron en ningún curso y cuáles quedaron registrados."""
    resumen = salida.cursos
    if not resumen:
        return

    sin_coincidencias = [r for r in resumen if r["Estado"] == "Sin coincidencias"]
    con_error = [r for r in resumen if r["Estado"] == "Error al leer el curso"]
    con_fallos = [r for r in resumen if r["Fallidas"] > 0]
    registrados = [r for r in resumen if r["Registrado"] == "Sí"]
    sin_cambios = sum(r["Sin_Cambios"] for r in resumen)
    emparejadas = sum(r["Coincidencias"] for r in resumen)

    titulo("📋 Resumen")
    print(Fore.WHITE + f"  Cursos revisados:            {len(resumen)}")
    print(Fore.WHITE + f"  Actividades emparejadas:     {emparejadas} "
                       f"(de las cuales {sin_cambios} ya tenían las fechas correctas)")

    if dry_run:
        print(Fore.WHITE + f"  Requerirían escritura:       {emparejadas - sin_cambios}")
        print(Fore.MAGENTA + "\n  🧪 Simulación: no se escribió nada en Canvas "
                             "ni en el registro de procesados.")
    else:
        escritas = sum(r["Aplicadas_OK"] for r in resumen)
        omitidas = sum(r["Omitidas"] for r in resumen)
        print(Fore.WHITE + f"  Actividades escritas:        {escritas}")
        print(Fore.WHITE + f"  Omitidas (ya estaban bien):  {omitidas} "
                           f"— PUT ahorrados a la API")
        print(Fore.WHITE + f"  Cursos registrados como procesados: {len(registrados)}")

    _imprimir_cobertura(salida.cobertura)

    if sin_coincidencias:
        print(Fore.YELLOW + f"\n  ⚠️  {len(sin_coincidencias)} curso(s) sin ninguna actividad "
                            "emparejada (revisar nombres en Canvas vs. plantilla):")
        for r in sin_coincidencias[:MAX_NOMBRES_EN_REPORTE]:
            print(Fore.YELLOW + f"     • {r['Curso_ID']} — {r['Curso_Nombre']}")
        if len(sin_coincidencias) > MAX_NOMBRES_EN_REPORTE:
            print(Fore.YELLOW + f"     … y {len(sin_coincidencias) - MAX_NOMBRES_EN_REPORTE} más "
                                "(ver la hoja 'Resumen por curso')")

    if con_error:
        print(Fore.RED + f"\n  ❌ {len(con_error)} curso(s) no se pudieron leer.")

    if con_fallos:
        print(Fore.RED + f"\n  ❌ {len(con_fallos)} curso(s) con actividades fallidas "
                         "(ver la hoja 'Resumen por curso').")

    if not dry_run and (sin_coincidencias or con_error or con_fallos):
        print(Fore.WHITE + "\n  Esos cursos NO quedaron marcados como procesados: "
                           "volverán a aparecer como pendientes en la próxima corrida.")


PALABRAS_SALIR = ("salir", "s", "exit", "q")


def pedir_periodo(df_terms: pd.DataFrame, nivel: Optional[str] = None) -> Optional[Periodo]:
    """Pide el INGRESO (p. ej. '202680-K1') y lo resuelve contra
    terms_power_bi.csv, insistiendo hasta que sea válido. Solo acepta
    periodos del nivel indicado. Devuelve None si el usuario decide volver."""
    print(Fore.CYAN + "\nIngrese el INGRESO del periodo (columna INGRESO de "
                      f"{TERMS_POWER_BI_FILE.name}), por ejemplo: "
                      f"{_ingreso_de_ejemplo(df_terms, nivel)}")
    print(Fore.WHITE + "Escribe 'salir' para volver al menú anterior.")

    while True:
        respuesta = input(Fore.YELLOW + "\nINGRESO: " + Style.RESET_ALL).strip()

        if respuesta.lower() in PALABRAS_SALIR:
            return None
        if not respuesta:
            print(Fore.RED + "❌ No ingresaste nada. Escribe un INGRESO o 'salir'.")
            continue

        try:
            return resolver_periodo(respuesta, df_terms, nivel)
        except IngresoNoEncontrado as e:
            print(Fore.RED + f"❌ El ingreso '{e.ingreso}' no existe en {TERMS_POWER_BI_FILE.name}.")
            if e.sugerencias:
                print(Fore.YELLOW + "   ¿Quisiste decir alguno de estos?: "
                                    + ", ".join(e.sugerencias))
            print(Fore.WHITE + "   Intenta de nuevo.")
        except IngresoDeOtroNivel as e:
            print(Fore.RED + f"❌ El ingreso '{e.ingreso}' es de {e.nivel_real} y estás "
                             f"trabajando en {e.nivel_esperado}.")
            print(Fore.WHITE + f"   Escribe un INGRESO de {e.nivel_esperado}, o 'salir' para "
                               "volver y cambiar de nivel.")
        except IngresoSinTermCanvas as e:
            print(Fore.RED + f"❌ El ingreso '{e.ingreso}' existe, pero no tiene ID TERM CANVAS "
                             "asignado en el archivo (periodo aún no creado en Canvas).")
            print(Fore.WHITE + "   Elige otro INGRESO.")


def _ingreso_de_ejemplo(df_terms: pd.DataFrame, nivel: Optional[str]) -> str:
    """Un INGRESO real del nivel elegido, para que el ejemplo del prompt no
    sea de la modalidad equivocada."""
    del_nivel = filtrar_por_nivel(df_terms, nivel)
    if del_nivel.empty:
        return "202680-K1"
    return str(del_nivel.iloc[-1]["INGRESO"]).strip()


def preguntar_siguiente_accion(nivel: str) -> str:
    """Menú de cierre. Devuelve 'seguir', 'nivel' o 'salir'."""
    print(Fore.CYAN + "\n¿Qué deseas hacer ahora?")
    print(Fore.WHITE + f"  1) Seguir trabajando en {nivel}")
    print(Fore.WHITE + "  2) Cambiar de nivel de estudio")
    print(Fore.WHITE + "  3) Salir del programa")

    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2/3]: " + Style.RESET_ALL).strip()
        if opcion == "1":
            return "seguir"
        if opcion == "2":
            return "nivel"
        if opcion == "3":
            return "salir"
        print(Fore.RED + "Opción inválida, ingresa 1, 2 o 3.")


def preparar_periodo(client: CanvasClient, periodo: Periodo, solo_nuevos: bool
                      ) -> Tuple[pd.DataFrame, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Calcula las fechas del periodo y lista sus cursos. Devuelve
    (actividades, cursos del término, cursos objetivo según el alcance)."""
    df_actividades = calcular_fechas_actividades(periodo)
    cursos = listar_cursos_termino(client, periodo.canvas_term_id)
    procesados = cargar_registro_procesados(periodo.canvas_term_id, OUTPUT_DIR)
    nuevos = cursos_pendientes(cursos, procesados)
    return df_actividades, cursos, (nuevos if solo_nuevos else cursos)


def procesar_periodo(client: CanvasClient, periodo: Periodo) -> None:
    """Flujo completo para un periodo ya resuelto: calcular fechas, listar
    cursos, elegir alcance y modo, aplicar y reportar."""
    titulo(f"📅 {periodo.ingreso} — término {periodo.canvas_term_id}")
    print(Fore.WHITE + f"  Nombre del término: {periodo.name_term}")
    print(Fore.WHITE + f"  Nivel de estudio:   {periodo.nivel_estudio}")
    print(Fore.WHITE + f"  Inicio de clases:   {periodo.inicio_clases.date()}")
    print(Fore.WHITE + f"  Fin de clases:      {periodo.fin_clases.date()}")

    df_actividades = calcular_fechas_actividades(periodo)
    print(Fore.WHITE + f"\nActividades calculadas desde la plantilla: {len(df_actividades)}")

    cursos = listar_cursos_termino(client, periodo.canvas_term_id)
    print(Fore.WHITE + f"Cursos encontrados en el término: {len(cursos)}")

    procesados = cargar_registro_procesados(periodo.canvas_term_id, OUTPUT_DIR)
    nuevos = cursos_pendientes(cursos, procesados)
    print(Fore.WHITE + f"  • Cursos nuevos (sin fechas aplicadas aún): {len(nuevos)}")
    print(Fore.WHITE + f"  • Cursos ya procesados anteriormente:       {len(cursos) - len(nuevos)}")

    print(Fore.CYAN + "\n¿Qué deseas hacer?")
    print(Fore.WHITE + "  1) Aplicar fechas solo a los cursos NUEVOS")
    print(Fore.WHITE + "  2) Aplicar fechas a TODOS los cursos del término")
    print(Fore.WHITE + "  3) Cancelar y elegir otro periodo")

    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2/3]: " + Style.RESET_ALL).strip()
        if opcion in ("1", "2", "3"):
            break
        print(Fore.RED + "Opción inválida, ingresa 1, 2 o 3.")

    if opcion == "3":
        print(Fore.YELLOW + "Operación cancelada.")
        return

    cursos_objetivo = nuevos if opcion == "1" else cursos
    if not cursos_objetivo:
        print(Fore.YELLOW + "No hay cursos para procesar.")
        return

    dry_run = preguntar_modo()
    modo = "🧪 SIMULACIÓN (dry-run)" if dry_run else "🚀 EJECUCIÓN REAL"
    titulo(f"{modo} — {len(cursos_objetivo)} curso(s) de {periodo.ingreso}")

    salida = procesar_cursos(client, cursos_objetivo, df_actividades,
                              periodo.canvas_term_id, dry_run)

    imprimir_resumen(salida, dry_run)

    reporte = guardar_reporte(salida, periodo.canvas_term_id, dry_run)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte de Excel: {reporte}")

    snapshot = guardar_snapshot(salida, str(periodo.canvas_term_id))
    if snapshot:
        print(Fore.GREEN + f"💾 Fechas anteriores (para revertir): {snapshot}")

    print(Fore.GREEN + Style.BRIGHT + f"\n🎉 Periodo {periodo.ingreso} finalizado.")


# ── Modo lote: periodos vigentes y futuros ───────────────────────────────

def confirmar(pregunta: str) -> bool:
    while True:
        respuesta = input(Fore.YELLOW + f"{pregunta} (s/n): " + Style.RESET_ALL).strip().lower()
        if respuesta in ("s", "si", "sí", "y", "yes"):
            return True
        if respuesta in ("n", "no"):
            return False
        print(Fore.RED + "Responde 's' o 'n'.")


def mostrar_periodos(periodos: List[Periodo], sin_term: List[str],
                      hoy: pd.Timestamp) -> None:
    print(Fore.WHITE + f"\nSe seleccionaron {len(periodos)} periodo(s) con inicio de clases "
                       f"desde {(hoy - timedelta(days=DIAS_RETROSPECTIVA)).date()} "
                       f"(hoy − {DIAS_RETROSPECTIVA} días) en adelante:\n")
    print(Fore.CYAN + f"  {'INGRESO':<12} {'TERM':>6}  {'INICIO':<12} {'FIN':<12} {'NIVEL':<10} ESTADO")
    for p in periodos:
        estado = "futuro" if p.inicio_clases >= hoy else "en curso"
        print(Fore.WHITE + f"  {p.ingreso:<12} {p.canvas_term_id:>6}  "
                           f"{str(p.inicio_clases.date()):<12} {str(p.fin_clases.date()):<12} "
                           f"{p.nivel_estudio:<10} {estado}")

    if sin_term:
        print(Fore.YELLOW + f"\n  ⚠️  {len(sin_term)} periodo(s) quedaron fuera por no tener "
                            f"ID TERM CANVAS: {', '.join(sin_term)}")


def preguntar_alcance_lote() -> Optional[bool]:
    """Alcance para TODOS los periodos del lote. True = solo cursos nuevos,
    False = todos los cursos, None = cancelar."""
    print(Fore.CYAN + "\n¿A qué cursos se les aplican las fechas en todos los periodos?")
    print(Fore.WHITE + "  1) Solo los cursos NUEVOS de cada periodo (según el registro)")
    print(Fore.WHITE + "  2) TODOS los cursos de cada periodo")
    print(Fore.WHITE + "  3) Cancelar")

    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2/3]: " + Style.RESET_ALL).strip()
        if opcion == "1":
            return True
        if opcion == "2":
            return False
        if opcion == "3":
            return None
        print(Fore.RED + "Opción inválida, ingresa 1, 2 o 3.")


def procesar_lote(client: CanvasClient, periodos: List[Periodo], solo_nuevos: bool,
                   dry_run: bool) -> Tuple[ResultadoProceso, List[Dict[str, Any]]]:
    """Aplica (o simula) las fechas de varios periodos seguidos. Devuelve el
    resultado consolidado (con INGRESO y término como columnas en cada hoja)
    y el resumen por periodo.

    Un periodo que falle no detiene el lote: se registra su error y se sigue
    con el siguiente."""
    consolidado = ResultadoProceso()
    por_periodo: List[Dict[str, Any]] = []

    for indice, periodo in enumerate(periodos, start=1):
        titulo(f"[{indice}/{len(periodos)}] {periodo.ingreso} — término {periodo.canvas_term_id}")

        base = {
            "Ingreso": periodo.ingreso,
            "Term_ID": periodo.canvas_term_id,
            "Nombre_Termino": periodo.name_term,
            "Nivel": periodo.nivel_estudio,
            "Inicio_Clases": periodo.inicio_clases.date(),
            "Fin_Clases": periodo.fin_clases.date(),
        }

        try:
            df_actividades, cursos, objetivo = preparar_periodo(client, periodo, solo_nuevos)
        except (CanvasAPIError, ValueError) as e:
            print(Fore.RED + f"  ❌ No se pudo preparar el periodo: {e}")
            por_periodo.append({**base, "Actividades_Plantilla": 0, "Cursos_Termino": 0,
                                "Cursos_Objetivo": 0, "Actividades_Emparejadas": 0,
                                "Con_Cambio_De_Fecha": 0, "Aplicadas_OK": 0, "Omitidas": 0,
                                "Fallidas": 0, "Cursos_Sin_Coincidencias": 0,
                                "Cursos_Registrados": 0, "Estado": f"Error: {e}"})
            continue

        print(Fore.WHITE + f"  Actividades de la plantilla: {len(df_actividades)}")
        print(Fore.WHITE + f"  Cursos del término: {len(cursos)} — a procesar: {len(objetivo)}")

        if not objetivo:
            print(Fore.YELLOW + "  Sin cursos por procesar, se omite.")
            por_periodo.append({**base, "Actividades_Plantilla": len(df_actividades),
                                "Cursos_Termino": len(cursos), "Cursos_Objetivo": 0,
                                "Actividades_Emparejadas": 0, "Con_Cambio_De_Fecha": 0,
                                "Aplicadas_OK": 0, "Omitidas": 0, "Fallidas": 0,
                                "Cursos_Sin_Coincidencias": 0, "Cursos_Registrados": 0,
                                "Estado": "Sin cursos por procesar"})
            continue

        salida = procesar_cursos(client, objetivo, df_actividades,
                                  periodo.canvas_term_id, dry_run)
        consolidado.extend(salida, extra={"Ingreso": periodo.ingreso,
                                           "Term_ID": periodo.canvas_term_id})

        filas_curso = salida.cursos
        emparejadas = sum(r["Coincidencias"] for r in filas_curso)
        por_periodo.append({
            **base,
            "Actividades_Plantilla": len(df_actividades),
            "Cursos_Termino": len(cursos),
            "Cursos_Objetivo": len(objetivo),
            "Actividades_Emparejadas": emparejadas,
            "Con_Cambio_De_Fecha": emparejadas - sum(r["Sin_Cambios"] for r in filas_curso),
            "Aplicadas_OK": sum(r["Aplicadas_OK"] for r in filas_curso),
            "Omitidas": sum(r["Omitidas"] for r in filas_curso),
            "Fallidas": sum(r["Fallidas"] for r in filas_curso),
            "Cursos_Sin_Coincidencias": sum(1 for r in filas_curso
                                            if r["Estado"] == "Sin coincidencias"),
            "Cursos_Registrados": sum(1 for r in filas_curso if r["Registrado"] == "Sí"),
            "Estado": "Simulado" if dry_run else "Aplicado",
        })

    return consolidado, por_periodo


def imprimir_resumen_lote(por_periodo: List[Dict[str, Any]], dry_run: bool) -> None:
    if not por_periodo:
        return

    titulo("📦 Resumen del lote")
    print(Fore.CYAN + f"  {'INGRESO':<12} {'CURSOS':>7} {'EMPAREJ':>8} {'CAMBIAN':>8} "
                      f"{'ESCRIT':>7} {'OMITID':>7} {'FALLAN':>7}  ESTADO")
    for r in por_periodo:
        print(Fore.WHITE + f"  {r['Ingreso']:<12} {r['Cursos_Objetivo']:>7} "
                           f"{r['Actividades_Emparejadas']:>8} {r['Con_Cambio_De_Fecha']:>8} "
                           f"{r['Aplicadas_OK']:>7} {r['Omitidas']:>7} {r['Fallidas']:>7}  "
                           f"{r['Estado']}")

    print(Fore.WHITE + f"\n  Totales: {len(por_periodo)} periodo(s), "
                       f"{sum(r['Cursos_Objetivo'] for r in por_periodo)} curso(s), "
                       f"{sum(r['Actividades_Emparejadas'] for r in por_periodo)} actividad(es) "
                       f"emparejada(s), "
                       f"{sum(r['Con_Cambio_De_Fecha'] for r in por_periodo)} con cambio de fecha.")

    con_error = [r for r in por_periodo if r["Estado"].startswith("Error")]
    if con_error:
        print(Fore.RED + f"\n  ❌ {len(con_error)} periodo(s) con error: "
                         + ", ".join(r["Ingreso"] for r in con_error))

    if not dry_run:
        print(Fore.WHITE + f"  Cursos registrados como procesados: "
                           f"{sum(r['Cursos_Registrados'] for r in por_periodo)}")


def ejecutar_lote(client: CanvasClient, df_terms: pd.DataFrame,
                   nivel: Optional[str] = None) -> None:
    """Modo lote: simula todos los periodos vigentes/futuros del nivel
    elegido, muestra el consolidado y solo entonces ofrece aplicarlo."""
    hoy = pd.Timestamp.now().normalize()
    periodos, sin_term = seleccionar_periodos_vigentes(df_terms, hoy, nivel)

    titulo(f"📦 Lote {nivel or 'todos los niveles'} — periodos vigentes y futuros")
    if not periodos:
        print(Fore.YELLOW + f"No hay periodos de {nivel or 'ningún nivel'} que cumplan el "
                            f"criterio (inicio de clases desde hoy − {DIAS_RETROSPECTIVA} días).")
        return

    mostrar_periodos(periodos, sin_term, hoy)

    if not confirmar("\n¿Continuar con estos periodos?"):
        print(Fore.YELLOW + "Operación cancelada.")
        return

    solo_nuevos = preguntar_alcance_lote()
    if solo_nuevos is None:
        print(Fore.YELLOW + "Operación cancelada.")
        return

    # Pasada 1: siempre simulación, para que la decisión de escribir se tome
    # viendo el consolidado real y no a ciegas.
    titulo("🧪 SIMULACIÓN del lote — no se escribe nada en Canvas")
    consolidado, por_periodo = procesar_lote(client, periodos, solo_nuevos, dry_run=True)
    imprimir_resumen(consolidado, dry_run=True)
    imprimir_resumen_lote(por_periodo, dry_run=True)

    reporte = guardar_reporte_lote(consolidado, por_periodo, dry_run=True)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte de la simulación: {reporte}")

    total_cambios = sum(r["Con_Cambio_De_Fecha"] for r in por_periodo)
    if total_cambios == 0:
        print(Fore.GREEN + "\n✅ Nada por cambiar: todas las actividades ya tienen sus fechas.")
        return

    print(Fore.CYAN + f"\n¿Aplicar ahora estos cambios en Canvas? "
                      f"({total_cambios} actividad(es) con fecha distinta en "
                      f"{len(periodos)} periodo(s))")
    if not confirmar("⚠️  Esto hará cambios reales en Canvas. ¿Confirmas?"):
        print(Fore.YELLOW + "No se aplicó nada. Queda el reporte de la simulación.")
        return

    # Pasada 2: se recalcula todo (el registro pudo cambiar entre pasadas).
    titulo("🚀 EJECUCIÓN REAL del lote")
    consolidado, por_periodo = procesar_lote(client, periodos, solo_nuevos, dry_run=False)
    imprimir_resumen(consolidado, dry_run=False)
    imprimir_resumen_lote(por_periodo, dry_run=False)

    reporte = guardar_reporte_lote(consolidado, por_periodo, dry_run=False)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte del lote: {reporte}")

    snapshot = guardar_snapshot(consolidado, "lote")
    if snapshot:
        print(Fore.GREEN + f"💾 Fechas anteriores (para revertir): {snapshot}")

    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Lote finalizado.")


# ── Menú principal ────────────────────────────────────────────────────────

def menu_nivel(df_terms: pd.DataFrame) -> Optional[str]:
    """Primer menú: sobre qué nivel de estudio se va a trabajar. Todo lo que
    sigue queda acotado a ese nivel. Devuelve None si el usuario sale.

    Se muestra cuántos periodos hay de cada nivel para que se note de una vez
    si el archivo no trae datos de alguno."""
    print(Fore.CYAN + "\n¿Sobre qué nivel de estudio quieres trabajar?")
    for indice, nivel in enumerate(NIVELES, start=1):
        total = len(filtrar_por_nivel(df_terms, nivel))
        vigentes, _ = seleccionar_periodos_vigentes(df_terms, nivel=nivel)
        print(Fore.WHITE + f"  {indice}) 🎓 {nivel:<10} "
                           f"({total} periodo(s) en el archivo, "
                           f"{len(vigentes)} vigente(s)/futuro(s))")
    print(Fore.WHITE + f"  {len(NIVELES) + 1}) Salir")

    opciones = {str(i): nivel for i, nivel in enumerate(NIVELES, start=1)}
    salida = str(len(NIVELES) + 1)

    while True:
        opcion = input(Fore.YELLOW + f"\nElige una opción [1-{salida}]: " + Style.RESET_ALL).strip()
        if opcion in opciones:
            return opciones[opcion]
        if opcion == salida:
            return None
        print(Fore.RED + f"Opción inválida, ingresa un número entre 1 y {salida}.")


def menu_principal(nivel: str) -> str:
    print(Fore.CYAN + f"\n¿Qué deseas hacer en {nivel}?")
    print(Fore.WHITE + f"  1) 📦 Aplicar fechas a los periodos vigentes y futuros de {nivel} "
                       "(lote automático)")
    print(Fore.WHITE + f"  2) 🔎 Aplicar fechas a un periodo específico de {nivel} (por INGRESO)")
    print(Fore.WHITE + "  3) Volver al menú de nivel de estudio")

    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2/3]: " + Style.RESET_ALL).strip()
        if opcion in ("1", "2", "3"):
            return opcion
        print(Fore.RED + "Opción inválida, ingresa 1, 2 o 3.")


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Aplicar fechas de actividades por periodo")

    # El CSV y la sesión HTTP se crean una sola vez y se reutilizan en todos
    # los periodos que se procesen en la misma corrida.
    df_terms = cargar_terms()
    client = CanvasClient()

    salir = False
    while not salir:
        nivel = menu_nivel(df_terms)
        if nivel is None:
            break

        while True:
            opcion = menu_principal(nivel)
            if opcion == "3":
                break  # vuelve a elegir nivel de estudio

            if opcion == "1":
                ejecutar_lote(client, df_terms, nivel)
            else:
                periodo = pedir_periodo(df_terms, nivel)
                if periodo is None:
                    continue  # vuelve al menú del nivel sin preguntar de nuevo
                procesar_periodo(client, periodo)

            accion = preguntar_siguiente_accion(nivel)
            if accion == "salir":
                salir = True
                break
            if accion == "nivel":
                break

    print(Fore.GREEN + Style.BRIGHT + "\n👋 Proceso finalizado. Hasta luego.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")



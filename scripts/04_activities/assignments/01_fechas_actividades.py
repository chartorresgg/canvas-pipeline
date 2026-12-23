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

Fuentes (solo lectura, nunca se modifican):
- Plantilla de actividades: "Calendario de actividades - Oferta Académica
  Virtual.xlsx", junto a este script y reubicable con la variable de entorno
  FECHAS_SOURCE_DIR. Cada hoja tiene actividades de ejemplo ya fechadas para
  un periodo de referencia que inicia clases el 2026-05-05; el offset de cada
  actividad respecto a esa fecha es lo que se reproyecta sobre el periodo real.
- Periodos: data/00_terms/terms_power_bi.csv, leído por canvas_toolkit.terms
  (compartido con 03_informe_actividades.py). El periodo se elige por su
  INGRESO (p. ej. "202680-K1"), de donde se obtienen el canvas_term_id
  ("ID TERM CANVAS"), el nivel de estudio (Pregrado/Posgrado, decide qué hoja
  usar) y la fecha real de inicio/fin de clases del periodo (reemplaza el
  ancla 2026-05-05).
- Recesos: "recesos_academicos.csv", junto a la plantilla (misma carpeta
  FECHAS_SOURCE_DIR). Registro de las vacaciones por nivel de estudio; el
  calendario del nivel se detiene durante cada receso y las fechas que caen
  después se corren (ver _ajustar_por_recesos).

Nota: se ignora la columna MODELO INSTRUCCIONAL de la plantilla -- se aplica
la misma lista de actividades a todos los cursos del término, sin distinguir
Escenarios/Tradicional/Unidades.

Herramientas del profesor: "Validación de módulo" (y "Creación de
preguntas") son LTI que viven en la página de Tareas como actividad, pero no
son evaluación: siempre van sin fecha y sin calificación. Se descartan al leer
los cursos, así que no se emparejan ni aparecen en la cobertura ni en los
reportes. Se reconocen por la URL de la LTI, no por el nombre (ver
URLS_HERRAMIENTAS_PROFESOR).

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
from datetime import datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit.io_utils import carpeta_script, find_project_root
from canvas_toolkit import config, CanvasClient, CanvasAPIError
from canvas_toolkit.io_utils import generate_timestamp, save_csv
from canvas_toolkit.terms import Periodo, cargar_terms
from canvas_toolkit.cli import (
    a_fecha_local, a_iso_utc, confirmar, contar as _n, elegir_opcion, menu_nivel,
    pedir_periodo, pedir_periodos_vigentes,
)

init(autoreset=True)

# Sale de la configuracion (CANVAS_ACCOUNT_ID, por defecto "1") y no de un 1
# escrito a mano: si algun dia se opera sobre otra cuenta, este script se
# quedaba apuntando a la vieja mientras los demas ya usaban la nueva.
ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)

# La plantilla vive por defecto junto a este script. Se puede apuntar a otra
# carpeta con la variable de entorno FECHAS_SOURCE_DIR (mismo patrón que
# DOCENTES_SOURCE_DIR en 01_enrollment_docentes.py). El CSV de periodos ya no
# se resuelve aquí: lo ubica canvas_toolkit.terms (data/00_terms/).
SCRIPT_DIR = carpeta_script(__file__)
FECHAS_SOURCE_DIR = Path(os.getenv("FECHAS_SOURCE_DIR", str(SCRIPT_DIR)))

PLANTILLA_FILE = FECHAS_SOURCE_DIR / "Calendario de actividades - Oferta Académica Virtual.xlsx"
RECESOS_FILE = FECHAS_SOURCE_DIR / "recesos_academicos.csv"

MODELOS_EXCLUIDOS: set = set()


@dataclass(frozen=True)
class ActividadPlantilla:
    tipo: str
    nombre: str
    offset_inicio: timedelta
    offset_fin: timedelta


# ── Plantilla de actividades ─────────────────────────────────────────────

def _hoja_para_nivel(nivel_estudio: str) -> str:
    nivel = nivel_estudio.strip().lower()
    if nivel == "pregrado":
        return "Pregrado"
    if nivel == "posgrado":
        return "Posgrado"
    raise ValueError(f"Nivel de estudio no soportado: '{nivel_estudio}' (se esperaba Pregrado/Posgrado)")


# Etiquetas con las que cada campo puede venir rotulado en la hoja, en orden
# de preferencia. No se fijan nombres de columna a mano porque las hojas no
# coinciden entre sí (Pregrado y Posgrado usan rótulos distintos para lo
# mismo) y porque cada bloque repite el encabezado con las columnas en otro
# orden -- ver _resolver_columnas.
ETIQUETAS_COLUMNA: Dict[str, Tuple[str, ...]] = {
    "nombre": ("NOMBRE DE LA ACTIVIDAD", "ACTIVIDAD"),
    "tipo": ("TIPO DE ACTIVIDAD",),
    "modelo": ("MODELO INSTRUCCIONAL",),
    "inicio": ("INICIO",),
    "fin": ("FIN", "FECHA FIN"),
}


def _resolver_columnas(etiquetas: Dict[Any, Any]) -> Dict[str, Any]:
    """Traduce {columna -> rótulo} a {campo lógico -> columna}.

    Se usa con los nombres de columna del DataFrame (encabezado principal de
    la hoja) y con las filas de encabezado que cada bloque repite más abajo.
    Solo devuelve los campos que encontró: quien llama completa el resto."""
    rotulos = {columna: str(valor).strip().upper() for columna, valor in etiquetas.items()}
    cols: Dict[str, Any] = {}
    for campo, alias in ETIQUETAS_COLUMNA.items():
        for etiqueta in alias:
            columna = next((c for c, rotulo in rotulos.items() if rotulo == etiqueta), None)
            if columna is not None:
                cols[campo] = columna
                break
    return cols


def _es_fila_encabezado(row: pd.Series) -> bool:
    """¿Esta fila vuelve a rotular las columnas? Los bloques de segundo
    periodo y transversal repiten el encabezado, y en la hoja Posgrado lo
    hacen con TIPO DE ACTIVIDAD y MODELO INSTRUCCIONAL intercambiados: si no
    se relee, el tipo se lee de la columna del modelo (vacía) y las filas se
    descartan por 'tipo faltante' sin que nadie se entere."""
    rotulos = {str(valor).strip().upper() for valor in row.values}
    return bool(rotulos & set(ETIQUETAS_COLUMNA["nombre"])) and "INICIO" in rotulos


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

    Cada hoja tiene bloques separados por filas de título:
      - Bloque 1 (semanas 1-8): siempre se incluye. Es la fuente para los
        periodos de primer y de segundo bloque: las fechas son offsets, así
        que sirven para cualquier inicio de clases.
      - Segundo bloque (duplicado para otro periodo): siempre se ignora. La
        hoja Posgrado ya no lo trae; Pregrado sí.
      - Bloque transversal (semanas 1-16): se incluye solo si semanas_periodo >= 16.
    """
    hoja = _hoja_para_nivel(nivel_estudio)
    fila_encabezado = 3 if hoja == "Pregrado" else 4
    df = pd.read_excel(plantilla_file, sheet_name=hoja, header=fila_encabezado)
    df.columns = [str(c).strip() for c in df.columns]

    cols_hoja = _resolver_columnas({c: c for c in df.columns})
    faltan = [campo for campo in ETIQUETAS_COLUMNA if campo not in cols_hoja]
    if faltan:
        raise ValueError(
            f"La hoja '{hoja}' de la plantilla no tiene columna para: {', '.join(faltan)}. "
            f"Columnas encontradas: {', '.join(map(str, df.columns))}"
        )
    cols = cols_hoja

    bloque_actual = "primero"  # "primero" | "segundo" | "transversal"

    # Primer paso: recolectar las actividades incluidas con sus fechas
    # absolutas. El ancla se calcula después, a partir de la más temprana.
    crudas = []  # (tipo, nombre, inicio, fin)
    vistos = set()

    for _, row in df.iterrows():
        # Un encabezado repetido no es una actividad: reasigna las columnas
        # del bloque que viene debajo y se salta.
        if _es_fila_encabezado(row):
            cols = {**cols_hoja, **_resolver_columnas(row.to_dict())}
            continue

        nombre = row.get(cols["nombre"])
        tipo = row.get(cols["tipo"])
        inicio = row.get(cols["inicio"])
        fin = row.get(cols["fin"])
        modelo = row.get(cols["modelo"])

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
        raise ValueError(
            f"La hoja '{hoja}' de la plantilla no aportó ninguna actividad. "
            "Revisar que los encabezados (nombre, tipo, inicio, fin) sigan en su sitio."
        )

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


_COLISIONES_AVISADAS: set = set()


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

    # El aviso se emite una sola vez por corrida: la misma hoja se carga para
    # 8 y 16 semanas, y en un lote se pediría una vez por periodo.
    clave_aviso = tuple(sorted(d[1] for _, d in descartadas))
    if descartadas and clave_aviso not in _COLISIONES_AVISADAS:
        _COLISIONES_AVISADAS.add(clave_aviso)
        print(Fore.YELLOW + f"\n⚠️  {len(descartadas)} actividad(es) de la plantilla tienen un nombre "
                            "repetido con fechas distintas. Se conserva la primera aparición:")
        for conservada, descartada in descartadas:
            print(Fore.YELLOW + f"   • '{descartada[1]}': se usa "
                                f"{conservada[2].date()} → {conservada[3].date()} "
                                f"(se ignora {descartada[2].date()} → {descartada[3].date()})")

    return list(por_nombre.values())


# ── Cálculo de fechas reales del periodo ─────────────────────────────────

# Las horas se declaran en hora de Colombia -- que es como se piensan las
# fechas del calendario academico -- y se convierten a UTC con a_iso_utc al
# escribirlas, porque Canvas solo acepta UTC. Antes estaban ya convertidas a
# mano ("05:00:00Z" / "04:55:59Z"), lo que escondia dos cosas: que son las
# 00:00 y las 23:55:59 locales, y que la hora de cierre cae en el dia
# ANTERIOR al que dice FIN en la plantilla.
HORA_APERTURA_LOCAL = time(0, 0, 0)
HORA_CIERRE_LOCAL = time(23, 55, 59)

# La actividad cierra la noche anterior a FIN: 23:55:59 del dia previo son
# los ultimos cinco minutos antes de la medianoche con la que empieza FIN,
# o sea que FIN se comporta como un limite exclusivo. Es el comportamiento
# que este script ha tenido siempre; se deja explicito en vez de escondido
# dentro de un "04:55:59Z".
DIAS_ANTES_DE_FIN = timedelta(days=1)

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


# ── Recesos académicos ───────────────────────────────────────────────────

@dataclass(frozen=True)
class Receso:
    """Vacaciones de un nivel de estudio. INICIO y FIN son días de receso,
    los dos incluidos: ninguna actividad puede abrir ni cerrar entre ellos."""
    nivel_estudio: str
    inicio: pd.Timestamp
    fin: pd.Timestamp
    descripcion: str

    @property
    def corrimiento(self) -> timedelta:
        """Cuánto se detiene el calendario: las semanas COMPLETAS del receso.
        Correr por semanas enteras conserva el día de la semana de cada
        actividad (lo que abría sábado sigue abriendo sábado). Del 23/12 al
        13/01 son 22 días -> 3 semanas; el día suelto lo resuelve
        _ajustar_por_recesos llevando la fecha al día siguiente del receso."""
        semanas = ((self.fin - self.inicio).days + 1) // 7
        return timedelta(weeks=semanas)


FORMATOS_FECHA_RECESO = ("%Y-%m-%d", "%d/%m/%Y")


def _leer_fecha_receso(valor: Any, fila: int, columna: str) -> pd.Timestamp:
    """Acepta AAAA-MM-DD y también DD/MM/AAAA, que es como Excel en español
    guarda el CSV si alguien lo abre y lo vuelve a grabar."""
    texto = str(valor).strip()
    for formato in FORMATOS_FECHA_RECESO:
        try:
            return pd.Timestamp(datetime.strptime(texto, formato))
        except ValueError:
            continue
    raise ValueError(f"recesos_academicos.csv, fila {fila}: {columna} '{texto}' no es una fecha "
                     "válida (se esperaba AAAA-MM-DD o DD/MM/AAAA)")


@lru_cache(maxsize=None)
def cargar_recesos(recesos_file: Path = RECESOS_FILE) -> Tuple[Receso, ...]:
    """Lee el registro de recesos. Sin archivo no hay recesos, pero se avisa:
    si el archivo se perdió, las fechas saldrían sin las vacaciones y eso no
    debe pasar en silencio. Se cachea para no releerlo por cada periodo."""
    if not recesos_file.exists():
        print(Fore.YELLOW + f"\n⚠️  No se encontró {recesos_file}: las fechas se calculan "
                            "sin recesos académicos.")
        return ()

    df = pd.read_csv(recesos_file, dtype=str, encoding="utf-8-sig").fillna("")
    df.columns = [str(c).strip().upper() for c in df.columns]
    faltan = [c for c in ("NIVEL DE ESTUDIO", "INICIO", "FIN") if c not in df.columns]
    if faltan:
        raise ValueError(f"recesos_academicos.csv no tiene la(s) columna(s): {', '.join(faltan)}")

    recesos = []
    for indice, row in df.iterrows():
        fila = indice + 2  # +1 por el encabezado, +1 porque el Excel cuenta desde 1
        if not any(str(v).strip() for v in row.values):
            continue
        nivel = _hoja_para_nivel(row["NIVEL DE ESTUDIO"])  # valida Pregrado/Posgrado
        inicio = _leer_fecha_receso(row["INICIO"], fila, "INICIO")
        fin = _leer_fecha_receso(row["FIN"], fila, "FIN")
        if fin < inicio:
            raise ValueError(f"recesos_academicos.csv, fila {fila}: FIN ({fin.date()}) es "
                             f"anterior a INICIO ({inicio.date()})")
        recesos.append(Receso(nivel_estudio=nivel, inicio=inicio, fin=fin,
                              descripcion=str(row.get("DESCRIPCION", "")).strip()))

    return tuple(sorted(recesos, key=lambda r: r.inicio))


def recesos_del_nivel(nivel_estudio: str, recesos: Tuple[Receso, ...]) -> List[Receso]:
    nivel = _hoja_para_nivel(nivel_estudio)
    return [r for r in recesos if r.nivel_estudio == nivel]


def _ajustar_por_recesos(fecha: pd.Timestamp, recesos: List[Receso]) -> pd.Timestamp:
    """Corre una fecha (de apertura o de cierre) por los recesos del nivel.

    El calendario académico se DETIENE durante el receso: toda fecha desde el
    primer día de receso en adelante se corre las semanas que dura, también
    las que ya caían después del receso -- si solo se movieran las de adentro,
    la semana 8 quedaría después de la 9. Si aun corrida queda dentro del
    receso (el día suelto que no completa semana), pasa al día siguiente al
    receso. Los recesos llegan en orden, y cada uno se compara con la fecha
    ya corrida por los anteriores."""
    for receso in recesos:
        if fecha >= receso.inicio:
            fecha = fecha + receso.corrimiento
            if fecha <= receso.fin:
                fecha = receso.fin + timedelta(days=1)
    return fecha


def calcular_fechas_actividades(periodo: Periodo, plantilla_file: Path = PLANTILLA_FILE,
                                 recesos_file: Path = RECESOS_FILE) -> pd.DataFrame:
    """Reproyecta la plantilla de actividades sobre la fecha real de inicio
    de clases del periodo. Devuelve un DataFrame con el mismo esquema que
    activitiesmaster.csv (tipo, nombre, fecha_inicio, fecha_fin).

    La hora se fija a HORA_APERTURA_LOCAL/HORA_CIERRE_LOCAL (igual al patrón
    ya usado en activitiesmaster.csv) en vez de heredar la hora de la
    plantilla, porque en la hoja Posgrado INICIO/FIN no traen hora real.
    Se declaran en hora de Colombia y salen a UTC, que es lo que guarda
    Canvas: abre a las 00:00 del día de inicio y cierra a las 23:55:59 de la
    noche anterior a FIN (ver DIAS_ANTES_DE_FIN).

    El ancla de offsets es el martes inmediatamente anterior o igual a
    INICIO DE CLASES (ver DIA_SEMANA_ANCLA), no INICIO DE CLASES en sí,
    porque las semanas de actividades siempre arrancan en martes.

    Los recesos del nivel (recesos_academicos.csv) se aplican sobre el día de
    apertura y el día de CIERRE real -- el anterior a FIN --, no sobre FIN:
    una actividad que cierra el martes 22/12 tiene FIN 23/12 y no debe
    correrse por un receso que empieza el 23/12. La columna ajuste_receso
    dice qué se corrió, para el reporte."""
    duracion_dias = (pd.Timestamp(periodo.fin_clases) - pd.Timestamp(periodo.inicio_clases)).days
    semanas_periodo = round(duracion_dias / 7)
    actividades = cargar_plantilla_actividades(periodo.nivel_estudio, plantilla_file, semanas_periodo)
    inicio_clases = _martes_de_referencia(periodo.inicio_clases)
    recesos = recesos_del_nivel(periodo.nivel_estudio, cargar_recesos(recesos_file))

    filas = []
    for act in actividades:
        dia_apertura = inicio_clases + act.offset_inicio
        dia_cierre = inicio_clases + act.offset_fin - DIAS_ANTES_DE_FIN
        nueva_apertura = _ajustar_por_recesos(dia_apertura, recesos)
        nuevo_cierre = _ajustar_por_recesos(dia_cierre, recesos)

        corridas = [campo for campo, antes, despues in (("inicio", dia_apertura, nueva_apertura),
                                                        ("cierre", dia_cierre, nuevo_cierre))
                    if antes != despues]
        apertura = datetime.combine(nueva_apertura.date(), HORA_APERTURA_LOCAL)
        cierre = datetime.combine(nuevo_cierre.date(), HORA_CIERRE_LOCAL)
        filas.append({
            "tipo": act.tipo,
            "nombre": act.nombre,
            "fecha_inicio": a_iso_utc(apertura),
            "fecha_fin": a_iso_utc(cierre),
            "ajuste_receso": ("Corrido por receso: " + " y ".join(corridas)) if corridas else "",
        })

    return pd.DataFrame(filas)


OUTPUT_DIR = find_project_root(__file__) / "data" / "04_activities" / "assignments"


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


# Herramientas del profesor: LTI que viven en la página de Tareas como
# actividad (0 puntos, external_tool) pero no son evaluación -- "Validación
# de módulo" es una encuesta al docente --, así que siempre van sin fecha y
# sin nota. Se dejan fuera del emparejamiento y de los reportes: si no,
# aparecían en todos los cursos como "quedó sin fecha" y tapaban a las
# actividades reales que de verdad quedan sin fecha.
#
# Se reconocen por la URL de la LTI y no por el nombre, igual que en
# inventario_aulas_master.py (URLS_HERRAMIENTAS_PROFESOR): hay aulas que la
# llaman "Validación del módulo".
URLS_HERRAMIENTAS_PROFESOR = (
    "academico.poligran.edu.co/encuesta/lticanvas",   # Validación de módulo
    "academico.poligran.edu.co/pregunta/lticanvas",   # Creación de preguntas
)


def _es_herramienta_del_profesor(actividad: Dict[str, Any]) -> bool:
    url = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "")
    return any(patron in url for patron in URLS_HERRAMIENTAS_PROFESOR)


def planificar_fechas_curso(client: CanvasClient, course_id: int,
                             df_actividades: pd.DataFrame) -> PlanCurso:
    """Empareja la plantilla con los assignments del curso sin escribir nada.

    El emparejamiento es por nombre exacto (case-insensitive, trim) -- mismo
    criterio de aplicar_fechas_a_curso en 06_auditoria_cursos.py. Además de
    las coincidencias devuelve las actividades de la plantilla que no existen
    en el curso y las del curso que no están en la plantilla, que son las dos
    señales que antes se perdían en silencio.

    Las herramientas del profesor (ver URLS_HERRAMIENTAS_PROFESOR) se
    descartan al leer: no se emparejan ni cuentan como extras."""
    actividades_canvas = [
        actividad for actividad in client.paginate(
            f"courses/{course_id}/assignments",
            operation=f"Listar actividades del curso {course_id}",
        )
        if not _es_herramienta_del_profesor(actividad)
    ]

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
            "ajuste_receso": act.get("ajuste_receso", ""),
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

def preguntar_modo() -> Optional[bool]:
    """Simular o aplicar. True = simulación, False = real, None = cancelar."""
    while True:
        opcion = elegir_opcion("¿Cómo quieres ejecutarlo?", [
            "Simular — revisa el resultado sin tocar Canvas",
            "Aplicar — escribe los cambios en Canvas",
            "Cancelar",
        ])
        if opcion == "1":
            return True
        if opcion == "3":
            return None
        if confirmar("⚠️  Se harán cambios reales en Canvas. ¿Confirmas?"):
            return False
        print(Fore.YELLOW + "Cancelado.")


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
                "Ajuste_Receso": item.get("ajuste_receso", ""),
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


def preguntar_siguiente_accion(nivel: str) -> str:
    """Menú de cierre. Devuelve 'seguir', 'nivel' o 'salir'."""
    opcion = elegir_opcion("¿Qué sigue?", [
        f"Seguir en {nivel}",
        "Cambiar de nivel",
        "Salir",
    ])
    return {"1": "seguir", "2": "nivel", "3": "salir"}[opcion]


def _imprimir_avisos_calendario(df_actividades: pd.DataFrame, periodo: Periodo) -> None:
    """Líneas en la ficha del periodo: cuántas fechas movió el receso y si
    alguna actividad termina cerrando después del FIN DE CLASES. Lo segundo
    delata una plantilla que ya trae unas vacaciones metidas a mano en sus
    fechas: el receso se cuenta dos veces y el periodo se alarga."""
    corridas = int((df_actividades["ajuste_receso"] != "").sum())
    if corridas:
        print(Fore.WHITE + f"  🏖️  {_n(corridas, 'actividad', 'actividades')} con fechas corridas "
                           "por receso académico (columna Ajuste_Receso del reporte)")

    fin_clases = pd.Timestamp(periodo.fin_clases).date()
    cierres = [a_fecha_local(f).date() for f in df_actividades["fecha_fin"]]
    tardias = [c for c in cierres if c > fin_clases]
    if tardias:
        print(Fore.YELLOW + f"  ⚠️  {_n(len(tardias), 'actividad', 'actividades')} cierran después del "
                            f"fin de clases ({fin_clases}); la última, el {max(tardias)}. "
                            "Revisar la plantilla y recesos_academicos.csv.")


def preparar_periodo(client: CanvasClient, periodo: Periodo, solo_nuevos: bool
                      ) -> Tuple[pd.DataFrame, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Calcula las fechas del periodo y lista sus cursos. Devuelve
    (actividades, cursos del término, cursos objetivo según el alcance)."""
    df_actividades = calcular_fechas_actividades(periodo)
    cursos = listar_cursos_termino(client, periodo.canvas_term_id)
    procesados = cargar_registro_procesados(periodo.canvas_term_id, OUTPUT_DIR)
    nuevos = cursos_pendientes(cursos, procesados)
    return df_actividades, cursos, (nuevos if solo_nuevos else cursos)


def procesar_periodo(client: CanvasClient, periodo: Periodo) -> bool:
    """Flujo completo para un periodo ya resuelto: calcular fechas, listar
    cursos, elegir alcance y modo, aplicar y reportar. Devuelve False si el
    usuario canceló, para no encadenar otro menú sobre una nada."""
    # La plantilla se carga antes de imprimir la ficha porque puede emitir
    # avisos propios (nombres duplicados) que si no partirían el bloque.
    df_actividades = calcular_fechas_actividades(periodo)

    titulo(f"📅 {periodo.ingreso} · término {periodo.canvas_term_id}")
    print(Fore.WHITE + f"  {periodo.name_term}")
    print(Fore.WHITE + f"  {periodo.nivel_estudio} · clases del "
                       f"{periodo.inicio_clases.date()} al {periodo.fin_clases.date()}")
    print(Fore.WHITE + f"  {_n(len(df_actividades), 'actividad', 'actividades')} en la plantilla")
    _imprimir_avisos_calendario(df_actividades, periodo)

    cursos = listar_cursos_termino(client, periodo.canvas_term_id)
    if not cursos:
        print(Fore.YELLOW + "  Sin cursos en Canvas todavía: no hay nada que hacer.")
        return False

    procesados = cargar_registro_procesados(periodo.canvas_term_id, OUTPUT_DIR)
    nuevos = cursos_pendientes(cursos, procesados)
    print(Fore.WHITE + f"  {_n(len(cursos), 'curso')} en Canvas: {_n(len(nuevos), 'nuevo')}, "
                       f"{len(cursos) - len(nuevos)} ya procesados")

    opcion = elegir_opcion("¿A qué cursos aplicar las fechas?", [
        f"Solo los cursos nuevos ({len(nuevos)})",
        f"Todos los cursos del periodo ({len(cursos)})",
        "Cancelar",
    ])
    if opcion == "3":
        return False

    cursos_objetivo = nuevos if opcion == "1" else cursos
    if not cursos_objetivo:
        print(Fore.YELLOW + "\nNo hay cursos nuevos: todos ya fueron procesados.")
        return False

    dry_run = preguntar_modo()
    if dry_run is None:
        return False

    modo = "🧪 Simulación" if dry_run else "🚀 Aplicando en Canvas"
    titulo(f"{modo} — {_n(len(cursos_objetivo), 'curso')} de {periodo.ingreso}")

    salida = procesar_cursos(client, cursos_objetivo, df_actividades,
                              periodo.canvas_term_id, dry_run)

    imprimir_resumen(salida, dry_run)

    reporte = guardar_reporte(salida, periodo.canvas_term_id, dry_run)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte de Excel: {reporte}")

    snapshot = guardar_snapshot(salida, str(periodo.canvas_term_id))
    if snapshot:
        print(Fore.GREEN + f"💾 Fechas anteriores (para revertir): {snapshot}")

    print(Fore.GREEN + Style.BRIGHT + f"\n🎉 {periodo.ingreso} finalizado.")
    return True


# ── Modo lote: periodos vigentes y futuros ───────────────────────────────

def preguntar_alcance_lote(total_periodos: int) -> Optional[bool]:
    """Alcance para TODOS los periodos del lote. True = solo cursos nuevos,
    False = todos los cursos, None = cancelar."""
    opcion = elegir_opcion(f"¿A qué cursos aplicar, en {_n(total_periodos, 'periodo')}?", [
        "Solo los cursos nuevos de cada periodo",
        "Todos los cursos de cada periodo",
        "Cancelar",
    ])
    return {"1": True, "2": False, "3": None}[opcion]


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
        _imprimir_avisos_calendario(df_actividades, periodo)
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
                   nivel: Optional[str] = None) -> bool:
    """Modo lote: simula todos los periodos vigentes/futuros del nivel
    elegido, muestra el consolidado y solo entonces ofrece aplicarlo.
    Devuelve False si se canceló antes de ejecutar nada."""
    titulo(f"📦 Lote de {nivel or 'todos los niveles'}")
    periodos = pedir_periodos_vigentes(df_terms, nivel)
    if not periodos:
        return False

    solo_nuevos = preguntar_alcance_lote(len(periodos))
    if solo_nuevos is None:
        return False

    # Pasada 1: siempre simulación, para que la decisión de escribir se tome
    # viendo el consolidado real y no a ciegas.
    titulo("🧪 Simulación del lote — no se escribe nada en Canvas")
    consolidado, por_periodo = procesar_lote(client, periodos, solo_nuevos, dry_run=True)
    imprimir_resumen(consolidado, dry_run=True)
    imprimir_resumen_lote(por_periodo, dry_run=True)

    reporte = guardar_reporte_lote(consolidado, por_periodo, dry_run=True)
    if reporte:
        print(Fore.GREEN + f"\n📊 Reporte de la simulación: {reporte}")

    total_cambios = sum(r["Con_Cambio_De_Fecha"] for r in por_periodo)
    if total_cambios == 0:
        print(Fore.GREEN + "\n✅ Nada por cambiar: todas las actividades ya tienen sus fechas.")
        return True

    print(Fore.CYAN + f"\n{_n(total_cambios, 'actividad', 'actividades')} cambiarían de fecha "
                      f"en {_n(len(periodos), 'periodo')}.")
    if not confirmar("⚠️  Se harán cambios reales en Canvas. ¿Confirmas?"):
        print(Fore.YELLOW + "No se aplicó nada. Queda el reporte de la simulación.")
        return True

    # Pasada 2: se recalcula todo (el registro pudo cambiar entre pasadas).
    titulo("🚀 Aplicando el lote en Canvas")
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
    return True


# ── Menú principal ────────────────────────────────────────────────────────

def menu_principal(nivel: str) -> str:
    return elegir_opcion(f"{nivel} — ¿qué deseas hacer?", [
        "Aplicar fechas a los periodos vigentes y futuros",
        "Aplicar fechas a un periodo específico",
        "Volver al nivel de estudio",
    ])


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS · Fechas de actividades")

    # El CSV y la sesión HTTP se crean una sola vez y se reutilizan en todos
    # los periodos que se procesen en la misma corrida.
    df_terms = cargar_terms()
    client = CanvasClient()

    salir = False
    while not salir:
        continuar, nivel = menu_nivel()
        if not continuar:
            break

        while True:
            opcion = menu_principal(nivel)
            if opcion == "3":
                break  # vuelve a elegir nivel de estudio

            if opcion == "1":
                hizo_algo = ejecutar_lote(client, df_terms, nivel)
            else:
                periodo = pedir_periodo(df_terms, nivel)
                if periodo is None:
                    continue  # vuelve al menú del nivel sin preguntar de nuevo
                hizo_algo = procesar_periodo(client, periodo)

            # Si se canceló sin ejecutar nada, se vuelve directo al menú del
            # nivel en vez de encadenar otra pregunta sobre una nada.
            if not hizo_algo:
                continue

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



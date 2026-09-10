"""Periodos académicos: lectura y resolución de terms_power_bi.csv.

Centraliza lo que antes vivía dentro de 01_fechas_actividades.py, para que
cualquier script pueda pedir el periodo por su INGRESO ("202680-K1") — el
código que se usa a diario — en vez del ID numérico de término de Canvas,
que nadie recuerda de memoria y que no se puede validar antes de gastar
llamadas a la API.

El archivo es un export manual de Power BI y SIEMPRE se lee, nunca se
escribe. Columnas que se usan: INGRESO, ID TERM CANVAS, INICIO DE CLASES,
FIN DE CLASES, NAME TERM, NIVEL DE ESTUDIO.

Este módulo es solo datos: no imprime nada ni pregunta nada. Los menús y
prompts que lo consumen viven en canvas_toolkit.cli.
"""

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Tuple

import pandas as pd

from .io_utils import find_project_root

TERMS_FILENAME = "terms_power_bi.csv"

# Ubicación canónica: data/00_terms/. Antes el archivo vivía junto a
# 01_fechas_actividades.py, dentro de scripts/, que es donde va el código y
# no los insumos. Se mantienen rutas alternativas para que mover el archivo
# (o tenerlo a medio sincronizar en OneDrive) no rompa a nadie.
TERMS_SUBDIR = Path("data") / "00_terms"

COLUMNAS_REQUERIDAS = (
    "INGRESO",
    "ID TERM CANVAS",
    "INICIO DE CLASES",
    "FIN DE CLASES",
    "NAME TERM",
    "NIVEL DE ESTUDIO",
)

NIVELES = ("Pregrado", "Posgrado")

# Cuánto se mira hacia atrás al seleccionar periodos "vigentes": además de
# los que aún no empiezan, se incluyen los que arrancaron hace poco, porque
# sus cursos se siguen creando en Canvas durante las primeras semanas.
#
# Cinco semanas y no dos: en la práctica se sigue trabajando sobre periodos
# que llevan más de un mes de clases (matrículas tardías, subgrupos que se
# rehacen), y con el rango corto esos periodos no salían en el lote y había
# que teclearlos por INGRESO uno a uno.
#
# OJO: lo comparten tres scripts, y uno de ellos —01_fechas_actividades— usa
# el lote para ESCRIBIR fechas en Canvas. Ampliar esto le hace ofrecer
# periodos con más clases dadas, donde reaplicar la plantilla mueve entregas
# que los estudiantes ya tienen en curso. El script simula y pide
# confirmación antes de escribir, así que la red está en ese paso.
DIAS_RETROSPECTIVA = 35


@dataclass(frozen=True)
class Periodo:
    """Una fila de terms_power_bi.csv ya tipada."""
    ingreso: str
    canvas_term_id: int
    nivel_estudio: str
    inicio_clases: datetime
    fin_clases: datetime
    name_term: str


@dataclass(frozen=True)
class PeriodoSeleccionado:
    """Un periodo elegido para trabajar, venga del CSV o de un ID crudo.

    Existe porque no todo periodo está en el CSV: uno recién creado en
    Canvas todavía no aparece en el export, y hay 41 filas sin ID TERM
    CANVAS. Así los scripts pueden aceptar un ID numérico como escape sin
    perder la etiqueta legible cuando sí se puede resolver.
    """
    term_id: str
    etiqueta: str                      # INGRESO si se resolvió; "term-1337" si no
    periodo: Optional[Periodo] = None

    @property
    def nivel(self) -> str:
        return self.periodo.nivel_estudio if self.periodo else ""

    @property
    def nombre(self) -> str:
        return self.periodo.name_term if self.periodo else ""

    @classmethod
    def desde_periodo(cls, periodo: Periodo) -> "PeriodoSeleccionado":
        return cls(term_id=str(periodo.canvas_term_id),
                   etiqueta=periodo.ingreso, periodo=periodo)

    @classmethod
    def desde_term_id(cls, term_id, df_terms: Optional[pd.DataFrame] = None
                       ) -> "PeriodoSeleccionado":
        """Envuelve un ID de término numérico, recuperando su INGRESO del CSV
        si está ahí. Sin df_terms (o sin coincidencia) queda la etiqueta
        genérica 'term-<id>'."""
        term_id = str(term_id).strip()
        if df_terms is not None:
            periodo = buscar_por_term_id(term_id, df_terms)
            if periodo is not None:
                return cls.desde_periodo(periodo)
        return cls(term_id=term_id, etiqueta=f"term-{term_id}")


# ── Localización del archivo ─────────────────────────────────────────────

class TermsFileNoEncontrado(FileNotFoundError):
    """No se halló terms_power_bi.csv en ninguna ruta conocida."""

    def __init__(self, candidatos: List[Path]):
        self.candidatos = candidatos
        rutas = "\n  - ".join(str(c) for c in candidatos)
        super().__init__(
            f"No se encontró {TERMS_FILENAME}. Se buscó en:\n  - {rutas}\n"
            "Coloca el archivo en la primera ruta, o define la variable de "
            "entorno TERMS_FILE con su ubicación."
        )


def rutas_candidatas_terms() -> List[Path]:
    """Rutas donde se busca el CSV, en orden de prioridad."""
    candidatos: List[Path] = []

    env_file = os.getenv("TERMS_FILE")
    if env_file:
        candidatos.append(Path(env_file))

    # Compatibilidad: la variable con la que 01_fechas_actividades.py ya
    # permitía reubicar sus insumos.
    env_dir = os.getenv("FECHAS_SOURCE_DIR")
    if env_dir:
        candidatos.append(Path(env_dir) / TERMS_FILENAME)

    raiz = find_project_root()
    candidatos.append(raiz / TERMS_SUBDIR / TERMS_FILENAME)
    candidatos.append(raiz / "scripts" / "04_activities" / "assignments" / TERMS_FILENAME)
    return candidatos


def terms_file_path() -> Path:
    for candidato in rutas_candidatas_terms():
        if candidato.is_file():
            return candidato
    raise TermsFileNoEncontrado(rutas_candidatas_terms())


# ── Carga ────────────────────────────────────────────────────────────────

def cargar_terms(terms_file: Optional[Path] = None) -> pd.DataFrame:
    """Lee el CSV de periodos una sola vez por corrida.

    Se usa utf-8-sig porque el archivo trae BOM: con 'utf-8' el nombre de la
    primera columna llegaría como '﻿INGRESO' y str.strip() no lo quita
    (el BOM no cuenta como espacio).
    """
    path = Path(terms_file) if terms_file else terms_file_path()
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]

    faltantes = [c for c in COLUMNAS_REQUERIDAS if c not in df.columns]
    if faltantes:
        raise ValueError(
            f"{path.name} no tiene las columnas esperadas: {', '.join(faltantes)}. "
            "¿Se exportó de Power BI con otro formato?"
        )

    # Clave de búsqueda normalizada: el usuario escribe el INGRESO a mano
    # ("202680-k1"), y en el archivo viene en mayúsculas.
    df["_ingreso_norm"] = df["INGRESO"].astype(str).str.strip().str.upper()
    return df


def filtrar_por_nivel(df_terms: pd.DataFrame, nivel: Optional[str]) -> pd.DataFrame:
    """Filas del nivel de estudio indicado. Con nivel=None devuelve todo."""
    if not nivel:
        return df_terms
    columna = df_terms["NIVEL DE ESTUDIO"].astype(str).str.strip().str.lower()
    return df_terms[columna == nivel.strip().lower()]


# ── Resolución por INGRESO ───────────────────────────────────────────────

class IngresoNoEncontrado(ValueError):
    """El INGRESO no está en terms_power_bi.csv."""

    def __init__(self, ingreso: str, sugerencias: List[str]):
        self.ingreso = ingreso
        self.sugerencias = sugerencias
        super().__init__(f"El ingreso '{ingreso}' no existe en {TERMS_FILENAME}")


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
    """El INGRESO existe pero su fila no tiene ID TERM CANVAS: hay filas así
    en el archivo (periodos aún no creados en Canvas)."""

    def __init__(self, ingreso: str):
        self.ingreso = ingreso
        super().__init__(f"El ingreso '{ingreso}' no tiene ID TERM CANVAS asignado")


def sugerir_ingresos(ingreso: str, df: pd.DataFrame, limite: int = 8) -> List[str]:
    """INGRESOs que contienen lo tecleado, para ayudar cuando hay un typo o
    solo se recuerda el semestre ('202680' -> los de ese periodo)."""
    if not ingreso:
        return []
    coincidencias = df[df["_ingreso_norm"].str.contains(ingreso, regex=False, na=False)]
    return list(coincidencias["INGRESO"].astype(str).str.strip())[:limite]


def resolver_periodo(ingreso: str, df_terms: Optional[pd.DataFrame] = None,
                      nivel: Optional[str] = None) -> Periodo:
    """Busca el periodo por INGRESO (primera columna del CSV, p. ej.
    '202680-K1') y devuelve sus datos, incluido el canvas_term_id.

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
        raise IngresoNoEncontrado(ingreso, sugerir_ingresos(clave, filtrar_por_nivel(df, nivel)))

    fila = fila.iloc[0]
    nivel_real = str(fila["NIVEL DE ESTUDIO"]).strip()
    if nivel and nivel_real.lower() != nivel.strip().lower():
        raise IngresoDeOtroNivel(ingreso, nivel_real, nivel)

    if pd.isna(fila["ID TERM CANVAS"]):
        raise IngresoSinTermCanvas(ingreso)

    return fila_a_periodo(fila)


def buscar_por_term_id(term_id, df_terms: pd.DataFrame) -> Optional[Periodo]:
    """Periodo cuyo ID TERM CANVAS coincide, o None si ese término no está en
    el CSV (periodo recién creado en Canvas, export desactualizado...)."""
    try:
        objetivo = int(str(term_id).strip())
    except (TypeError, ValueError):
        return None

    ids = pd.to_numeric(df_terms["ID TERM CANVAS"], errors="coerce")
    fila = df_terms[ids == objetivo]
    if fila.empty:
        return None
    return fila_a_periodo(fila.iloc[0])


def fila_a_periodo(fila: pd.Series) -> Periodo:
    return Periodo(
        ingreso=str(fila["INGRESO"]).strip(),
        canvas_term_id=int(fila["ID TERM CANVAS"]),
        nivel_estudio=str(fila["NIVEL DE ESTUDIO"]).strip(),
        inicio_clases=pd.to_datetime(fila["INICIO DE CLASES"]),
        fin_clases=pd.to_datetime(fila["FIN DE CLASES"]),
        name_term=str(fila["NAME TERM"]).strip(),
    )


# ── Selección de periodos vigentes ───────────────────────────────────────

def seleccionar_periodos_vigentes(df_terms: pd.DataFrame,
                                   hoy: Optional[pd.Timestamp] = None,
                                   nivel: Optional[str] = None
                                   ) -> Tuple[List[Periodo], List[str]]:
    """Periodos con INICIO DE CLASES desde hace DIAS_RETROSPECTIVA en
    adelante, ordenados por fecha de inicio y acotados al nivel de estudio.

    'Futuros' + 'iniciados hace <= DIAS_RETROSPECTIVA' es un único rango
    contiguo, así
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
        periodos.append(fila_a_periodo(fila))

    return periodos, sin_term

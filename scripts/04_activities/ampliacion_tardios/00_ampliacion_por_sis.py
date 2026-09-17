#!/usr/bin/env python3
"""
Ampliación individual de actividades vencidas, a partir de un Excel de
pares (estudiante, curso) identificados por sus códigos SIS.

Cada fila del Excel es "a este estudiante, en este curso, ampliarle lo que
tenga vencido". La ampliación se aplica como un assignment_override con un
único student_id: afecta SOLO a ese estudiante en ese curso, y no toca las
fechas base que ven sus compañeros.

Entrada: data.xlsx junto a este script, con dos columnas:

    ID_SIS                       PIDM
    DRE-51391-202680-K1-10639    146451

Los encabezados se reconocen con tolerancia: la columna del curso puede venir
como ID_SIS, SIS_ID, sis_course_id o CANVAS (como la nombra la base de
matricula tardia del area), y las columnas de mas se ignoran. Para leer otro
archivo, se pasa su ruta como argumento o en la variable TARDIOS_FILE:

    python 00_ampliacion_por_sis.py ../assignments/estudiantes_tardios.xlsx

El periodo NO se pide: viene dentro del propio ID_SIS. El formato es
    <PROGRAMA>-<MATERIA>-<INGRESO>-<NRC>   p. ej. DRE-51391-202680-K1-10639
y el INGRESO ("202680-K1") se resuelve contra data/00_terms/terms_power_bi.csv
para obtener el ID de término de Canvas. Eso hace que el periodo se valide
solo, y que una fila cuyo curso viva en otro término se detecte antes de
tocar nada (ver _verificar_periodo).

Los identificadores se resuelven con los lookups exactos de Canvas
(users/sis_user_id: y courses/sis_course_id:) en vez de barrer los cursos
del término y buscar la coincidencia: son 79 llamadas en vez de listar
cuatro términos completos.

Solo se amplían QUIZZES (submission_types incluye 'online_quiz'), igual que
la Opción 5 de 02_ampliacion_actividades.py. Tareas, foros y entregas de
archivo quedan fuera a propósito.

Una actividad se considera vencida contra su fecha EFECTIVA para ese
estudiante: si ya tiene un override personal, esa es su fecha; si no, la
base del curso. De ahí sale una propiedad útil: un estudiante cuyo override
ya está a futuro NO se vuelve a tocar, porque su actividad no está vencida.
Cuando sí hay que ampliar y ya existe un override suyo, se ACTUALIZA (PUT)
en vez de crear otro, para no dejar dos overrides compitiendo.

Además de la fecha se conceden INTENTOS cuando hacen falta. Estos quizzes
suelen permitir un único intento y el estudiante ya lo gastó: reabrirle la
fecha sin devolverle un intento no le sirve de nada, porque Canvas lo sigue
bloqueando al entrar. Por eso, a quien quede con 0 intentos disponibles se
le suma uno junto con la ampliación. A quien tenga intentos disponibles (o
ilimitados) no se le toca nada.

El script arranca siempre preguntando simulación o ejecución real, y no
escribe nada en Canvas hasta que se confirma la vista previa completa.

Cuando el archivo trae varios periodos se puede elegir cuáles procesar, antes
de la primera llamada a Canvas: una corrida completa son horas, y hacer
primero un periodo pequeño permite revisar el informe antes de lanzar el
resto. ENTER los toma todos.

Reutiliza el motor ya probado de 02_ampliacion_actividades.py (presets de
fechas, lectura de actividades y creación de overrides) importándolo, no
copiándolo: ese archivo empieza por un dígito, así que se carga con
importlib.

ESTE NO ES EL PROCESO MASIVO
----------------------------
Hay dos ampliaciones de tardíos y son casos distintos, no dos formas de
hacer lo mismo:

    ESTE SCRIPT          ampliación PUNTUAL. Una lista corta identificada por
                         ID SIS, con vista previa antes de aplicar e informe
                         Excel fila por ACTIVIDAD. Se corre a menudo y se
                         revisa a ojo.

    02_ampliacion_       ampliación MASIVA (opción 5). La base institucional
    actividades.py       de matrículas tardías, miles de filas, con checkpoint
                         reanudable y SIN vista previa —analizarlas para
                         mostrarlas cuesta lo mismo que ejecutarlas—.

La diferencia no es de tamaño sino de lo que cada caso necesita: el masivo
necesita reanudarse tras un corte; el puntual necesita que alguien vea qué va
a pasar antes de que pase, y que quede constancia de qué se tocó. Por eso
viven aparte.

Lo que SÍ comparten es el motor: los overrides, los intentos y la lectura de
actividades salen de un solo sitio. Ahí es donde una divergencia haría daño,
y por eso no se copia.
"""

import importlib.util
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.io_utils import generate_timestamp
from canvas_toolkit.terms import buscar_por_term_id, cargar_terms, resolver_periodo
from canvas_toolkit.cli import confirmar, extraer_nombre_curso

init(autoreset=True)

BAR = "─" * 62
# El archivo de entrada por defecto vive junto al script, pero el area lo
# exporta con otros nombres y en otras carpetas (p. ej. estudiantes_tardios.xlsx
# en 04_activities/assignments). Se puede apuntar a otro con el primer argumento
# de linea de comandos o con TARDIOS_FILE, mismo patron que FECHAS_SOURCE_DIR
# en 01_fechas_actividades.py.
ARCHIVO_POR_DEFECTO = Path(__file__).resolve().parent / "data.xlsx"


def _resolver_archivo_entrada(argumentos=None) -> Path:
    """Ruta del Excel de entrada: argumento > TARDIOS_FILE > data.xlsx."""
    argumentos = sys.argv[1:] if argumentos is None else argumentos
    if argumentos:
        return Path(argumentos[0]).expanduser()
    desde_entorno = os.getenv("TARDIOS_FILE")
    if desde_entorno:
        return Path(desde_entorno).expanduser()
    return ARCHIVO_POR_DEFECTO
OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "04_activities" / "ampliacion_tardios"

# Cuántos pares (estudiante, curso) se resuelven contra Canvas a la vez. El
# tope lo marca el pool de conexiones de CanvasClient (pool_maxsize=20).
HILOS = 6


# ── Motor heredado de 02_ampliacion_actividades.py ───────────────────────────

def _cargar_motor():
    """Importa 02_ampliacion_actividades.py como módulo.

    Su nombre empieza por un dígito, así que no es un identificador válido y
    no se puede importar con 'import'. Se carga por ruta para reutilizar tal
    cual lo que ya está probado en producción —presets de fechas, lectura de
    actividades con su fecha efectiva, creación/actualización de overrides—
    en vez de mantener una segunda copia de esa lógica que se desincronice.
    """
    ruta = Path(__file__).resolve().parents[1] / "assignments" / "02_ampliacion_actividades.py"
    if not ruta.is_file():
        raise FileNotFoundError(
            f"No se encontró el motor de ampliación en {ruta}. "
            "Este script reutiliza sus funciones y no puede correr sin él."
        )
    spec = importlib.util.spec_from_file_location("motor_ampliacion", ruta)
    modulo = importlib.util.module_from_spec(spec)
    # El motor se registra en sys.modules antes de ejecutarlo porque su
    # cuerpo instancia CanvasClient al importarse.
    sys.modules["motor_ampliacion"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


motor = _cargar_motor()


# ── Parseo del ID SIS ────────────────────────────────────────────────────────

# DRE-51391-202680-K1-10639
#  │     │     └─ INGRESO (202680-K1): lo que se resuelve contra el CSV
#  │     └─ código de materia
#  └─ programa
# El INGRESO es <6 dígitos><guion><sufijo>; el NRC final es numérico.
PATRON_ID_SIS = re.compile(
    r"^(?P<programa>[A-Za-z]+)-(?P<materia>\d+)-(?P<ingreso>\d{6}-[A-Za-z0-9]+)-(?P<nrc>\d+)$"
)


def extraer_ingreso(id_sis: str) -> Optional[str]:
    """El INGRESO ('202680-K1') embebido en un ID SIS, o None si no encaja
    con el formato esperado."""
    coincidencia = PATRON_ID_SIS.match(str(id_sis).strip())
    return coincidencia.group("ingreso").upper() if coincidencia else None


# ── Modelo de la corrida ─────────────────────────────────────────────────────

@dataclass
class Fila:
    """Un par (estudiante, curso) del Excel, ya validado offline."""
    id_sis: str
    pidm: str
    ingreso: str
    term_id: Optional[int]
    etiqueta_periodo: str


@dataclass
class Descarte:
    """Una fila que no se procesa, con el motivo para el informe."""
    id_sis: str
    pidm: str
    motivo: str


@dataclass
class Objetivo:
    """Un par ya resuelto en Canvas, con sus actividades vencidas."""
    fila: Fila
    estudiante: dict
    curso: dict
    actividades: List[dict] = field(default_factory=list)

    @property
    def nombre_curso(self) -> str:
        return extraer_nombre_curso(self.curso.get("name", "")) or f"Curso {self.curso.get('id')}"


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


# ── Fase 1: leer y validar el Excel (sin tocar Canvas) ───────────────────────

# "canvas" es como la nombra la base de matrícula tardía que exporta el área;
# el contenido es el mismo sis_course_id.
COLUMNAS_ID_SIS = ("id_sis", "sis_id", "id sis", "sis_course_id", "curso_sis",
                   "canvas")
COLUMNAS_PIDM = ("pidm", "user_id", "sis_user_id", "sis_id_estudiante", "id_estudiante")


def _resolver_columna(df: pd.DataFrame, candidatas: Tuple[str, ...]) -> Optional[str]:
    """Nombre real de la columna, tolerando mayúsculas y espacios."""
    normalizadas = {str(c).strip().lower(): c for c in df.columns}
    for candidata in candidatas:
        if candidata in normalizadas:
            return normalizadas[candidata]
    return None


def leer_entrada(ruta: Path, df_terms: pd.DataFrame) -> Tuple[List[Fila], List[Descarte]]:
    """Lee el Excel y devuelve (filas válidas, descartes).

    Todo lo que se puede rechazar sin gastar una llamada a Canvas se rechaza
    aquí: formato del ID SIS, INGRESO inexistente en el CSV, duplicados. Así
    un archivo mal armado se detecta en segundos y no a mitad del barrido.
    """
    df = pd.read_excel(ruta)

    col_sis = _resolver_columna(df, COLUMNAS_ID_SIS)
    col_pidm = _resolver_columna(df, COLUMNAS_PIDM)
    if not col_sis or not col_pidm:
        raise ValueError(
            f"{ruta.name} debe tener una columna de ID SIS y una de PIDM. "
            f"Encontradas: {list(df.columns)}"
        )

    filas: List[Fila] = []
    descartes: List[Descarte] = []
    vistos: set = set()
    # El CSV de periodos se consulta una vez por INGRESO, no por fila: son
    # 328 filas y 4 periodos.
    cache_ingreso: Dict[str, Tuple[Optional[int], str, Optional[str]]] = {}

    for numero, registro in enumerate(df.to_dict("records"), start=2):
        id_sis = str(registro.get(col_sis, "") or "").strip()
        pidm_bruto = registro.get(col_pidm)
        # El PIDM llega como int64 desde Excel: str(146451.0) rompería el
        # lookup por SIS, así que se normaliza a entero cuando lo es.
        if pd.isna(pidm_bruto):
            pidm = ""
        elif isinstance(pidm_bruto, float) and pidm_bruto.is_integer():
            pidm = str(int(pidm_bruto))
        else:
            pidm = str(pidm_bruto).strip()

        if not id_sis or not pidm:
            descartes.append(Descarte(id_sis, pidm, f"Fila {numero}: ID_SIS o PIDM vacío"))
            continue

        clave = (id_sis, pidm)
        if clave in vistos:
            descartes.append(Descarte(id_sis, pidm, f"Fila {numero}: duplicado en el archivo"))
            continue
        vistos.add(clave)

        ingreso = extraer_ingreso(id_sis)
        if not ingreso:
            descartes.append(Descarte(
                id_sis, pidm,
                "ID_SIS no tiene el formato PROGRAMA-MATERIA-INGRESO-NRC"))
            continue

        if ingreso not in cache_ingreso:
            try:
                periodo = resolver_periodo(ingreso, df_terms)
                cache_ingreso[ingreso] = (periodo.canvas_term_id, periodo.ingreso, None)
            except Exception as e:
                cache_ingreso[ingreso] = (None, ingreso, str(e))

        term_id, etiqueta, error = cache_ingreso[ingreso]
        if error:
            descartes.append(Descarte(id_sis, pidm, f"Periodo '{ingreso}' no resuelto: {error}"))
            continue

        filas.append(Fila(id_sis=id_sis, pidm=pidm, ingreso=ingreso,
                          term_id=term_id, etiqueta_periodo=etiqueta))

    return filas, descartes


def resumir_entrada(filas: List[Fila], descartes: List[Descarte]) -> None:
    print(Fore.WHITE + f"\n  Filas válidas:   {len(filas)}")
    print(Fore.WHITE + f"  Estudiantes:     {len({f.pidm for f in filas})}")
    print(Fore.WHITE + f"  Cursos:          {len({f.id_sis for f in filas})}")

    conteo: Dict[str, int] = {}
    for fila in filas:
        conteo[fila.etiqueta_periodo] = conteo.get(fila.etiqueta_periodo, 0) + 1
    if conteo:
        print(Fore.WHITE + "\n  Periodos detectados:")
        for etiqueta, cantidad in sorted(conteo.items()):
            term_id = next(f.term_id for f in filas if f.etiqueta_periodo == etiqueta)
            print(Fore.WHITE + f"    {etiqueta:<14} término {term_id:<6} {cantidad} fila(s)")

    if descartes:
        print(Fore.YELLOW + f"\n  ⚠️  {len(descartes)} fila(s) descartada(s):")
        for descarte in descartes[:10]:
            print(Fore.YELLOW + f"     • {descarte.id_sis or '(vacío)'} / "
                                f"{descarte.pidm or '(vacío)'} — {descarte.motivo}")
        if len(descartes) > 10:
            print(Fore.YELLOW + f"     … y {len(descartes) - 10} más (van en el informe)")


def filtrar_por_periodo(filas: List[Fila]) -> List[Fila]:
    """Deja al operador quedarse con uno o varios periodos del archivo.

    La base trae varios semestres juntos y no siempre se quieren todos en la
    misma corrida: procesar un periodo chico primero permite ver el informe
    completo antes de comprometerse con miles de filas. Se pregunta ANTES de
    tocar Canvas para no gastar llamadas en filas que se van a descartar.

    ENTER sin escribir nada = todos los periodos (comportamiento anterior).
    """
    etiquetas = sorted({f.etiqueta_periodo for f in filas})
    if len(etiquetas) < 2:
        return filas

    conteo = {e: sum(1 for f in filas if f.etiqueta_periodo == e) for e in etiquetas}

    print(Fore.WHITE + "\n  ¿Qué periodos procesar?")
    for numero, etiqueta in enumerate(etiquetas, start=1):
        print(Fore.WHITE + f"    {numero}) {etiqueta:<14} {conteo[etiqueta]} fila(s)")
    print(Fore.WHITE + "    ENTER = todos")

    while True:
        respuesta = input("\n  Números separados por coma (o ENTER): ").strip()
        if not respuesta:
            return filas

        elegidos = set()
        valido = True
        for parte in respuesta.replace(" ", "").split(","):
            if not parte:
                continue
            if not parte.isdigit() or not (1 <= int(parte) <= len(etiquetas)):
                print(Fore.YELLOW + f"  '{parte}' no es una opción entre 1 y {len(etiquetas)}.")
                valido = False
                break
            elegidos.add(etiquetas[int(parte) - 1])

        if not valido:
            continue
        if not elegidos:
            print(Fore.YELLOW + "  No seleccionaste ninguno.")
            continue

        filtradas = [f for f in filas if f.etiqueta_periodo in elegidos]
        print(Fore.WHITE + f"\n  Seleccionado(s): {', '.join(sorted(elegidos))}"
                           f"  →  {len(filtradas)} fila(s)")
        return filtradas


# ── Fase 2: resolver contra Canvas ───────────────────────────────────────────

def _verificar_periodo(curso: dict, fila: Fila, df_terms: pd.DataFrame) -> Optional[str]:
    """Comprueba que el curso viva en el término que dice su ID SIS.

    Un desajuste aquí significa que el ID SIS del Excel apunta a un curso de
    otro periodo (código reciclado entre semestres, típicamente). Ampliar ahí
    tocaría un curso que no es el que se quería, así que se descarta.
    """
    term_real = curso.get("enrollment_term_id")
    if term_real is None or fila.term_id is None or int(term_real) == int(fila.term_id):
        return None
    periodo_real = buscar_por_term_id(term_real, df_terms)
    nombre_real = periodo_real.ingreso if periodo_real else f"término {term_real}"
    return (f"El curso está en {nombre_real}, pero su ID SIS dice "
            f"{fila.etiqueta_periodo} (término {fila.term_id})")


def _esta_matriculado(client: CanvasClient, course_id: int, user_id: int) -> bool:
    """Si el estudiante tiene matrícula activa en el curso.

    Canvas acepta crear un override con el student_id de alguien que no está
    matriculado: no falla, pero deja un override huérfano que nadie ve y que
    no amplía nada. Verificarlo antes es lo que evita reportar como aplicada
    una ampliación que en realidad no llegó a ningún estudiante.
    """
    matriculas = client.get(
        f"courses/{course_id}/enrollments",
        params={"user_id": user_id, "type[]": "StudentEnrollment",
                "state[]": ["active", "invited"], "per_page": 10},
        operation=f"Matrícula de {user_id} en curso {course_id}",
    )
    return bool(matriculas)


def resolver_objetivo(client: CanvasClient, fila: Fila, df_terms: pd.DataFrame,
                      cache_estudiantes: Dict[str, Optional[dict]],
                      cache_cursos: Dict[str, Optional[dict]],
                      ) -> Tuple[Optional[Objetivo], Optional[Descarte]]:
    """Resuelve una fila a (estudiante, curso) de Canvas y la valida.

    Devuelve (objetivo, None) si todo cuadra, o (None, descarte) con el
    motivo. Las cachés son por PIDM y por ID SIS: 328 filas se resuelven con
    117 + 79 llamadas.
    """
    estudiante = cache_estudiantes.get(fila.pidm)
    if estudiante is None:
        return None, Descarte(fila.id_sis, fila.pidm,
                              f"PIDM {fila.pidm} no existe en Canvas")

    curso = cache_cursos.get(fila.id_sis)
    if curso is None:
        return None, Descarte(fila.id_sis, fila.pidm,
                              f"ID SIS {fila.id_sis} no existe en Canvas")

    desajuste = _verificar_periodo(curso, fila, df_terms)
    if desajuste:
        return None, Descarte(fila.id_sis, fila.pidm, desajuste)

    try:
        if not _esta_matriculado(client, curso["id"], estudiante["id"]):
            return None, Descarte(
                fila.id_sis, fila.pidm,
                f"{estudiante.get('name', fila.pidm)} no tiene matrícula activa en el curso")
    except CanvasAPIError as e:
        return None, Descarte(fila.id_sis, fila.pidm, f"Error al verificar matrícula: {e}")

    return Objetivo(fila=fila, estudiante=estudiante, curso=curso), None


def _precargar(client: CanvasClient, filas: List[Fila]
               ) -> Tuple[Dict[str, Optional[dict]], Dict[str, Optional[dict]]]:
    """Resuelve en paralelo los PIDM y los ID SIS únicos.

    Los fallos se guardan como None en la caché: se reportan después, fila
    por fila, para que el motivo salga junto al par que lo provocó.
    """
    pidms = sorted({f.pidm for f in filas})
    ids_sis = sorted({f.id_sis for f in filas})

    print(Fore.WHITE + f"  Resolviendo {len(pidms)} estudiantes y {len(ids_sis)} cursos "
                       f"({HILOS} en paralelo)…")

    def buscar_estudiante(pidm: str) -> Optional[dict]:
        try:
            return client.get_by_sis_user_id(pidm)
        except CanvasAPIError:
            return None

    def buscar_curso(id_sis: str) -> Optional[dict]:
        try:
            return client.get_by_sis_course_id(id_sis)
        except CanvasAPIError:
            return None

    with ThreadPoolExecutor(max_workers=HILOS) as pool:
        estudiantes = dict(zip(pidms, pool.map(buscar_estudiante, pidms)))
        cursos = dict(zip(ids_sis, pool.map(buscar_curso, ids_sis)))

    faltan_est = sum(1 for v in estudiantes.values() if v is None)
    faltan_cur = sum(1 for v in cursos.values() if v is None)
    if faltan_est:
        print(Fore.YELLOW + f"  ⚠️  {faltan_est} PIDM no se encontraron en Canvas")
    if faltan_cur:
        print(Fore.YELLOW + f"  ⚠️  {faltan_cur} ID SIS no se encontraron en Canvas")

    return estudiantes, cursos


# ── Fase 3: detectar actividades vencidas ────────────────────────────────────

def detectar_vencidas(objetivo: Objetivo, ahora: datetime) -> List[dict]:
    """Quizzes cuya fecha efectiva para ESTE estudiante ya pasó.

    La fecha efectiva la calcula el motor (override personal si existe, si no
    la base del curso). Por eso un estudiante al que ya se le amplió a futuro
    no aparece aquí: su fecha efectiva es futura y la actividad no está
    vencida. Las actividades sin fecha nunca vencen y quedan fuera.
    """
    actividades = motor.obtener_actividades_con_datos_completos(
        objetivo.curso["id"], objetivo.estudiante["id"])

    vencidas = []
    for actividad in actividades:
        vence = actividad.get("due_at_local")
        if vence is None:
            continue
        if vence.tzinfo is not None:
            vence = vence.replace(tzinfo=None)
        if vence < ahora:
            vencidas.append(actividad)
    return vencidas


def sin_intentos(actividad: dict) -> bool:
    """Si al estudiante no le queda ningún intento en este quiz.

    'Ilimitado' es el texto que usa el motor cuando allowed_attempts es
    negativo; ahí nunca falta nada. Un quiz de un intento ya presentado da 0
    y es justo el caso que hay que destrabar."""
    return actividad.get("intentos_disponibles") == 0


def conceder_intento(objetivo: Objetivo, actividad: dict) -> Tuple[bool, str]:
    """Suma un intento extra al estudiante en este quiz.

    Delega en el motor, que ya distingue el endpoint correcto: los quizzes
    clásicos se destraban con quizzes/{id}/extensions y el resto con
    extra_attempts sobre la submission. Devuelve (ok, error) en vez de
    propagar: que falle un intento no debe abortar el resto del lote.
    """
    try:
        ok = motor.agregar_intento_extra(
            objetivo.curso["id"], actividad["id"], objetivo.estudiante["id"], 1)
        return bool(ok), "" if ok else "Canvas rechazó el intento extra"
    except CanvasAPIError as e:
        return False, str(e)


def solicitar_fecha_cierre() -> Optional[datetime]:
    """Pide solo la fecha de cierre de la ampliación.

    El selector del motor (solicitar_fechas_extension) pide un rango completo
    inicio→fin, porque las opciones 4, 5 y 6 sí mueven la apertura. Aquí la
    apertura se conserva, así que ese campo no se usa: pedirlo solo confunde
    al operador y le hace teclear un dato que se descarta.

    Se acepta DD/MM/YYYY (cierra a las 23:55, como los presets del motor) o
    DD/MM/YYYY HH:MM para una hora exacta. Devuelve None si se cancela.
    """
    print(Fore.WHITE + "\n  Fecha de CIERRE de las actividades ampliadas.")
    print(Fore.WHITE + "  Formatos: DD/MM/YYYY  (cierra 23:55)  o  DD/MM/YYYY HH:MM")
    print(Fore.WHITE + "  ENTER vacío para cancelar.")

    while True:
        texto = input("\n  Nueva fecha de cierre: ").strip()
        if not texto:
            return None

        for formato, ajuste in (("%d/%m/%Y %H:%M", None),
                                ("%d/%m/%Y", {"hour": 23, "minute": 55})):
            try:
                fecha = datetime.strptime(texto, formato)
            except ValueError:
                continue
            if ajuste:
                fecha = fecha.replace(second=0, microsecond=0, **ajuste)
            else:
                fecha = fecha.replace(second=0, microsecond=0)
            break
        else:
            print(Fore.YELLOW + "  ❌ Formato no válido. Use DD/MM/YYYY o DD/MM/YYYY HH:MM")
            continue

        # Una fecha pasada dejaria la actividad tan vencida como estaba: el
        # lote entero no serviria de nada y no se veria hasta revisar Canvas.
        if fecha <= datetime.now():
            print(Fore.YELLOW + f"  ❌ {fecha.strftime('%d/%m/%Y %H:%M')} ya pasó. "
                                "La ampliación no serviría de nada.")
            continue

        dias = (fecha - datetime.now()).days
        print(Fore.WHITE + f"\n  🔴 Cierre: {fecha.strftime('%d/%m/%Y %H:%M')}  "
                           f"(dentro de {dias} día(s))")
        if confirmar("  ¿Confirmar esta fecha?"):
            return fecha
        print(Fore.YELLOW + "  ↩️  Volviendo…")


# ── Fase 4: vista previa ─────────────────────────────────────────────────────

def mostrar_vista_previa(objetivos: List[Objetivo], fin: datetime) -> None:
    titulo("📋 VISTA PREVIA — AMPLIACIONES A APLICAR")
    print(Fore.WHITE + f"  Nuevo cierre: 🔴 {fin.strftime('%d/%m/%Y %H:%M')}")
    print(Fore.WHITE + "  La fecha de apertura de cada actividad NO se modifica.")

    por_estudiante: Dict[str, List[Objetivo]] = {}
    for objetivo in objetivos:
        por_estudiante.setdefault(objetivo.fila.pidm, []).append(objetivo)

    for pidm, sus_objetivos in por_estudiante.items():
        nombre = sus_objetivos[0].estudiante.get("name", pidm)
        print(Fore.CYAN + f"\n  👤 {nombre}  (PIDM: {pidm})")
        for objetivo in sus_objetivos:
            print(Fore.WHITE + f"    📘 {objetivo.nombre_curso}  "
                               f"[{objetivo.fila.id_sis}]")
            for actividad in objetivo.actividades:
                vence = actividad.get("due_at_local")
                venció = vence.strftime("%d/%m/%Y %H:%M") if vence else "sin fecha"
                marcas = []
                if actividad.get("tiene_override_personal"):
                    marcas.append("🔵 ya tiene override")
                if sin_intentos(actividad):
                    marcas.append("🎯 +1 intento")
                marca = ("  " + " · ".join(marcas)) if marcas else ""
                nombre_act = actividad["name"]
                if len(nombre_act) > 46:
                    nombre_act = nombre_act[:45] + "…"
                print(Fore.WHITE + f"       🔴 {nombre_act:<46} venció {venció}{marca}")

    total_actividades = sum(len(o.actividades) for o in objetivos)
    total_intentos = sum(1 for o in objetivos for a in o.actividades if sin_intentos(a))
    print(Fore.CYAN + f"\n{BAR}")
    print(Fore.WHITE + f"  {len(por_estudiante)} estudiante(s)  |  "
                       f"{len(objetivos)} curso(s)  |  "
                       f"{total_actividades} actividad(es) a ampliar")
    if total_intentos:
        print(Fore.WHITE + f"  🎯 {total_intentos} de ellas requieren +1 intento "
                           "(el estudiante ya agotó los suyos)")
    print(Fore.CYAN + BAR)


# ── Fase 5: aplicar ──────────────────────────────────────────────────────────

def _fecha_corta(iso: Optional[str]) -> str:
    """La fecha de Canvas en hora local y legible, o "" si no se puede leer.

    Canvas devuelve UTC y el informe habla en hora de Bogotá, igual que
    `due_at_local` del motor: mismo -5 y mismo formato, para que las dos
    columnas de fechas del Excel se puedan comparar a ojo.
    """
    if not iso:
        return ""
    try:
        momento = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    return (momento.replace(tzinfo=None) - timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")


def aplicar(objetivos: List[Objetivo], fin: datetime) -> List[dict]:
    """Amplía la fecha de cada actividad y, si hace falta, concede el intento.

    La fecha va primero: si la ampliación falla no tiene sentido regalar un
    intento para una actividad que sigue cerrada. El intento solo se toca
    cuando el estudiante quedó en 0, y su fallo no invalida la ampliación
    —queda anotado aparte en el informe—, porque la fecha sí se movió.

    La parte delicada del override la resuelve el motor: busca el existente
    paginando (un curso con muchos overrides no cabe en una página y crear
    otro dejaría duplicados) y hace PUT sobre él en vez de POST.
    """
    titulo("🚀 APLICANDO AMPLIACIONES")
    # fecha_inicio=None es como el motor expresa "conservar el inicio": copia
    # al override la apertura que la actividad ya tiene, en vez de dejarlo sin
    # fecha de apertura (ver extender_actividad_estudiante).
    fin_iso = fin.isoformat()
    resultados: List[dict] = []

    for objetivo in objetivos:
        print(Fore.CYAN + f"\n  👤 {objetivo.estudiante.get('name')}  "
                          f"📘 {objetivo.nombre_curso}")
        for actividad in objetivo.actividades:
            print(Fore.WHITE + f"    📝 {actividad['name']}")
            vence = actividad.get("due_at_local")
            apertura = actividad.get("unlock_at_base")
            try:
                # fecha_inicio=None: el estudiante conserva la apertura de la
                # actividad —el motor la copia al override—. Aqui solo se corre
                # el cierre, que es lo que bloquea al que se matriculo tarde.
                ok = motor.extender_actividad_estudiante(
                    objetivo.curso["id"], actividad["id"], objetivo.estudiante["id"],
                    None, fin_iso, actividad["name"], objetivo.estudiante)
                error = ""
            except CanvasAPIError as e:
                ok, error = False, str(e)
                print(Fore.RED + f"    ❌ {e}")

            intento_estado = "No requerido"
            if ok and sin_intentos(actividad):
                concedido, error_intento = conceder_intento(objetivo, actividad)
                intento_estado = "Concedido" if concedido else f"Falló: {error_intento}"
                if not concedido:
                    print(Fore.YELLOW + f"    ⚠️  Fecha ampliada, pero el intento extra falló: "
                                        f"{error_intento}")
            elif sin_intentos(actividad):
                intento_estado = "No intentado (falló la ampliación)"

            resultados.append({
                "PIDM": objetivo.fila.pidm,
                "Estudiante": objetivo.estudiante.get("name", ""),
                "Canvas_User_ID": objetivo.estudiante["id"],
                "ID_SIS": objetivo.fila.id_sis,
                "Curso": objetivo.nombre_curso,
                "Canvas_Course_ID": objetivo.curso["id"],
                "Periodo": objetivo.fila.etiqueta_periodo,
                "Actividad_ID": actividad["id"],
                "Actividad": actividad["name"],
                "Vencia_El": vence.strftime("%Y-%m-%d %H:%M") if vence else "",
                "Apertura": _fecha_corta(apertura) if apertura else "Sin fecha",
                "Nueva_Fecha_Fin": fin.strftime("%Y-%m-%d %H:%M"),
                "Tenia_Override": "Sí" if actividad.get("tiene_override_personal") else "No",
                "Intentos_Disponibles_Antes": actividad.get("intentos_disponibles"),
                "Intento_Extra": intento_estado,
                "Resultado": "Aplicada" if ok else "Fallida",
                "Error": error,
            })

    return resultados


# ── Fase 6: informe ──────────────────────────────────────────────────────────

COLUMNAS_RESULTADO = [
    "PIDM", "Estudiante", "Canvas_User_ID", "ID_SIS", "Curso", "Canvas_Course_ID",
    "Periodo", "Actividad_ID", "Actividad", "Vencia_El", "Apertura",
    "Nueva_Fecha_Fin", "Tenia_Override", "Intentos_Disponibles_Antes",
    "Intento_Extra", "Resultado", "Error",
]
COLUMNAS_DESCARTE = ["ID_SIS", "PIDM", "Motivo"]


def _a_dataframe(filas: List[dict], columnas: List[str]) -> pd.DataFrame:
    """DataFrame que conserva sus columnas aunque no haya filas: si no, un
    df['Resultado'] posterior revienta con KeyError cuando todo falló."""
    return pd.DataFrame(filas) if filas else pd.DataFrame(columns=columnas)


def generar_informe(resultados: List[dict], descartes: List[Descarte],
                    fin: datetime, simulacion: bool) -> Optional[Path]:
    if not resultados and not descartes:
        print(Fore.YELLOW + "\n  Nada que informar.")
        return None

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    sufijo = "_SIMULACION" if simulacion else ""
    ruta = OUTPUT_DIR / f"ampliacion_tardios_{generate_timestamp()}{sufijo}.xlsx"

    df = _a_dataframe(resultados, COLUMNAS_RESULTADO)
    aplicadas = df[df["Resultado"] == "Aplicada"] if not df.empty else df
    fallidas = df[df["Resultado"] == "Fallida"] if not df.empty else df
    df_descartes = _a_dataframe(
        [{"ID_SIS": d.id_sis, "PIDM": d.pidm, "Motivo": d.motivo} for d in descartes],
        COLUMNAS_DESCARTE)

    # Se escribe en un temporal y se renombra al final: un Ctrl+C a mitad de
    # las hojas dejaba un .xlsx incompleto con pinta de estar terminado.
    parcial = ruta.with_name(ruta.name + ".parcial")
    try:
        with pd.ExcelWriter(parcial, engine="openpyxl") as writer:
            pd.DataFrame({
                "Métrica": [
                    "Modo", "Fecha de ejecución", "Apertura", "Nuevo cierre",
                    "Ampliaciones aplicadas", "Ampliaciones fallidas",
                    "Intentos extra concedidos", "Intentos extra fallidos",
                    "Estudiantes afectados", "Cursos afectados", "Filas descartadas",
                ],
                "Valor": [
                    "SIMULACIÓN (sin cambios reales)" if simulacion else "Ejecución real",
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "Sin cambio (se conserva la de cada actividad)",
                    fin.strftime("%Y-%m-%d %H:%M"),
                    len(aplicadas), len(fallidas),
                    int((df["Intento_Extra"] == "Concedido").sum()) if not df.empty else 0,
                    int(df["Intento_Extra"].astype(str).str.startswith("Falló").sum())
                    if not df.empty else 0,
                    aplicadas["PIDM"].nunique() if not aplicadas.empty else 0,
                    aplicadas["ID_SIS"].nunique() if not aplicadas.empty else 0,
                    len(descartes),
                ],
            }).to_excel(writer, sheet_name="Resumen", index=False)

            _a_dataframe(aplicadas.to_dict("records"), COLUMNAS_RESULTADO).to_excel(
                writer, sheet_name="Aplicadas", index=False)
            _a_dataframe(fallidas.to_dict("records"), COLUMNAS_RESULTADO).to_excel(
                writer, sheet_name="Fallidas", index=False)
            df_descartes.to_excel(writer, sheet_name="Descartadas", index=False)
        parcial.replace(ruta)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise

    print(Fore.GREEN + f"\n  📤 Informe: {ruta}")
    return ruta


# ── Orquestación ─────────────────────────────────────────────────────────────

def main() -> None:
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Ampliación individual de actividades vencidas")
    print(Fore.WHITE + "  Amplía, solo al estudiante indicado y solo en el curso indicado,")
    print(Fore.WHITE + "  los quizzes que ya estén vencidos a la fecha de hoy.")

    # El modo se elige antes de nada: en simulación se envuelve el cliente
    # del motor para que ningún POST/PUT llegue a Canvas.
    motor.preguntar_modo()
    simulacion = motor.MODO_SIMULACION
    client = motor.client if simulacion else CanvasClient()

    try:
        df_terms = cargar_terms()
    except (FileNotFoundError, ValueError) as e:
        print(Fore.RED + f"\n❌ No se pudo leer el archivo de periodos:\n{e}")
        sys.exit(1)

    # ── Fase 1 ────────────────────────────────────────────────────────────
    archivo_entrada = _resolver_archivo_entrada()
    titulo(f"📖 Leyendo {archivo_entrada.name}")
    if not archivo_entrada.is_file():
        print(Fore.RED + f"\n❌ No se encontró {archivo_entrada}")
        print(Fore.YELLOW + "   Indica otro archivo con:  python 00_ampliacion_por_sis.py <ruta.xlsx>")
        sys.exit(1)

    try:
        filas, descartes = leer_entrada(archivo_entrada, df_terms)
    except (ValueError, OSError) as e:
        print(Fore.RED + f"\n❌ No se pudo leer el archivo: {e}")
        sys.exit(1)

    resumir_entrada(filas, descartes)
    if not filas:
        print(Fore.RED + "\n❌ No quedó ninguna fila válida que procesar.")
        return

    # Se pregunta antes de tocar Canvas: filtrar aquí ahorra las llamadas de
    # los periodos que no se van a procesar.
    filas = filtrar_por_periodo(filas)
    if not filas:
        print(Fore.RED + "\n❌ No quedó ninguna fila tras filtrar por periodo.")
        return

    if not confirmar("\n¿Continuar y consultar estas filas en Canvas?"):
        print(Fore.YELLOW + "Cancelado.")
        return

    # ── Fase 2 ────────────────────────────────────────────────────────────
    titulo("🔎 Resolviendo estudiantes y cursos en Canvas")
    cache_estudiantes, cache_cursos = _precargar(client, filas)

    # La verificacion de matricula es una llamada por fila. En serie, con 4.262
    # filas son ~14 minutos sin imprimir nada: indistinguible de un cuelgue. Se
    # reparte en el mismo pool que _precargar y se reporta el avance.
    objetivos: List[Objetivo] = []
    print(Fore.WHITE + f"  Verificando matricula de {len(filas)} fila(s) "
                       f"({HILOS} en paralelo)…")

    def _resolver(fila: Fila):
        return resolver_objetivo(client, fila, df_terms, cache_estudiantes, cache_cursos)

    with ThreadPoolExecutor(max_workers=HILOS) as pool:
        for hechas, (objetivo, descarte) in enumerate(pool.map(_resolver, filas), start=1):
            if descarte:
                descartes.append(descarte)
            else:
                objetivos.append(objetivo)
            if hechas % 100 == 0 or hechas == len(filas):
                print(Fore.WHITE + f"    {hechas}/{len(filas)} verificadas…",
                      end="\r", flush=True)
    print()

    print(Fore.WHITE + f"\n  {len(objetivos)} par(es) estudiante-curso válidos "
                       f"de {len(filas)} fila(s)")
    if not objetivos:
        print(Fore.RED + "\n❌ Ningún par se pudo resolver en Canvas.")
        generar_informe([], descartes, datetime.now(), datetime.now(), simulacion)
        return

    # ── Fase 3 ────────────────────────────────────────────────────────────
    titulo("🔴 Buscando actividades vencidas")
    ahora = datetime.now()
    con_vencidas: List[Objetivo] = []
    for numero, objetivo in enumerate(objetivos, start=1):
        etiqueta = f"{objetivo.estudiante.get('name', '')[:28]:<28} · {objetivo.nombre_curso[:28]}"
        print(Fore.WHITE + f"  [{numero:>3}/{len(objetivos)}] {etiqueta}…", end=" ", flush=True)
        try:
            objetivo.actividades = detectar_vencidas(objetivo, ahora)
        except CanvasAPIError as e:
            print(Fore.RED + "error")
            descartes.append(Descarte(objetivo.fila.id_sis, objetivo.fila.pidm,
                                      f"Error al leer actividades: {e}"))
            continue
        if objetivo.actividades:
            print(Fore.YELLOW + f"{len(objetivo.actividades)} vencida(s)")
            con_vencidas.append(objetivo)
        else:
            print(Fore.GREEN + "sin vencidas")

    if not con_vencidas:
        print(Fore.GREEN + "\n  ✅ Ningún estudiante tiene quizzes vencidos. No hay nada que ampliar.")
        generar_informe([], descartes, ahora, simulacion)
        return

    # ── Fecha de la ampliación ────────────────────────────────────────────
    titulo("📅 FECHA DE CIERRE DE LA AMPLIACIÓN")
    print(Fore.WHITE + "  Aplica a todas las actividades de la vista previa.")
    print(Fore.YELLOW + "  La apertura de cada actividad se conserva tal como está.")
    fin = solicitar_fecha_cierre()
    if not fin:
        print(Fore.RED + "\n❌ No se estableció la fecha. Cancelado.")
        return

    # ── Fase 4 ────────────────────────────────────────────────────────────
    mostrar_vista_previa(con_vencidas, fin)
    if descartes:
        print(Fore.YELLOW + f"\n  ⚠️  {len(descartes)} fila(s) quedaron fuera "
                            "(van en la hoja 'Descartadas' del informe)")

    aviso = ("🧪 Estás en SIMULACIÓN: no se hará ningún cambio real."
             if simulacion else
             "🚀 Estás en EJECUCIÓN REAL: esto modificará Canvas.")
    print(Fore.YELLOW + f"\n  {aviso}")
    if not confirmar("\n¿Confirmas aplicar estas ampliaciones?"):
        print(Fore.YELLOW + "Cancelado. No se hizo ningún cambio.")
        return

    # ── Fases 5 y 6 ───────────────────────────────────────────────────────
    resultados = aplicar(con_vencidas, fin)

    aplicadas = sum(1 for r in resultados if r["Resultado"] == "Aplicada")
    fallidas = len(resultados) - aplicadas
    intentos_ok = sum(1 for r in resultados if r["Intento_Extra"] == "Concedido")
    intentos_mal = sum(1 for r in resultados
                       if str(r["Intento_Extra"]).startswith("Falló"))
    titulo("📊 RESULTADO")
    print(Fore.GREEN + f"  ✅ Aplicadas: {aplicadas}")
    if fallidas:
        print(Fore.RED + f"  ❌ Fallidas:  {fallidas}")
    if intentos_ok:
        print(Fore.GREEN + f"  🎯 Intentos extra concedidos: {intentos_ok}")
    if intentos_mal:
        print(Fore.RED + f"  ⚠️  Intentos extra fallidos:   {intentos_mal}")
    if descartes:
        print(Fore.YELLOW + f"  ⚠️  Descartadas: {len(descartes)}")
    if simulacion:
        print(Fore.YELLOW + "\n  🧪 SIMULACIÓN: no se modificó nada en Canvas.")

    generar_informe(resultados, descartes, fin, simulacion)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario. "
                            "Lo ya aplicado en Canvas no se revierte.")

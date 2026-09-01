"""
Historial de acceso y calificaciones de un estudiante en Canvas LMS.

Busca un estudiante por SIS_ID/PIDM, permite elegir entre sus cursos
activos o su historial completo (filtrando por periodo, del más reciente al
más antiguo) y genera un .xlsx con estas pestañas:
  - Resumen: una fila por curso con periodo, última conexión, total de
    actividades, actividades sin entregar y calificación obtenida/máxima.
  - Comparativo_Periodos: una fila por periodo con el acumulado de cursos,
    actividades y calificación. Solo se crea si hay más de un periodo.
  - Historial_Acceso: páginas visitadas en los cursos elegidos, con fecha,
    hora e IP.
  - Actividades_Calificaciones: actividades con ponderación (las que
    aparecen en la página de Tareas/Assignments) con fecha de entrega,
    estado, puntaje obtenido y puntaje máximo.
  - Act_<periodo>: el mismo detalle de actividades separado por periodo,
    también solo cuando hay varios.

Ojo con el historial de acceso en periodos antiguos: Canvas purga los page
views pasado ~1 año, así que esa pestaña puede salir vacía aunque el
estudiante sí haya entrado. Las calificaciones no tienen esa limitación.
"""

import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

from colorama import Fore, Style, init
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd
from tqdm import tqdm

# parents[3] = raíz del proyecto (scripts/03_users/00_history_user está a 3 niveles).
# Redundante si canvas_toolkit está instalado con `pip install -e .`.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient, CanvasAPIError, ThreadSafeCache
from canvas_toolkit.io_utils import generate_timestamp, get_output_dir
from canvas_toolkit.terms import TermsFileNoEncontrado, buscar_por_term_id, cargar_terms

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
MAX_WORKERS = 3
OFFSET_COLOMBIA = timedelta(hours=5)
# Canvas purga los page views pasado cierto tiempo (varía por instancia; el
# valor documentado habitual ronda el año). Solo se usa para advertir al
# usuario cuando consulta periodos antiguos, no para recortar la consulta.
RETENCION_PAGE_VIEWS_DIAS = 365
DATE_COLUMNS = {
    "fecha_hora", "fecha_entrega", "ultima_conexion", "fecha_apertura", "fecha_cierre",
    "fecha_matricula", "fecha_apertura_ampliacion", "fecha_cierre_ampliacion",
}

COL_LABELS_RESUMEN = {
    "periodo": "Periodo",
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "fecha_matricula": "Fecha de matrícula",
    "ultima_conexion": "Última conexión",
    "total_actividades": "Total actividades",
    "actividades_sin_entregar": "Actividades sin entregar",
    "calificacion_total": "Calificación obtenida/máxima",
}

COL_LABELS_COMPARATIVO = {
    "periodo": "Periodo",
    "total_cursos": "Cursos",
    "total_actividades": "Total actividades",
    "actividades_sin_entregar": "Actividades sin entregar",
    "calificacion_total": "Calificación obtenida/máxima",
    "porcentaje_periodo": "% Logrado del periodo",
    "ultima_conexion": "Última conexión",
}

COL_LABELS_ACCESO = {
    "periodo": "Periodo",
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "pagina_visitada": "Página visitada",
    "actividad_nombre": "Nombre de la actividad",
    "fecha_hora": "Fecha y hora",
    "ip_remota": "IP",
    "dispositivo": "Dispositivo / Navegador",
    "url": "URL completa",
}

COL_LABELS_ACTIVIDADES = {
    "periodo": "Periodo",
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "actividad_id": "ID Actividad",
    "actividad_nombre": "Nombre actividad",
    "fecha_apertura": "Fecha de apertura (curso)",
    "fecha_cierre": "Fecha de cierre (curso)",
    "fecha_apertura_ampliacion": "Fecha de apertura (ampliación)",
    "fecha_cierre_ampliacion": "Fecha de cierre (ampliación)",
    "fecha_entrega": "Fecha de entrega",
    "estado": "Estado",
    "puntaje_obtenido": "Puntaje obtenido",
    "puntaje_maximo": "Puntaje máximo",
    "porcentaje": "% Logrado",
    "comentarios": "Comentarios (autor)",
}


# Controlador de Canvas (campo "controller" de cada page view) -> patrón
# para extraer el ID del recurso desde la URL visitada.
RESOURCE_PATTERNS = {
    "assignments": re.compile(r"/assignments/(\d+)"),
    "quizzes": re.compile(r"/quizzes/(\d+)"),
    "discussion_topics": re.compile(r"/discussion_topics/(\d+)"),
}

# Actividades administrativas que no son evaluación real del estudiante;
# se excluyen de todas las pestañas del informe (Resumen incluido).
ACTIVIDADES_EXCLUIDAS = {"validación de módulo", "creación de preguntas"}

# Traducción del workflow_state de la submission (Canvas) a un estado claro
# en español. "submitted" es justamente "entregó, pero aún no lo califican".
ESTADO_LABELS = {
    "unsubmitted": "Sin entregar",
    "submitted": "Entregada (en proceso de calificación)",
    "pending_review": "Pendiente de revisión",
    "graded": "Calificada",
    "excused": "Eximida",
}


def es_actividad_excluida(nombre: Optional[str]) -> bool:
    return (nombre or "").strip().lower() in ACTIVIDADES_EXCLUIDAS


def traducir_estado(workflow_state: str) -> str:
    return ESTADO_LABELS.get(workflow_state, workflow_state)


def consolidar_comentarios(comentarios: Optional[List[Dict]]) -> str:
    """Junta los comentarios de una submission en un solo texto, indicando
    quién escribió cada uno (docente o estudiante)."""
    partes = []
    for c in comentarios or []:
        autor = c.get("author_name") or "Desconocido"
        texto = (c.get("comment") or "").strip()
        if texto:
            partes.append(f"{autor}: {texto}")
    return " | ".join(partes)


def resolver_dispositivo(pv: Dict) -> str:
    """Identifica si el acceso fue desde la app oficial de Canvas o desde un
    navegador, usando app_name (app móvil) o, en su defecto, el user_agent."""
    app_name = pv.get("app_name")
    if app_name:
        return app_name

    ua = pv.get("user_agent") or ""
    if not ua:
        return ""

    so = ("Android" if "Android" in ua else
          "iOS" if ("iPhone" in ua or "iPad" in ua) else
          "Windows" if "Windows" in ua else
          "Mac" if "Macintosh" in ua else
          "Linux" if "Linux" in ua else "")
    navegador = ("Edge" if "Edg/" in ua else
                 "Chrome" if "Chrome/" in ua else
                 "Firefox" if "Firefox/" in ua else
                 "Safari" if "Safari/" in ua else "")

    partes = [p for p in (navegador, so) if p]
    return " / ".join(partes) if partes else "Navegador web"


def resolver_fechas_generales(act: Dict) -> Dict[str, Optional[str]]:
    """Fecha de apertura (unlock_at) y cierre (lock_at/due_at) GENERALES de
    la actividad dentro del curso (fechas "base", sin overrides), tal como
    se ven en la página de Tareas para la mayoría de estudiantes."""
    for date_obj in act.get("all_dates") or []:
        if date_obj.get("base"):
            return {
                "unlock_at": date_obj.get("unlock_at"),
                "due_at": date_obj.get("due_at"),
                "lock_at": date_obj.get("lock_at"),
            }

    return {
        "unlock_at": act.get("unlock_at"),
        "due_at": act.get("due_at"),
        "lock_at": act.get("lock_at"),
    }


def resolver_fechas_override(override: Optional[Dict]) -> Optional[Dict[str, Optional[str]]]:
    """Fechas de la ampliación/override puntual de un estudiante, a partir
    del override traído desde el endpoint canónico
    (/assignments/{id}/overrides, ver `obtener_override_estudiante`)."""
    if override is None:
        return None
    return {
        "unlock_at": override.get("unlock_at"),
        "due_at": override.get("due_at"),
        "lock_at": override.get("lock_at"),
    }


def resolver_nombre_actividad(pv: Dict, lookup: Dict[tuple, str]) -> str:
    """Si la página visitada corresponde a una tarea/quiz/foro conocido,
    devuelve su nombre; si no, cadena vacía (ej: páginas de notas, archivos,
    o el panel del curso, que no son una actividad puntual)."""
    pattern = RESOURCE_PATTERNS.get(pv.get("controller"))
    if not pattern:
        return ""
    match = pattern.search(pv.get("url") or "")
    if not match:
        return ""
    return lookup.get((pv["controller"], int(match.group(1))), "")


def extraer_nombre_curso(nombre_completo: str) -> str:
    """Los nombres de curso en Canvas vienen como 'Bloque/Materia-[Grupo]'; nos
    interesa solo lo que sigue después del último '/'."""
    if "/" in nombre_completo:
        return nombre_completo.rsplit("/", 1)[-1].strip()
    return nombre_completo


def _a_fecha_local(iso_str: Optional[str]) -> Optional[datetime]:
    """Convierte un timestamp ISO en UTC (formato Canvas) a datetime naive en hora de Colombia."""
    if not iso_str:
        return None
    dt_utc = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return (dt_utc - OFFSET_COLOMBIA).replace(tzinfo=None)


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + "=" * 60)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + "=" * 60)


class HistorialUsuarioManager:
    def __init__(self):
        if not config.validate():
            sys.exit(1)
        self.client = CanvasClient()
        # Actividades y foros no dependen del estudiante: si en la misma
        # sesión se consultan varios estudiantes de los mismos cursos, se
        # reutilizan en vez de volver a pedirlos a la API.
        self._cache_actividades = ThreadSafeCache()
        self._cache_foros = ThreadSafeCache()
        self._cache_overrides_actividad = ThreadSafeCache()
        # Catálogo de periodos (terms_power_bi.csv). Es opcional: solo aporta
        # las fechas de clases para proponer el rango del periodo. Se carga
        # una vez por sesión y se degrada a None si el archivo no está.
        self._df_terms: Optional[pd.DataFrame] = None
        self._terms_cargado = False

    def catalogo_periodos(self) -> Optional[pd.DataFrame]:
        if not self._terms_cargado:
            self._terms_cargado = True
            try:
                self._df_terms = cargar_terms()
            except (TermsFileNoEncontrado, ValueError) as e:
                # Sin el CSV el informe funciona igual; solo se pierde el
                # rango de fechas sugerido por periodo.
                print(Fore.YELLOW + f"⚠️  No se pudo leer el catálogo de periodos: {e}")
                self._df_terms = None
        return self._df_terms

    # ── Búsqueda de estudiante ───────────────────────────────────────────

    def buscar_estudiante_por_sis_id(self, sis_id: str) -> Optional[Dict]:
        """Lookup exacto users/sis_user_id:{id}. (search_term solo devolvía
        la primera página: con >10 coincidencias el estudiante podía no
        aparecer y reportarse como 'no encontrado' falso.)"""
        return self.client.get_by_sis_user_id(sis_id)

    # ── Cursos activos ───────────────────────────────────────────────────

    def obtener_cursos(self, student_id: int, solo_activos: bool = True) -> List[Dict]:
        params: Dict = {"include": ["term"], "per_page": 100}
        if solo_activos:
            params["enrollment_state"] = "active"
        label = "activos" if solo_activos else "históricos"
        cursos = list(self.client.paginate(
            f"users/{student_id}/courses",
            params=params,
            operation=f"Cursos {label} del usuario {student_id}",
        ))
        fechas_matricula = self._obtener_fechas_matricula(student_id, solo_activos)
        df_terms = self.catalogo_periodos()
        for curso in cursos:
            term = curso.get("term") or {}
            curso["term_id"] = term.get("id")
            curso["term_name"] = term.get("name") or "Sin término"
            curso["name"] = extraer_nombre_curso(curso["name"])
            curso["fecha_matricula"] = fechas_matricula.get(curso["id"])
            # start_at/end_at del término vienen en el propio curso; el CSV es
            # más fiable (fechas de clases reales), así que tiene prioridad.
            curso["term_inicio"] = _a_fecha_local(term.get("start_at"))
            curso["term_fin"] = _a_fecha_local(term.get("end_at"))
            if df_terms is not None and curso["term_id"] is not None:
                periodo = buscar_por_term_id(curso["term_id"], df_terms)
                if periodo is not None:
                    curso["term_name"] = periodo.ingreso
                    curso["term_inicio"] = periodo.inicio_clases.to_pydatetime()
                    curso["term_fin"] = periodo.fin_clases.to_pydatetime()
        return cursos

    def _obtener_fechas_matricula(self, student_id: int, solo_activos: bool = True) -> Dict[int, datetime]:
        """El endpoint users/:id/courses no expone la fecha de matrícula
        (su include[] no admite "enrollments"); hay que pedirla aparte vía
        /enrollments, que es lo que Canvas muestra como "Creado" en la
        página de People de cada curso. Si el estudiante quedó matriculado
        más de una vez en el mismo curso, se toma la matrícula más antigua."""
        params: Dict = {"per_page": 100}
        if solo_activos:
            params["state[]"] = ["active"]
        matriculas = self.client.paginate(
            f"users/{student_id}/enrollments",
            params=params,
            operation=f"Matrículas del usuario {student_id}",
        )
        fechas: Dict[int, datetime] = {}
        for matricula in matriculas:
            course_id = matricula.get("course_id")
            creado = _a_fecha_local(matricula.get("created_at"))
            if course_id is None or creado is None:
                continue
            if course_id not in fechas or creado < fechas[course_id]:
                fechas[course_id] = creado
        return fechas

    # ── Historial de páginas (page views) ───────────────────────────────

    def obtener_page_views(self, student_id: int, start_time: datetime, end_time: datetime) -> List[Dict]:
        crudos_iter = self.client.paginate(
            f"users/{student_id}/page_views",
            params={
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "per_page": 100,
            },
            operation=f"Page views del usuario {student_id} "
                      f"({start_time.date()} a {end_time.date()})",
        )

        # Canvas pagina page_views por bookmark y a veces repite registros
        # en el borde entre páginas: deduplicamos por el id único del evento.
        vistos = set()
        unicos = []
        barra = tqdm(crudos_iter, desc="  Page views", unit=" registro", colour="cyan")
        for pv in barra:
            pv_id = pv.get("id")
            if pv_id in vistos:
                continue
            vistos.add(pv_id)
            unicos.append(pv)
        barra.close()
        return unicos

    @staticmethod
    def filtrar_page_views_por_cursos(page_views: List[Dict], curso_por_id: Dict[int, Dict],
                                       lookup_actividades: Dict[tuple, str]) -> List[Dict]:
        filas = []
        for pv in page_views:
            if pv.get("context_type") != "Course":
                continue

            links = pv.get("links") or {}
            if links.get("real_user"):
                # Un administrador estaba actuando como el estudiante
                # ("Act as User"): no es actividad real del estudiante.
                continue

            curso_id = links.get("context")
            curso = curso_por_id.get(curso_id)
            if not curso:
                continue

            accion = pv.get("action")
            pagina_visitada = f"{pv.get('controller')}/{accion}" if accion else str(pv.get("controller"))

            filas.append({
                "periodo": curso.get("term_name", ""),
                "curso_id": curso_id,
                "curso_nombre": curso["name"],
                "curso_sis_id": curso.get("sis_course_id") or "",
                "pagina_visitada": pagina_visitada,
                "actividad_nombre": resolver_nombre_actividad(pv, lookup_actividades),
                "fecha_hora": _a_fecha_local(pv.get("created_at")),
                "ip_remota": pv.get("remote_ip") or "",
                "dispositivo": resolver_dispositivo(pv),
                "url": pv.get("url"),
            })

        filas.sort(key=lambda r: r["fecha_hora"] or datetime.min, reverse=True)
        return filas

    # ── Actividades, foros y calificaciones ──────────────────────────────

    def obtener_actividades_curso(self, course_id: int) -> List[Dict]:
        if course_id in self._cache_actividades:
            return self._cache_actividades.get(course_id)
        actividades = list(self.client.paginate(
            f"courses/{course_id}/assignments",
            params={"per_page": 100, "include": ["overrides", "all_dates"]},
            operation=f"Actividades del curso {course_id}",
        ))
        self._cache_actividades.set(course_id, actividades)
        return actividades

    def obtener_overrides_actividad(self, course_id: int, assignment_id: int) -> List[Dict]:
        """Consulta el endpoint canónico de overrides de una actividad
        (/courses/:id/assignments/:id/overrides). A diferencia del
        include[]=overrides de /assignments, este endpoint siempre refleja
        el estado real en Canvas, incluyendo overrides de estudiante
        individual creados después de que se cacheó la lista de actividades."""
        cache_key = (course_id, assignment_id)
        if cache_key in self._cache_overrides_actividad:
            return self._cache_overrides_actividad.get(cache_key)
        overrides = list(self.client.paginate(
            f"courses/{course_id}/assignments/{assignment_id}/overrides",
            params={"per_page": 100},
            operation=f"Overrides de la actividad {assignment_id} (curso {course_id})",
        ))
        self._cache_overrides_actividad.set(cache_key, overrides)
        return overrides

    def obtener_override_estudiante(self, course_id: int, assignment_id: int, student_id: int) -> Optional[Dict]:
        for override in self.obtener_overrides_actividad(course_id, assignment_id):
            if student_id in (override.get("student_ids") or []):
                return override
        return None

    def obtener_foros_curso(self, course_id: int) -> List[Dict]:
        if course_id in self._cache_foros:
            return self._cache_foros.get(course_id)
        foros = list(self.client.paginate(
            f"courses/{course_id}/discussion_topics",
            params={"per_page": 100},
            operation=f"Foros del curso {course_id}",
        ))
        self._cache_foros.set(course_id, foros)
        return foros

    def obtener_submissions_estudiante(self, course_id: int, student_id: int) -> Dict[int, Dict]:
        submissions = self.client.paginate(
            f"courses/{course_id}/students/submissions",
            params={"student_ids[]": student_id, "include[]": ["submission_comments"], "per_page": 100},
            operation=f"Submissions usuario {student_id} en curso {course_id}",
        )
        return {s["assignment_id"]: s for s in submissions}

    def preparar_curso(self, curso: Dict, student_id: int) -> Dict:
        """Trae actividades + foros + submissions de UN curso (una sola vez) y
        devuelve tanto las filas de calificaciones como el lookup de nombres
        de actividad, que luego se reutiliza para el historial de acceso."""
        course_id = curso["id"]
        actividades = [a for a in self.obtener_actividades_curso(course_id)
                       if not es_actividad_excluida(a.get("name"))]
        foros = self.obtener_foros_curso(course_id)
        submissions_map = self.obtener_submissions_estudiante(course_id, student_id)

        lookup: Dict[tuple, str] = {}
        for act in actividades:
            lookup[("assignments", act["id"])] = act.get("name", "")
            if act.get("quiz_id"):
                lookup[("quizzes", act["quiz_id"])] = act.get("name", "")
        for foro in foros:
            lookup[("discussion_topics", foro["id"])] = foro.get("title", "")

        # Solo actividades con ponderación (puntaje máximo > 0): así esta
        # pestaña queda limitada a lo que realmente aparece en la página de
        # Tareas/Assignments con peso en la nota, sin foros sin calificar.
        filas_actividades = []
        for act in actividades:
            puntos_max = act.get("points_possible") or 0
            if puntos_max <= 0:
                continue

            sub = submissions_map.get(act["id"], {})
            score = sub.get("score")
            porcentaje = round((score / puntos_max) * 100, 1) if score is not None else None
            fechas_generales = resolver_fechas_generales(act)

            # Se consulta siempre el endpoint canónico de overrides (no el
            # campo "overrides" embebido en /assignments, que puede venir
            # incompleto y es justamente la causa de que una ampliación no
            # se reflejara en el reporte).
            override = self.obtener_override_estudiante(course_id, act["id"], student_id)
            fechas_override = resolver_fechas_override(override)

            filas_actividades.append({
                "periodo": curso.get("term_name", ""),
                "curso_id": course_id,
                "curso_nombre": curso["name"],
                "curso_sis_id": curso.get("sis_course_id") or "",
                "actividad_id": act["id"],
                "actividad_nombre": act.get("name"),
                "fecha_apertura": _a_fecha_local(fechas_generales["unlock_at"]),
                "fecha_cierre": _a_fecha_local(fechas_generales["lock_at"] or fechas_generales["due_at"]),
                "fecha_apertura_ampliacion": _a_fecha_local(fechas_override["unlock_at"]) if fechas_override else None,
                "fecha_cierre_ampliacion": (
                    _a_fecha_local(fechas_override["lock_at"] or fechas_override["due_at"])
                    if fechas_override else None
                ),
                "fecha_entrega": _a_fecha_local(sub.get("submitted_at")),
                "estado": traducir_estado(sub.get("workflow_state", "unsubmitted")),
                "puntaje_obtenido": score,
                "puntaje_maximo": puntos_max,
                "porcentaje": porcentaje,
                "comentarios": consolidar_comentarios(sub.get("submission_comments")),
            })

        return {"lookup": lookup, "filas_actividades": filas_actividades}

    def procesar_cursos_paralelo(self, cursos: List[Dict], student_id: int) -> Dict:
        lookup_global: Dict[tuple, str] = {}
        filas_actividades: List[Dict] = []
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futuros = {
                executor.submit(self.preparar_curso, curso, student_id): curso
                for curso in cursos
            }
            barra = tqdm(as_completed(futuros), total=len(futuros), desc="  Cursos", unit=" curso", colour="green")
            for futuro in barra:
                curso = futuros[futuro]
                try:
                    resultado = futuro.result()
                    lookup_global.update(resultado["lookup"])
                    filas_actividades.extend(resultado["filas_actividades"])
                    tqdm.write(Fore.GREEN + f"  ✅ {curso['name']} — actividades procesadas")
                except Exception as e:
                    tqdm.write(Fore.RED + f"  ❌ {curso['name']}: error procesando actividades — {e}")
            barra.close()
        return {"lookup": lookup_global, "filas_actividades": filas_actividades}


# ── Selección interactiva de cursos ─────────────────────────────────────

def preguntar_alcance_cursos() -> bool:
    """Pregunta si se quieren cursos activos o el historial completo.
    Devuelve True (solo activos) o False (todos)."""
    print("\n📚 ¿Qué cursos deseas incluir en el reporte?")
    print("  1. Solo cursos activos (matrícula actual)")
    print("  2. Historial completo (todos los períodos)")
    while True:
        opcion = input("Selecciona (1/2): ").strip()
        if opcion == "1":
            return True
        if opcion == "2":
            return False
        print(Fore.RED + "❌ Opción inválida.")


def _clave_orden_periodo(cursos_periodo: List[Dict]) -> tuple:
    """Ordena periodos del más reciente al más antiguo.

    Se prefiere la fecha de inicio del término (del CSV o de Canvas). Cuando
    falta, se cae al código numérico del nombre ('202680-K1' -> 202680), que
    ya es cronológico; y si tampoco hay, al nombre. La tupla lleva primero un
    rango para que los periodos sin fecha no se mezclen con los fechados."""
    nombre = cursos_periodo[0].get("term_name") or ""
    inicio = next((c["term_inicio"] for c in cursos_periodo if c.get("term_inicio")), None)
    if inicio:
        return (0, -inicio.timestamp(), nombre)

    match = re.search(r"\d{6}", nombre)
    if match:
        return (1, -int(match.group()), nombre)
    return (2, 0, nombre)


def agrupar_por_periodo(cursos: List[Dict]) -> List[tuple]:
    """[(nombre_periodo, [cursos])] del periodo más reciente al más antiguo."""
    cursos_por_termino = defaultdict(list)
    for curso in cursos:
        cursos_por_termino[curso["term_name"]].append(curso)

    grupos = list(cursos_por_termino.items())
    grupos.sort(key=lambda item: _clave_orden_periodo(item[1]))
    return grupos


def seleccionar_periodos(cursos: List[Dict]) -> List[Dict]:
    """Con historial completo, permite acotar a uno o varios periodos antes de
    listar los cursos: un estudiante antiguo puede tener decenas de cursos
    repartidos en años, y listarlos todos de golpe es inmanejable."""
    grupos = agrupar_por_periodo(cursos)
    if len(grupos) <= 1:
        return cursos

    print(f"\n📅 PERIODOS CON MATRÍCULA ({len(grupos)}):")
    print("=" * 60)
    for idx, (periodo, cursos_periodo) in enumerate(grupos, start=1):
        inicio = next((c["term_inicio"] for c in cursos_periodo if c.get("term_inicio")), None)
        rango = f"  (desde {inicio.date()})" if inicio else ""
        print(f"{idx}. {periodo} — {len(cursos_periodo)} curso(s){rango}")

    print("\nIngrese el número del periodo, varios separados por comas, o 'todos':")
    seleccion = input("Periodo(s): ").strip()

    if seleccion.lower() in ("todos", "todas", "all", ""):
        return cursos

    seleccionados: List[Dict] = []
    try:
        for i in [int(x.strip()) for x in seleccion.split(",")]:
            if 1 <= i <= len(grupos):
                seleccionados.extend(grupos[i - 1][1])
            else:
                print(Fore.YELLOW + f"⚠️  Índice {i} fuera de rango, ignorado.")
    except ValueError:
        print(Fore.RED + "❌ Formato inválido, se usan todos los periodos.")
        return cursos

    return seleccionados


def seleccionar_cursos(cursos: List[Dict], solo_activos: bool = True) -> List[Dict]:
    grupos = agrupar_por_periodo(cursos)

    encabezado = "CURSOS ACTIVOS" if solo_activos else "CURSOS EN EL HISTORIAL"
    print(f"\n📚 {encabezado} ({len(cursos)}):")
    print("=" * 60)
    idx = 1
    cursos_numerados = []
    for termino, cursos_periodo in grupos:
        print(f"\n📅 {termino}")
        print("-" * 60)
        for curso in cursos_periodo:
            print(f"{idx}. {curso['name']}  (ID: {curso['id']})")
            cursos_numerados.append(curso)
            idx += 1

    print("\nIngrese el número del curso, varios separados por comas, o 'todas':")
    seleccion = input("Curso(s): ").strip()

    if seleccion.lower() in ("todas", "all"):
        return cursos_numerados

    seleccionados = []
    try:
        for i in [int(x.strip()) for x in seleccion.split(",")]:
            if 1 <= i <= len(cursos_numerados):
                seleccionados.append(cursos_numerados[i - 1])
            else:
                print(Fore.YELLOW + f"⚠️  Índice {i} fuera de rango, ignorado.")
    except ValueError:
        print(Fore.RED + "❌ Formato inválido.")
        return []

    return seleccionados


def _parsear_fecha_rango(texto: str, es_inicio: bool) -> datetime:
    """Convierte una fecha DD/MM/YYYY (hora de Colombia) al instante UTC
    correspondiente: 00:00:00 si es el límite de inicio, 23:59:59 si es fin."""
    fecha = datetime.strptime(texto.strip(), "%d/%m/%Y")
    if es_inicio:
        fecha = fecha.replace(hour=0, minute=0, second=0)
    else:
        fecha = fecha.replace(hour=23, minute=59, second=59)
    return (fecha + OFFSET_COLOMBIA).replace(tzinfo=timezone.utc)


def _pedir_rango_manual() -> tuple[datetime, datetime]:
    while True:
        try:
            inicio = _parsear_fecha_rango(input("Fecha de inicio (DD/MM/YYYY): "), es_inicio=True)
            fin = _parsear_fecha_rango(input("Fecha de fin (DD/MM/YYYY): "), es_inicio=False)
        except ValueError:
            print(Fore.RED + "❌ Formato inválido. Use DD/MM/YYYY.")
            continue
        if fin < inicio:
            print(Fore.RED + "❌ La fecha de fin no puede ser anterior a la de inicio.")
            continue
        return inicio, fin


def _rango_de_cursos(cursos: List[Dict]) -> Optional[tuple[datetime, datetime]]:
    """Rango que cubre los periodos de los cursos elegidos: del inicio de
    clases más antiguo al fin de clases más reciente (+1 día, para incluir
    las entregas del último día). Devuelve None si ningún curso tiene fechas
    de término conocidas."""
    inicios = [c["term_inicio"] for c in cursos if c.get("term_inicio")]
    fines = [c["term_fin"] for c in cursos if c.get("term_fin")]
    if not inicios or not fines:
        return None

    inicio = (min(inicios) + OFFSET_COLOMBIA).replace(tzinfo=timezone.utc)
    fin = (max(fines) + timedelta(days=1) + OFFSET_COLOMBIA).replace(tzinfo=timezone.utc)
    # Pedir page views del futuro no aporta nada y confunde el encabezado.
    ahora = datetime.now(timezone.utc)
    return inicio, min(fin, ahora)


def advertir_retencion_page_views(inicio: datetime) -> None:
    """Canvas conserva los page views por tiempo limitado (del orden de un
    año, según la instancia). Para periodos viejos la pestaña de acceso puede
    salir vacía aunque el estudiante sí haya entrado: conviene decirlo antes
    de que el usuario lo interprete como inactividad del estudiante."""
    dias_atras = (datetime.now(timezone.utc) - inicio).days
    if dias_atras > RETENCION_PAGE_VIEWS_DIAS:
        print(Fore.YELLOW +
              f"\n⚠️  El rango empieza hace {dias_atras} días. Canvas solo conserva el "
              f"historial de páginas visitadas por ~{RETENCION_PAGE_VIEWS_DIAS} días,\n"
              "    así que la pestaña 'Historial_Acceso' puede salir vacía o incompleta "
              "para las fechas más antiguas.\n"
              "    Las actividades y calificaciones NO se ven afectadas: se reportan completas.")


def preguntar_rango_fechas(cursos: List[Dict]) -> tuple[datetime, datetime]:
    rango_periodo = _rango_de_cursos(cursos)

    print("\n¿Historial de acceso de qué rango deseas consultar?")
    if rango_periodo:
        ini, fin = rango_periodo
        print(f"  1. Todo el periodo de los cursos elegidos "
              f"({ini.date()} a {fin.date()})")
    else:
        print(Fore.YELLOW + "  1. (No disponible: no se conocen las fechas de los periodos)")
    print("  2. Últimos 30 días")
    print("  3. Últimos 60 días")
    print("  4. Otro número de días hacia atrás")
    print("  5. Rango de fechas específico (inicio y fin)")
    opcion = input("Seleccione (1/2/3/4/5): ").strip()

    ahora = datetime.now(timezone.utc)

    if opcion == "1":
        if rango_periodo:
            return rango_periodo
        print(Fore.YELLOW + "⚠️  Sin fechas de periodo disponibles; se usan los últimos 30 días.")
        return ahora - timedelta(days=30), ahora
    if opcion == "2":
        return ahora - timedelta(days=30), ahora
    if opcion == "3":
        return ahora - timedelta(days=60), ahora
    if opcion == "5":
        return _pedir_rango_manual()

    while True:
        try:
            dias = int(input("¿Cuántos días hacia atrás?: ").strip())
            return ahora - timedelta(days=dias), ahora
        except ValueError:
            print(Fore.RED + "❌ Ingrese un número válido.")


# ── Resumen por curso ────────────────────────────────────────────────────

def _fmt_num(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:.1f}"


def construir_resumen(cursos: List[Dict], filas_acceso: List[Dict], filas_actividades: List[Dict]) -> List[Dict]:
    resumen = []
    # Se recorre en el mismo orden cronológico del menú (periodo más reciente
    # primero) para que el Resumen del .xlsx se lea igual que en pantalla.
    cursos = [c for _, grupo in agrupar_por_periodo(cursos) for c in grupo]
    for curso in cursos:
        course_id = curso["id"]
        visitas_curso = [f for f in filas_acceso if f["curso_id"] == course_id]
        actividades_curso = [f for f in filas_actividades if f["curso_id"] == course_id]

        ultima_conexion = max(
            (f["fecha_hora"] for f in visitas_curso if f["fecha_hora"]), default=None
        )
        sin_entregar = sum(1 for a in actividades_curso if a["estado"] == ESTADO_LABELS["unsubmitted"])

        # "Calificación obtenida/máxima": suma de puntos obtenidos (las
        # actividades sin entregar cuentan como 0) sobre el total posible.
        total_obtenido = sum(a["puntaje_obtenido"] or 0 for a in actividades_curso)
        total_maximo = sum(a["puntaje_maximo"] or 0 for a in actividades_curso)
        calificacion_total = f"{_fmt_num(total_obtenido)}/{_fmt_num(total_maximo)}"

        resumen.append({
            "periodo": curso.get("term_name", ""),
            "curso_id": course_id,
            "curso_nombre": curso["name"],
            "curso_sis_id": curso.get("sis_course_id") or "",
            "fecha_matricula": curso.get("fecha_matricula"),
            "ultima_conexion": ultima_conexion,
            "total_actividades": len(actividades_curso),
            "actividades_sin_entregar": sin_entregar,
            "calificacion_total": calificacion_total,
        })
    return resumen


# ── Exportación a Excel ──────────────────────────────────────────────────

def _estilizar_hoja(ws, df: pd.DataFrame, labels: Dict[str, str]) -> None:
    hdr_font = Font(bold=True, color="FFFFFF", size=10)
    hdr_fill = PatternFill("solid", fgColor="1F4E79")
    hdr_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    headers = [labels.get(c, c) for c in df.columns]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = hdr_align
    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "A2"

    for row in df.itertuples(index=False):
        ws.append(list(row))

    date_col_indices = [i for i, c in enumerate(df.columns, start=1) if c in DATE_COLUMNS]

    for col_idx, col_name in enumerate(df.columns, start=1):
        max_len = len(labels.get(col_name, col_name))
        for row_idx in range(2, ws.max_row + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if col_idx in date_col_indices and cell.value is not None:
                cell.number_format = "DD/MM/YYYY HH:MM"
            v = cell.value
            if v:
                max_len = max(max_len, len(str(v)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 3, 50)

    ws.auto_filter.ref = ws.dimensions


def _nombre_hoja(base: str, periodo: str, usados: set) -> str:
    """Nombre de pestaña válido para Excel: máx. 31 caracteres, sin los
    caracteres prohibidos y sin repetirse dentro del libro."""
    limpio = re.sub(r"[\\/*?:\[\]]", "-", periodo).strip() or "Sin periodo"
    nombre = f"{base}_{limpio}"[:31]
    if nombre not in usados:
        usados.add(nombre)
        return nombre
    for i in range(2, 100):
        sufijo = f"~{i}"
        candidato = f"{nombre[:31 - len(sufijo)]}{sufijo}"
        if candidato not in usados:
            usados.add(candidato)
            return candidato
    raise ValueError(f"No se pudo generar un nombre de hoja único para '{periodo}'")


def construir_comparativo(resumen: List[Dict]) -> List[Dict]:
    """Una fila por periodo: cuántos cursos, cuántas actividades quedaron sin
    entregar y el acumulado de puntos, para ver la evolución periodo a
    periodo sin tener que sumar a mano en el Resumen."""
    por_periodo: Dict[str, List[Dict]] = defaultdict(list)
    for fila in resumen:
        por_periodo[fila.get("periodo") or "Sin periodo"].append(fila)

    comparativo = []
    for periodo, filas in por_periodo.items():
        obtenido = total = 0.0
        for f in filas:
            # calificacion_total viene ya formateada como "12/20".
            parte_obtenida, _, parte_maxima = (f["calificacion_total"] or "").partition("/")
            obtenido += float(parte_obtenida or 0)
            total += float(parte_maxima or 0)

        conexiones = [f["ultima_conexion"] for f in filas if f.get("ultima_conexion")]
        comparativo.append({
            "periodo": periodo,
            "total_cursos": len(filas),
            "total_actividades": sum(f["total_actividades"] for f in filas),
            "actividades_sin_entregar": sum(f["actividades_sin_entregar"] for f in filas),
            "calificacion_total": f"{_fmt_num(obtenido)}/{_fmt_num(total)}",
            "porcentaje_periodo": round(obtenido / total * 100, 1) if total else None,
            "ultima_conexion": max(conexiones) if conexiones else None,
        })
    return comparativo


def exportar_reporte(resumen: List[Dict], filas_acceso: List[Dict], filas_actividades: List[Dict],
                      sis_id: str) -> str:
    timestamp = generate_timestamp()
    nombre = f"historial_usuario_{sis_id}_{timestamp}.xlsx"
    ruta = get_output_dir(__file__) / nombre

    wb = Workbook()

    ws0 = wb.active
    ws0.title = "Resumen"
    df0 = pd.DataFrame(resumen, columns=list(COL_LABELS_RESUMEN.keys()))
    _estilizar_hoja(ws0, df0, COL_LABELS_RESUMEN)

    # Los periodos, en el orden en que ya vienen del Resumen (más reciente
    # primero); dict.fromkeys conserva ese orden y elimina repetidos.
    periodos = list(dict.fromkeys(f.get("periodo") or "Sin periodo" for f in resumen))

    if len(periodos) > 1:
        ws_comp = wb.create_sheet("Comparativo_Periodos")
        df_comp = pd.DataFrame(construir_comparativo(resumen),
                               columns=list(COL_LABELS_COMPARATIVO.keys()))
        _estilizar_hoja(ws_comp, df_comp, COL_LABELS_COMPARATIVO)

    ws1 = wb.create_sheet("Historial_Acceso")
    df1 = pd.DataFrame(filas_acceso, columns=list(COL_LABELS_ACCESO.keys()))
    _estilizar_hoja(ws1, df1, COL_LABELS_ACCESO)

    ws2 = wb.create_sheet("Actividades_Calificaciones")
    df2 = pd.DataFrame(filas_actividades, columns=list(COL_LABELS_ACTIVIDADES.keys()))
    _estilizar_hoja(ws2, df2, COL_LABELS_ACTIVIDADES)

    # Con un solo periodo las hojas por periodo serían una copia exacta de las
    # dos anteriores, así que solo se crean cuando hay varios.
    if len(periodos) > 1:
        usados = {ws.title for ws in wb.worksheets}
        for periodo in periodos:
            actividades_periodo = [f for f in filas_actividades
                                   if (f.get("periodo") or "Sin periodo") == periodo]
            if not actividades_periodo:
                continue
            ws_p = wb.create_sheet(_nombre_hoja("Act", periodo, usados))
            df_p = pd.DataFrame(actividades_periodo, columns=list(COL_LABELS_ACTIVIDADES.keys()))
            _estilizar_hoja(ws_p, df_p, COL_LABELS_ACTIVIDADES)

    wb.save(ruta)
    return str(ruta)


# ── Flujo principal ──────────────────────────────────────────────────────

def ejecutar_consulta(manager: HistorialUsuarioManager) -> bool:
    """Ejecuta una consulta completa para un estudiante. Devuelve False si el
    usuario decide cancelar a mitad de camino (no se llegó a exportar nada)."""
    inicio = time.time()

    sis_id = input("\n👤 SIS_ID o PIDM del estudiante: ").strip()
    if not sis_id:
        print(Fore.RED + "❌ Debe ingresar un valor.")
        return False

    estudiante = manager.buscar_estudiante_por_sis_id(sis_id)
    if not estudiante:
        print(Fore.RED + f"❌ No se encontró un usuario con SIS_ID/PIDM: {sis_id}")
        return False

    print(Fore.GREEN + f"\n✅ Estudiante encontrado: {estudiante['name']} (Canvas ID: {estudiante['id']})")

    solo_activos = preguntar_alcance_cursos()
    label_alcance = "activos" if solo_activos else "históricos"
    print(f"\n🔍 Obteniendo cursos {label_alcance}...")
    cursos = manager.obtener_cursos(estudiante["id"], solo_activos=solo_activos)
    if not cursos:
        print(Fore.RED + f"❌ No se encontraron cursos {label_alcance} para este estudiante.")
        return False

    if not solo_activos:
        cursos = seleccionar_periodos(cursos)
        if not cursos:
            print(Fore.RED + "❌ No se seleccionaron periodos válidos.")
            return False

    cursos_seleccionados = seleccionar_cursos(cursos, solo_activos=solo_activos)
    if not cursos_seleccionados:
        print(Fore.RED + "❌ No se seleccionaron cursos válidos.")
        return False

    inicio_rango, fin_rango = preguntar_rango_fechas(cursos_seleccionados)
    advertir_retencion_page_views(inicio_rango)
    curso_por_id = {c["id"]: c for c in cursos_seleccionados}

    titulo("📊 ACTIVIDADES Y CALIFICACIONES")
    resultado_cursos = manager.procesar_cursos_paralelo(cursos_seleccionados, estudiante["id"])
    filas_actividades = resultado_cursos["filas_actividades"]
    lookup_actividades = resultado_cursos["lookup"]
    print(Fore.GREEN + f"✅ {len(filas_actividades)} actividades procesadas en total.")

    titulo(f"📖 HISTORIAL DE ACCESO — {inicio_rango.date()} a {fin_rango.date()}")
    page_views = manager.obtener_page_views(estudiante["id"], inicio_rango, fin_rango)
    print(f"   {len(page_views)} registros totales obtenidos (todos los cursos).")

    filas_acceso = manager.filtrar_page_views_por_cursos(page_views, curso_por_id, lookup_actividades)
    print(Fore.GREEN + f"✅ {len(filas_acceso)} registros dentro de los cursos seleccionados.")

    resumen = construir_resumen(cursos_seleccionados, filas_acceso, filas_actividades)

    titulo("📤 EXPORTANDO INFORME")
    nombre_archivo = exportar_reporte(resumen, filas_acceso, filas_actividades, sis_id)
    print(Fore.GREEN + f"✅ Archivo generado: {nombre_archivo}")

    duracion = time.time() - inicio
    print(Fore.CYAN + f"⏱️  Tiempo total: {duracion:.1f}s")
    return True


def preguntar_continuar() -> bool:
    print(Fore.CYAN + "\n" + "-" * 60)
    print(Fore.WHITE + "  1. 🔁 Consultar otro estudiante")
    print(Fore.WHITE + "  2. 🚪 Salir")
    opcion = input(Fore.MAGENTA + "\nSelecciona (1/2): ").strip()
    return opcion == "1"


def main():
    manager = HistorialUsuarioManager()

    while True:
        titulo("🎓 HISTORIAL DE ACCESO Y CALIFICACIONES — CANVAS")
        try:
            ejecutar_consulta(manager)
        except CanvasAPIError as e:
            print(Fore.RED + f"\n❌ Error de la API de Canvas — la consulta no se completó: {e}")

        if not preguntar_continuar():
            print(Fore.GREEN + "\n👋 ¡Hasta luego!")
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
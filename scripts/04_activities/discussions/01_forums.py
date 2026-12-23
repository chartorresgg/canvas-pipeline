"""Audita y configura los foros de los cursos de las asignaturas del catálogo.

Los cursos se eligen por período y por asignatura, a partir del catálogo de
data/00_asignaturas/ (asignaturas_subgrupos.xlsx o, si no existe,
asignaturas_foros.csv). La lectura revisa en cada foro la publicación, la
rúbrica, la imagen institucional, la asociación a SUBGRUPOS y el SpeedGrader
filtrado por grupo.

Escribe en Canvas desde varias opciones del menú: asociar foros a SUBGRUPOS,
fijarlos, publicarlos o despublicarlos, activar la rúbrica y el SpeedGrader
por grupo. Al arrancar pregunta el modo: simulación (dry-run) o ejecución
real. Las ediciones que el token no puede hacer por sí solo, como las de
rúbrica, usan una matrícula temporal con el rol Operador
(canvas_toolkit/operador.py); la opción 9 limpia las que hayan quedado
pendientes.

Salida:
    Excel en data/04_activities/discussions/, con una fila por foro y una
    columna por cada verificación (opción 4 del menú).

Uso:
    python scripts/04_activities/discussions/01_forums.py

Configurable en el script: IMAGE_URL_TO_CHECK, la imagen institucional que
se busca en cada foro.
"""
import sys
import re
import threading
import requests
import pandas as pd
from colorama import Fore, Style, init
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional, Tuple
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from datetime import datetime
from pathlib import Path

# La consola de Windows usa cp1252: sin esto, el primer emoji del banner
# tumba el script en cuanto la salida se redirige a un archivo.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit.io_utils import find_project_root
from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import generate_timestamp
from canvas_toolkit.terms import PeriodoSeleccionado, cargar_terms
from canvas_toolkit.asignaturas import (
    AsignaturasNoEncontradas, cargar_asignaturas,
)
from canvas_toolkit.cli import (
    Seleccion, confirmar, preguntar_modo, seleccionar_cursos,
)
from canvas_toolkit.operador import (
    DiarioMatriculas, Matriculador, limpiar_matriculas_pendientes,
)

init(autoreset=True)

IMAGE_URL_TO_CHECK = "https://moodin.mipoli.co/imgmooact/forocolaborativo.jpg"

RAIZ = find_project_root(__file__)
OUTPUT_DIR = RAIZ / "data" / "04_activities" / "discussions"
CATALOGO = RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.xlsx"
CATALOGO_CSV = RAIZ / "data" / "00_asignaturas" / "asignaturas_foros.csv"
HOJA_ASIGNATURAS = "asignaturas_foros"

# Los foros que este proceso configura. La regla es por título exacto: son
# foros de plantilla institucional, iguales en todos los cursos, y basta una
# variación de redacción para que un foro NO deba tocarse. Un comodín tipo
# "todos los foros grupales" acertaría hoy pero elegiría mal el día que un
# curso tenga dos.
ACTIVIDADES_DESEADAS = (
    "Foro: Desarrollo del trabajo - Escenarios 3, 4 y 5",
    "Foro: Unidad 2 - Semana 3 y 4",
)

NOMBRE_CATEGORIA = "SUBGRUPOS"

HILOS_LECTURA = 6   # el pool HTTP de CanvasClient es de 20 conexiones

DIARIO_MATRICULAS = OUTPUT_DIR / "matriculas_pendientes.json"

# Las rúbricas son lo único que el token no puede tocar por su cuenta:
# read_rubrics y manage_rubrics están en false a nivel de cuenta y solo se
# abren con una matrícula ACTIVA de Operador en el curso (comprobado contra
# la API; una invitación sin aceptar no basta). Por eso la opción 7 abre y
# cierra una matrícula por curso, y las demás opciones no la necesitan.
MATRICULAR_OPERADOR = True


def _catalogo() -> Path:
    """El archivo de asignaturas a usar: el .xlsx con hojas, o el .csv suelto."""
    return CATALOGO if CATALOGO.is_file() else CATALOGO_CSV


def _hoja() -> Optional[str]:
    return HOJA_ASIGNATURAS if _catalogo().suffix.lower() == ".xlsx" else None

# ── Paleta de colores ────────────────────────────────────────────────────────
CLR = {
    "header_bg":   "1F4E79",
    "header_fg":   "FFFFFF",
    "row_even":    "EDF2F8",
    "true_bg":     "E2EFDA",
    "true_fg":     "375623",
    "false_bg":    "FCE4D6",
    "false_fg":    "843C0C",
    "summary_hdr": "2E75B6",
    "border":      "BDD7EE",
}

BOOL_COLS = {
    "published", "pinned", "has_rubric", "use_rubric_for_grading",
    "speedgrader_filter_by_group", "has_pdf", "has_imagen_institucional",
}

COL_ORDER = [
    "periodo", "course_id", "course_sis_id", "course_name", "discussion_title",
    "estado_configuracion", "group_category_name",
    "published", "pinned",
    "points_possible", "fecha_inicio", "fecha_fin",
    "has_rubric", "rubric_title", "use_rubric_for_grading",
    "speedgrader_filter_by_group",
    "has_pdf", "pdf_source", "pdf_references",
    "has_imagen_institucional",
    "group_category_id", "assignment_id", "rubric_association_id",
]

COL_LABELS = {
    "periodo":                     "Periodo",
    "course_sis_id":               "SIS del curso",
    "course_id":                   "ID Curso",
    "course_name":                 "Nombre del curso",
    "discussion_title":            "Título del foro",
    "estado_configuracion":        "Estado configuración",
    "group_category_name":         "Categoría de grupo",
    "published":                   "Publicado",
    "pinned":                      "Fijado",
    "points_possible":             "Puntos posibles",
    "fecha_inicio":                "Fecha inicio",
    "fecha_fin":                   "Fecha fin",
    "has_rubric":                  "Tiene rúbrica",
    "rubric_title":                "Título rúbrica",
    "use_rubric_for_grading":      "Rúbrica para calificar",
    "speedgrader_filter_by_group": "SpeedGrader por grupo",
    "has_pdf":                     "Tiene PDF",
    "pdf_source":                  "Fuente PDF",
    "pdf_references":              "Referencias PDF",
    "has_imagen_institucional":    "Imagen institucional",
    "group_category_id":           "ID Categoría Grupo",
    "assignment_id":               "ID Tarea",
    "rubric_association_id":       "ID Asociación Rúbrica",
}


class CanvasForumManager:
    def __init__(self, dry_run: bool = True):
        if not config.validate():
            sys.exit(1)

        self.client = CanvasClient()
        self.API_URL = config.CANVAS_API_URL.rstrip("/")
        self.dry_run = dry_run
        self.resultados: List[Dict] = []
        self.seleccion: Seleccion = []
        self.cursos: List[Tuple[PeriodoSeleccionado, Dict]] = []
        self.course_ids: List[int] = []
        self.df_terms = cargar_terms()
        # Se activa al primer 403 leyendo rúbricas, para no repetir la
        # llamada (y el error) en cada foro de cada curso. Con lock porque la
        # lectura va en hilos.
        self._rubric_read_forbidden = False
        self._rubric_lock = threading.Lock()

        self.actividades_deseadas = list(ACTIVIDADES_DESEADAS)

        yo = self.client.get("users/self", operation="Identificar al usuario del token")
        if not yo:
            print(Fore.RED + "❌ No se pudo identificar al usuario del token.")
            sys.exit(1)
        self.user_id = int(yo["id"])
        print(Fore.WHITE + f"  Usuario del token: {yo.get('name')} "
                           f"({yo.get('login_id')}) · id {self.user_id}")

        self.diario = DiarioMatriculas(
            DIARIO_MATRICULAS, avisar=lambda m: print(Fore.YELLOW + f"⚠️  {m}"))
        self.matriculador = Matriculador(self.client, self.user_id, self.diario,
                                         dry_run=dry_run, activo=MATRICULAR_OPERADOR)
        if self.diario.pendientes:
            print(Fore.YELLOW + f"\n  ⚠️  Hay {len(self.diario.pendientes)} matrícula(s) de "
                                "Operador sin retirar de una corrida anterior "
                                "(opción 9 del menú).")

    @property
    def modo(self) -> str:
        return "🧪 simulación" if self.dry_run else "🚀 ejecución real"

    def _periodo_de(self, course_id: int) -> str:
        for periodo, curso in self.cursos:
            if int(curso["id"]) == int(course_id):
                return periodo.etiqueta
        return ""

    def _sis_de(self, course_id: int) -> str:
        for _, curso in self.cursos:
            if int(curso["id"]) == int(course_id):
                return str(curso.get("sis_course_id") or "")
        return ""

    # ── Carga inicial ────────────────────────────────────────────────────────

    def load_course_data(self) -> bool:
        """Elige periodos y asignaturas, y resuelve los cursos en Canvas.

        Antes esto leía un Excel con IDs de curso escritos a mano, que había
        que rehacer en cada periodo y que ya no existía en el repo (el script
        moría aquí antes de mostrar el menú). Ahora los cursos se deducen del
        periodo y del catálogo de asignaturas, igual que en subgrupos.
        """
        try:
            asignaturas = cargar_asignaturas(
                _catalogo(), _hoja(),
                avisar=lambda m: print(Fore.YELLOW + f"⚠️  {m}"))
        except AsignaturasNoEncontradas as e:
            print(Fore.RED + f"\n❌ {e}")
            return False

        print(Fore.WHITE + f"  Asignaturas activas: {len(asignaturas)}")
        seleccion = seleccionar_cursos(self.client, self.df_terms, asignaturas,
                                       _catalogo().name)
        if not seleccion:
            return False

        self.seleccion = seleccion
        self.cursos = [(periodo, curso)
                       for periodo, cursos in seleccion for curso in cursos]
        self.course_ids = [int(c["id"]) for _, c in self.cursos]
        print(Fore.GREEN + f"\n✅ {len(self.course_ids)} curso(s) listos para trabajar")
        return True

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _require_results(self) -> bool:
        if not self.resultados:
            print(Fore.YELLOW + "\n⚠️  Primero debes leer la configuración (Opción 1)")
            return False
        return True

    def _ask_action(self, label_on: str, label_off: str) -> Optional[bool]:
        print(Fore.WHITE + f"\n  1. ✅ {label_on}")
        print(Fore.WHITE + f"  2. ❌ {label_off}")
        print(Fore.WHITE + "  0. 🔙 Cancelar")
        choice = input(Fore.MAGENTA + "  Selecciona (0/1/2): ").strip()
        if choice == "1":
            return True
        if choice == "2":
            return False
        return None

    # ── Métodos GET ──────────────────────────────────────────────────────────

    def get_all_group_categories(self, course_id: int) -> Dict[int, str]:
        cats = self.client.get(
            f"courses/{course_id}/group_categories",
            params={"per_page": 100},
            operation=f"Grupos del curso {course_id}",
        )
        return {cat["id"]: cat["name"] for cat in (cats or [])}

    def get_assignment_details(self, course_id: int, assignment_id: int) -> Dict:
        if not assignment_id:
            return {}
        d = self.client.get(
            f"courses/{course_id}/assignments/{assignment_id}",
            operation=f"Tarea {assignment_id} del curso {course_id}",
        )
        if d:
            return {
                "points_possible":        d.get("points_possible"),
                "unlock_at":              d.get("unlock_at"),
                "lock_at":                d.get("lock_at"),
                "rubric_settings":        d.get("rubric_settings"),
                "rubric":                 d.get("rubric"),
                "use_rubric_for_grading": d.get("use_rubric_for_grading", False),
            }
        return {
            "points_possible": None, "unlock_at": None, "lock_at": None,
            "rubric_settings": None, "rubric": None, "use_rubric_for_grading": False,
        }

    def get_course_settings(self, course_id: int) -> Dict:
        d = self.client.get(
            f"courses/{course_id}/settings",
            operation=f"Configuración del curso {course_id}",
        )
        return {
            "filter_speed_grader_by_student_group":
                (d or {}).get("filter_speed_grader_by_student_group", False),
        }

    def get_discussions(self, course_id: int) -> List[Dict]:
        """Todos los foros del curso (paginado real; antes solo la primera
        página de 100, sin reintentos)."""
        return list(self.client.paginate(
            f"courses/{course_id}/discussion_topics",
            params={"per_page": 100},
            operation=f"Foros del curso {course_id}",
            strict=False,
        ))

    def get_discussion_by_title(self, course_id: int, title: str) -> Optional[Dict]:
        for d in self.get_discussions(course_id):
            if d.get("title") == title:
                return d
        return None

    # ── Análisis de contenido ────────────────────────────────────────────────

    def resolve_rubric_association_id(self, course_id: int, rubric_id: int,
                                       assignment_id: Optional[int] = None) -> Optional[int]:
        """
        Resuelve el ID real de la RubricAssociation a partir del ID de la rúbrica.

        rubric_settings.id (en GET /assignments/:id) es el ID de la Rubric,
        NO de la RubricAssociation — por eso PUT /rubric_associations/:id con
        ese valor devuelve 404.

        OJO: GET /courses/:course_id/rubric_associations NO existe en la API
        de Canvas (ese recurso solo tiene POST/PUT/DELETE); usarlo devolvía la
        página HTML 404 completa por cada curso. La vía de lectura es:

            GET /courses/:course_id/rubrics/:rubric_id?include[]=associations

        que trae la rúbrica con sus asociaciones. Leer rúbricas requiere el
        permiso de gestión de rúbricas: si el token no lo tiene (403), se
        avisa una sola vez, se deja de intentar y la Opción 7 lo reportará
        por foro.
        """
        if not rubric_id or self._rubric_read_forbidden:
            return None

        r = self.client.request(
            "GET",
            f"courses/{course_id}/rubrics/{rubric_id}",
            params={"include[]": "associations"},
        )
        if r.status_code == 403:
            # Seis hilos leen a la vez: sin el lock, varios entran aquí antes
            # de que la bandera se propague y el aviso sale repetido encima de
            # la barra de progreso.
            with self._rubric_lock:
                primero = not self._rubric_read_forbidden
                self._rubric_read_forbidden = True
            if primero:
                print(Fore.YELLOW + "\n  ⚠️  Leer rúbricas requiere matrícula en el curso (403). "
                                    "El informe saldrá sin\n      rubric_association_id; la "
                                    "Opción 7 lo resuelve al matricularse como Operador.")
            return None
        if r.status_code != 200:
            print(Fore.RED + f"  ❌ Rúbrica {rubric_id} del curso {course_id}: HTTP {r.status_code}")
            return None

        for assoc in r.json().get("associations") or []:
            if assoc.get("rubric_id") != rubric_id:
                continue
            if assoc.get("association_type") != "Assignment":
                continue
            if assignment_id and assoc.get("association_id") != assignment_id:
                continue
            return assoc.get("id")
        return None

    def check_rubric_association(self, asgn: Dict, course_id: Optional[int] = None,
                                  assignment_id: Optional[int] = None) -> Dict:
        """
        Extrae info de rúbrica del assignment.

        Estructura de la respuesta Canvas (GET /assignments/:id):

            rubric_settings: { "id": <rubric_id>, "title": <str>, ... }
            rubric: [ { "id": <rubric_criterion_id>, ... } ]

        rubric_settings.id es el ID de la Rubric. El ID de la RubricAssociation
        (necesario para PUT /rubric_associations/:id) se resuelve aparte vía
        resolve_rubric_association_id().
        """
        has_rubric           = False
        rubric_id            = None
        rubric_association_id = None   # ID real para PUT /rubric_associations/:id
        rubric_title         = ""
        use_rubric           = asgn.get("use_rubric_for_grading", False)

        rubric_data = asgn.get("rubric")
        if rubric_data:
            has_rubric = True
            if isinstance(rubric_data, list) and rubric_data and isinstance(rubric_data[0], dict):
                rubric_title = rubric_data[0].get("title", "Sin título")

        rubric_settings = asgn.get("rubric_settings")
        if rubric_settings and isinstance(rubric_settings, dict):
            rubric_id    = rubric_settings.get("id")
            rubric_title = rubric_settings.get("title", rubric_title)
            has_rubric   = True

        if rubric_id and course_id:
            rubric_association_id = self.resolve_rubric_association_id(
                course_id, rubric_id, assignment_id
            )

        return {
            "has_rubric":           has_rubric,
            "rubric_id":            rubric_id,
            "rubric_association_id": rubric_association_id,
            "rubric_title":         rubric_title,
            "use_rubric_for_grading": use_rubric,
        }

    def check_pdf_in_discussion(self, disc: Dict) -> Dict:
        pdfs_adj: List[str] = []
        pdfs_html: List[str] = []

        for att in disc.get("attachments", []):
            fname = att.get("filename", "") or att.get("display_name", "")
            url   = att.get("url", "")
            if fname.lower().endswith(".pdf") or "pdf" in url.lower():
                pdfs_adj.append(fname or url)

        msg = disc.get("message") or ""
        pdfs_html = re.findall(
            r'(?:href|src)=["\']([^"\']*\.pdf[^"\']*)["\']', msg, flags=re.IGNORECASE
        )

        all_pdfs = pdfs_adj + pdfs_html
        source = ("ambos" if pdfs_adj and pdfs_html
                  else "adjunto" if pdfs_adj
                  else "enlace_html" if pdfs_html
                  else "")

        return {
            "has_pdf":        bool(all_pdfs),
            "pdf_source":     source,
            "pdf_references": " | ".join(all_pdfs[:5]),
        }

    def check_image_in_discussion(self, disc: Dict) -> bool:
        return IMAGE_URL_TO_CHECK in (disc.get("message") or "")

    # ── Métodos PUT ──────────────────────────────────────────────────────────

    def _simulado(self, que: str, settings: Dict) -> bool:
        """En simulación se anuncia el cambio y se devuelve éxito, sin escribir.

        Devolver True es deliberado: quien llama actualiza su copia en memoria
        y el resumen final muestra el mismo conteo que tendría la corrida real,
        que es justo lo que se quiere previsualizar.
        """
        kv = ", ".join(f"{k}={v}" for k, v in settings.items())
        print(Fore.CYAN + f"    ↳ [simulado] {que}: {kv}")
        return True

    def update_discussion_settings(self, course_id: int, disc_id: int, settings: Dict) -> bool:
        if self.dry_run:
            return self._simulado(f"Foro {disc_id} / Curso {course_id}", settings)
        try:
            r = self.client.request("PUT", f"courses/{course_id}/discussion_topics/{disc_id}",
                                     json=settings)
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"    ↳ Curso {course_id}: {e}")
            return False
        if 200 <= r.status_code < 300:
            kv = ", ".join(f"{k}={v}" for k, v in settings.items())
            print(Fore.YELLOW + f"    ↳ Curso {course_id}: {kv}")
            return True
        print(Fore.RED + f"    ↳ Curso {course_id}: HTTP {r.status_code}")
        return False

    def update_assignment_settings(self, course_id: int, asgn_id: int, settings: Dict) -> bool:
        if self.dry_run:
            return self._simulado(f"Tarea {asgn_id} / Curso {course_id}", settings)
        try:
            r = self.client.request("PUT", f"courses/{course_id}/assignments/{asgn_id}",
                                     json={"assignment": settings})
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"    ↳ Tarea {asgn_id}: {e}")
            return False
        if 200 <= r.status_code < 300:
            kv = ", ".join(f"{k}={v}" for k, v in settings.items())
            print(Fore.YELLOW + f"    ↳ Tarea {asgn_id} / Curso {course_id}: {kv}")
            return True
        print(Fore.RED + f"    ↳ Tarea {asgn_id}: HTTP {r.status_code}")
        return False

    # ── Opción 1 — Leer configuración ───────────────────────────────────────

    def read_forum_configuration(self):
        """Lee los foros de todos los cursos seleccionados, en paralelo.

        Las lecturas van en hilos porque son la parte lenta y no cambian nada:
        con 57 cursos, cada uno con su listado de foros, sus categorías de
        grupo y una tarea por foro, hacerlo en serie son varios minutos de
        espera antes de poder decidir nada.
        """
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📖 LEYENDO CONFIGURACIÓN DE FOROS")
        print(Fore.CYAN + "=" * 60)

        self.resultados = []
        errores: List[str] = []

        with ThreadPoolExecutor(max_workers=HILOS_LECTURA) as pool:
            futuros = {pool.submit(self._leer_curso, periodo, curso): curso
                       for periodo, curso in self.cursos}
            for hechos, futuro in enumerate(as_completed(futuros), start=1):
                curso = futuros[futuro]
                try:
                    self.resultados.extend(futuro.result())
                except Exception as e:
                    errores.append(f"curso {curso.get('id')}: {e}")
                print(Fore.WHITE + f"\r  Leídos {hechos}/{len(futuros)} cursos...",
                      end="", flush=True)
        print()

        for error in errores:
            print(Fore.RED + f"  ❌ {error}")

        sin_foro = [c["id"] for _, c in self.cursos
                    if not any(r["course_id"] == int(c["id"]) for r in self.resultados)]
        if sin_foro:
            print(Fore.YELLOW + f"  ⚠️  {len(sin_foro)} curso(s) sin ninguno de los foros "
                                f"buscados: {sin_foro[:10]}")

        print(Fore.CYAN + f"\n📊 {len(self.resultados)} foros encontrados en "
                          f"{len(self.course_ids)} cursos")

    def _leer_curso(self, periodo: PeriodoSeleccionado, curso: Dict) -> List[Dict]:
        """Los foros de interés de un curso, ya analizados. Sin efectos."""
        course_id = int(curso["id"])
        course_name = curso.get("name", "")
        filas: List[Dict] = []

        group_cats    = self.get_all_group_categories(course_id)
        course_config = self.get_course_settings(course_id)

        for disc in self.get_discussions(course_id):
            title = disc.get("title", "Sin título")
            if title not in self.actividades_deseadas:
                continue

            group_cat_id  = disc.get("group_category_id")
            assignment_id = disc.get("assignment_id")

            asgn        = self.get_assignment_details(course_id, assignment_id) if assignment_id else {}
            rubric_info = self.check_rubric_association(asgn, course_id, assignment_id)
            pdf_info    = self.check_pdf_in_discussion(disc)
            has_image   = self.check_image_in_discussion(disc)

            if group_cat_id:
                group_name = group_cats.get(group_cat_id, "Desconocido")
                estado = ("Correcto" if group_name.strip().upper() == NOMBRE_CATEGORIA
                          else f"Asociado a: {group_name}")
            else:
                group_name = ""
                estado = "No es grupal"

            filas.append({
                "periodo":                 periodo.etiqueta,
                "course_id":               course_id,
                "course_sis_id":           str(curso.get("sis_course_id") or ""),
                "course_name":             course_name,
                "discussion_title":        title,
                "discussion_id":           disc.get("id"),
                "group_category_id":       group_cat_id,
                "group_category_name":     group_name,
                "estado_configuracion":    estado,
                "assignment_id":           assignment_id,
                "points_possible":         asgn.get("points_possible"),
                "pinned":                  disc.get("pinned", False),
                "fecha_inicio":            asgn.get("unlock_at") or disc.get("delayed_post_at"),
                "fecha_fin":               asgn.get("lock_at")   or disc.get("lock_at"),
                "published":               disc.get("published", None),
                "has_rubric":              rubric_info["has_rubric"],
                "rubric_id":               rubric_info.get("rubric_id"),
                "rubric_association_id":   rubric_info["rubric_association_id"],
                "rubric_title":            rubric_info["rubric_title"],
                "use_rubric_for_grading":  rubric_info["use_rubric_for_grading"],
                "speedgrader_filter_by_group": course_config["filter_speed_grader_by_student_group"],
                "has_pdf":                 pdf_info["has_pdf"],
                "pdf_source":              pdf_info["pdf_source"],
                "pdf_references":          pdf_info["pdf_references"],
                "has_imagen_institucional": has_image,
            })

        return filas

    # ── Opción 2 — Asociar SUBGRUPOS ────────────────────────────────────────

    def associate_subgroups(self):
        if not self._require_results():
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "👥 ASOCIANDO FOROS A SUBGRUPOS")
        print(Fore.CYAN + "=" * 60)

        cambios = 0
        for res in self.resultados:
            if res["estado_configuracion"] == "Correcto":
                continue

            course_id = res["course_id"]
            cats      = self.get_all_group_categories(course_id)
            sg_id     = next((gid for gid, n in cats.items() if n.strip().upper() == "SUBGRUPOS"), None)

            if not sg_id:
                print(Fore.RED + f"❌ Sin grupo SUBGRUPOS — curso {course_id}")
                continue

            disc_id = res.get("discussion_id") or (
                d["id"] if (d := self.get_discussion_by_title(course_id, res["discussion_title"])) else None
            )
            if not disc_id:
                print(Fore.RED + f"❌ Foro no encontrado — curso {course_id}")
                continue

            if self.update_discussion_settings(course_id, disc_id, {"group_category_id": sg_id}):
                cambios += 1
                res.update({"estado_configuracion": "Correcto",
                            "group_category_id": sg_id, "group_category_name": "SUBGRUPOS"})

        print(Fore.GREEN + f"\n✅ {cambios} foros asociados a SUBGRUPOS")

    # ── Opción 3 — Fijar foros ───────────────────────────────────────────────

    def pin_forums(self):
        if not self._require_results():
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📌 FIJANDO FOROS")
        print(Fore.CYAN + "=" * 60)

        cambios = 0
        for res in self.resultados:
            if res["pinned"]:
                continue
            disc_id = res.get("discussion_id") or (
                d["id"] if (d := self.get_discussion_by_title(res["course_id"], res["discussion_title"])) else None
            )
            if not disc_id:
                print(Fore.RED + f"❌ Foro no encontrado — curso {res['course_id']}")
                continue
            if self.update_discussion_settings(res["course_id"], disc_id, {"pinned": True}):
                cambios += 1
                res["pinned"] = True

        print(Fore.GREEN + f"\n✅ {cambios} foros fijados")

    # ── Opción 4 — Generar informe .xlsx ────────────────────────────────────

    def generate_report(self):
        if not self._require_results():
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📊 GENERANDO INFORME XLSX")
        print(Fore.CYAN + "=" * 60)

        df   = pd.DataFrame(self.resultados)
        cols = [c for c in COL_ORDER if c in df.columns]
        df   = df[cols].copy()

        sufijo = "_simulado" if self.dry_run else ""
        filename = f"reporte_foros_{generate_timestamp()}{sufijo}.xlsx"
        # Espeja la estructura de scripts/ bajo data/ (como assignments y
        # 00_auditoria); get_output_dir usaría solo "data/discussions".
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        ruta = OUTPUT_DIR / filename

        wb = Workbook()
        self._build_data_sheet(wb, df)
        self._build_summary_sheet(wb, df)
        wb.save(ruta)

        # Resumen rápido en consola
        print(Fore.WHITE + "\n📈 RESUMEN:")
        print("-" * 52)
        rows = [
            ("📊 Total foros",                      len(df)),
            ("✅ Asociados a SUBGRUPOS",             (df["estado_configuracion"] == "Correcto").sum()),
            ("📌 Fijados",                           int(df["pinned"].sum())),
            ("🌐 Publicados",                        int(df["published"].sum())),
            ("📋 Con rúbrica",                       int(df["has_rubric"].sum())),
            ("📝 Rúbrica para calificar",            int(df["use_rubric_for_grading"].sum())),
            ("🎯 SpeedGrader filtrado",              int(df["speedgrader_filter_by_group"].sum())),
            ("📄 Con PDF vinculado",                 int(df["has_pdf"].sum())),
            ("🖼️  Con imagen institucional",          int(df["has_imagen_institucional"].sum())),
        ]
        for label, value in rows:
            print(f"  {label:<35}: {value}")

        print(Fore.GREEN + f"\n✅ Archivo generado: 📄 {ruta}")

    def _border(self):
        side = Side(style="thin", color=CLR["border"])
        return Border(bottom=side, right=side)

    def _build_data_sheet(self, wb: Workbook, df: pd.DataFrame):
        ws = wb.active
        ws.title = "Datos"

        hdr_font  = Font(name="Arial", bold=True, color=CLR["header_fg"], size=10)
        hdr_fill  = PatternFill("solid", fgColor=CLR["header_bg"])
        hdr_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
        even_fill = PatternFill("solid", fgColor=CLR["row_even"])
        true_fill = PatternFill("solid", fgColor=CLR["true_bg"])
        true_font = Font(name="Arial", color=CLR["true_fg"], bold=True, size=9)
        fals_fill = PatternFill("solid", fgColor=CLR["false_bg"])
        fals_font = Font(name="Arial", color=CLR["false_fg"], bold=True, size=9)
        data_font = Font(name="Arial", size=9)
        center    = Alignment(horizontal="center", vertical="center")
        left      = Alignment(vertical="center")
        bdr       = self._border()

        # Encabezados
        headers = [COL_LABELS.get(c, c) for c in df.columns]
        ws.append(headers)
        for cell in ws[1]:
            cell.font      = hdr_font
            cell.fill      = hdr_fill
            cell.alignment = hdr_align
            cell.border    = bdr
        ws.row_dimensions[1].height = 32
        ws.freeze_panes = "A2"

        col_names = list(df.columns)

        for row_idx, row_vals in enumerate(df.itertuples(index=False), start=2):
            row_fill = even_fill if row_idx % 2 == 0 else PatternFill("solid", fgColor="FFFFFF")
            for col_idx, col_name in enumerate(col_names, start=1):
                value = getattr(row_vals, col_name)
                cell  = ws.cell(row=row_idx, column=col_idx)
                cell.border = bdr

                if col_name in BOOL_COLS:
                    if value is True:
                        cell.value     = "SÍ"
                        cell.fill      = true_fill
                        cell.font      = true_font
                        cell.alignment = center
                    elif value is False:
                        cell.value     = "NO"
                        cell.fill      = fals_fill
                        cell.font      = fals_font
                        cell.alignment = center
                    else:
                        cell.value     = "—"
                        cell.fill      = row_fill
                        cell.font      = data_font
                        cell.alignment = center
                else:
                    cell.value     = value if (value is not None and str(value) != "nan") else ""
                    cell.fill      = row_fill
                    cell.font      = data_font
                    cell.alignment = left

        # Anchos automáticos (máx 45)
        for col_idx, col_name in enumerate(col_names, start=1):
            max_len = len(COL_LABELS.get(col_name, col_name))
            for row_idx in range(2, ws.max_row + 1):
                v = ws.cell(row=row_idx, column=col_idx).value
                if v:
                    max_len = max(max_len, len(str(v)))
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 3, 45)

        ws.auto_filter.ref = ws.dimensions

    def _build_summary_sheet(self, wb: Workbook, df: pd.DataFrame):
        ws = wb.create_sheet("Resumen")

        hdr_font = Font(name="Arial", bold=True, color="FFFFFF", size=11)
        hdr_fill = PatternFill("solid", fgColor=CLR["summary_hdr"])
        lbl_font = Font(name="Arial", bold=True, size=10)
        val_font = Font(name="Arial", size=10)
        center   = Alignment(horizontal="center", vertical="center")
        left_al  = Alignment(horizontal="left",   vertical="center")

        ws.append([f"Generado: {datetime.now().strftime('%d/%m/%Y %H:%M')}"])
        ws.cell(ws.max_row, 1).font = Font(name="Arial", italic=True, size=9, color="888888")
        ws.append([])

        def section(title: str):
            ws.append([title, ""])
            r = ws.max_row
            ws.cell(r, 1).font      = hdr_font
            ws.cell(r, 1).fill      = hdr_fill
            ws.cell(r, 1).alignment = center
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            ws.row_dimensions[r].height = 22

        def row(label: str, value):
            ws.append([label, value])
            r = ws.max_row
            ws.cell(r, 1).font      = lbl_font
            ws.cell(r, 1).alignment = left_al
            ws.cell(r, 2).font      = val_font
            ws.cell(r, 2).alignment = center
            ws.row_dimensions[r].height = 18

        section("📊 GENERAL")
        row("Total foros analizados",    len(df))
        row("Cursos procesados",         df["course_id"].nunique())
        row("Actividades distintas",     df["discussion_title"].nunique())
        ws.append([])

        section("🔧 CONFIGURACIÓN DE GRUPOS")
        for estado, cnt in df["estado_configuracion"].value_counts().items():
            row(f"  {estado}", int(cnt))
        ws.append([])

        section("🌐 PUBLICACIÓN Y VISIBILIDAD")
        row("Publicados",      int(df["published"].sum()))
        row("No publicados",   int((df["published"] == False).sum()))
        row("Fijados (pinned)", int(df["pinned"].sum()))
        ws.append([])

        section("📋 RÚBRICA")
        row("Con rúbrica asociada",          int(df["has_rubric"].sum()))
        row("Rúbrica usada para calificar",  int(df["use_rubric_for_grading"].sum()))
        ws.append([])

        section("🎯 SPEEDGRADER")
        row("Cursos con filtro por grupo",   int(df["speedgrader_filter_by_group"].sum()))
        ws.append([])

        section("📄 CONTENIDO VINCULADO")
        row("Foros con PDF vinculado",        int(df["has_pdf"].sum()))
        row("Foros con imagen institucional", int(df["has_imagen_institucional"].sum()))
        ws.append([])

        ws.column_dimensions["A"].width = 38
        ws.column_dimensions["B"].width = 12

    # ── Opción 5 — SpeedGrader ──────────────────────────────────────────────

    def enable_speedgrader_filter(self):
        if not self.course_ids:
            print(Fore.YELLOW + "\n⚠️  No hay cursos cargados.")
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "🎯 ACTIVANDO SPEEDGRADER FILTRADO POR GRUPO")
        print(Fore.CYAN + "=" * 60)

        activados = ya_activos = errores = 0

        for course_id in self.course_ids:
            cfg = self.get_course_settings(course_id)
            if cfg.get("filter_speed_grader_by_student_group"):
                ya_activos += 1
                print(Fore.YELLOW + f"  ⏭️  Curso {course_id}: ya activo")
                self._sync_speedgrader(course_id, True)
                continue

            if self.dry_run:
                activados += 1
                self._simulado(f"Curso {course_id}",
                               {"filter_speed_grader_by_student_group": True})
                self._sync_speedgrader(course_id, True)
                continue

            try:
                r = self.client.request("PUT", f"courses/{course_id}/settings",
                                         json={"filter_speed_grader_by_student_group": True})
                if 200 <= r.status_code < 300:
                    activados += 1
                    print(Fore.GREEN + f"  ✅ Curso {course_id}: activado")
                    self._sync_speedgrader(course_id, True)
                else:
                    errores += 1
                    print(Fore.RED + f"  ❌ Curso {course_id}: HTTP {r.status_code}")
            except requests.exceptions.RequestException as e:
                errores += 1
                print(Fore.RED + f"  ❌ Curso {course_id}: {e}")

        print(Fore.GREEN + f"\n✅ Activados: {activados} | Ya activos: {ya_activos} | Errores: {errores}")

    def _sync_speedgrader(self, course_id: int, value: bool):
        for r in self.resultados:
            if r.get("course_id") == course_id:
                r["speedgrader_filter_by_group"] = value

    # ── Opción 6 — Publicar / Despublicar ───────────────────────────────────

    def toggle_publish_forums(self):
        if not self._require_results():
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "🌐 PUBLICAR / DESPUBLICAR FOROS")
        print(Fore.CYAN + "=" * 60)

        action = self._ask_action("Publicar todos los foros", "Despublicar todos los foros")
        if action is None:
            print(Fore.YELLOW + "\n⏭️  Cancelado.")
            return

        label      = "publicado" if action else "despublicado"
        cambios    = ya_estaban = 0

        for res in self.resultados:
            if res.get("published") == action:
                ya_estaban += 1
                continue

            course_id = res["course_id"]
            disc_id   = res.get("discussion_id")
            if not disc_id:
                d = self.get_discussion_by_title(course_id, res["discussion_title"])
                disc_id = d["id"] if d else None

            if not disc_id:
                print(Fore.RED + f"  ❌ Foro no encontrado — curso {course_id}")
                continue

            print(Fore.WHITE + f"  {course_id} — {res['discussion_title'][:55]}")
            if self.update_discussion_settings(course_id, disc_id, {"published": action}):
                cambios += 1
                res["published"]     = action
                res["discussion_id"] = disc_id

        print(Fore.GREEN + f"\n✅ {cambios} foros {label}s | Sin cambio: {ya_estaban}")

    # ── Opción 7 — Rúbrica para calificar ───────────────────────────────────

    def toggle_rubric_for_grading(self):
        """Activa o desactiva "usar rúbrica para calificar" en cada foro.

        Es la única opción que necesita la matrícula temporal de Operador: las
        rúbricas están cerradas al token a nivel de cuenta (read_rubrics y
        manage_rubrics en false) y se abren solo con una matrícula activa en
        el curso. Por eso aquí, y no en las demás opciones, cada curso se
        envuelve en un ciclo matricular → operar → retirar.

        El rubric_association_id también se resuelve dentro de ese ciclo: leer
        la rúbrica es justo lo que devolvía 403 en la Opción 1, así que
        intentarlo antes de matricularse no serviría de nada.
        """
        if not self._require_results():
            return
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📝 RÚBRICA PARA CALIFICAR")
        print(Fore.CYAN + "=" * 60)

        action = self._ask_action("Activar rúbrica para calificar",
                                  "Desactivar rúbrica para calificar")
        if action is None:
            print(Fore.YELLOW + "\n⏭️  Cancelado.")
            return

        label    = "activada" if action else "desactivada"
        cambios  = omitidos = errores = 0

        for res in self.resultados:
            if not res.get("has_rubric"):
                omitidos += 1
                print(Fore.YELLOW + f"  ⏭️  Sin rúbrica — {res['course_id']} "
                                    f"'{res['discussion_title'][:40]}'")
                continue

            course_id = res["course_id"]

            if res.get("use_rubric_for_grading") == action:
                omitidos += 1
                continue

            print(Fore.WHITE + f"  {course_id} — {res['discussion_title'][:55]}")

            with self.matriculador.sesion(course_id, res.get("course_sis_id", "")) as ses:
                if ses.nota:
                    print(Fore.WHITE + f"    ↳ {ses.nota}")

                # Ya matriculado: ahora sí se puede leer la rúbrica. Se
                # reintenta aunque un 403 anterior hubiera apagado la lectura.
                assoc_id = res.get("rubric_association_id")
                if not assoc_id and not self.dry_run:
                    self._rubric_read_forbidden = False
                    assoc_id = self.resolve_rubric_association_id(
                        course_id, res.get("rubric_id"), res.get("assignment_id"))
                    res["rubric_association_id"] = assoc_id

                if not assoc_id:
                    if self.dry_run:
                        omitidos += 1
                        print(Fore.CYAN + "    ↳ [simulado] se resolvería la asociación "
                                          "de rúbrica tras matricularse")
                    else:
                        errores += 1
                        print(Fore.RED + "    ↳ no se pudo resolver la asociación de rúbrica")
                    continue

                cambios, errores = self._aplicar_rubrica(
                    course_id, assoc_id, action, res, cambios, errores)

        print(Fore.GREEN + f"\n✅ Rúbrica {label} en {cambios} foros | "
                           f"Omitidos: {omitidos} | Errores: {errores}")

    def _aplicar_rubrica(self, course_id: int, assoc_id: int, action: bool,
                         res: Dict, cambios: int, errores: int):
        """El PUT de una asociación de rúbrica. Devuelve (cambios, errores)."""
        # Endpoint correcto: PUT /rubric_associations/:assoc_id
        # Campo correcto en el body: "use_for_grading" (≠ "use_rubric_for_grading")
        payload = {"rubric_association": {"use_for_grading": action}}

        if self.dry_run:
            res["use_rubric_for_grading"] = action
            self._simulado(f"Asociación {assoc_id}", {"use_for_grading": action})
            return cambios + 1, errores

        try:
            r = self.client.request(
                "PUT", f"courses/{course_id}/rubric_associations/{assoc_id}", json=payload)
            if 200 <= r.status_code < 300:
                res["use_rubric_for_grading"] = action
                print(Fore.YELLOW + f"    ↳ Asociación {assoc_id}: use_for_grading={action}")
                return cambios + 1, errores
            try:
                err_detail = r.json()
            except Exception:
                err_detail = r.text[:300]
            print(Fore.RED + f"    ↳ HTTP {r.status_code} — {err_detail}")
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"    ↳ Error de conexión: {e}")
        return cambios, errores + 1

    # ── Menú ─────────────────────────────────────────────────────────────────

    def show_menu(self):
        estado = (Fore.GREEN + f"({len(self.resultados)} foros cargados)"
                  if self.resultados else Fore.YELLOW + "(sin datos — ejecuta opción 1)")
        print(Fore.CYAN + Style.BRIGHT + "\n" + "=" * 60)
        print(Fore.CYAN + Style.BRIGHT + f"  🎯 GESTOR DE FOROS CANVAS — {self.modo}")
        print(Fore.CYAN + Style.BRIGHT + "=" * 60)
        print(f"  Cursos: {len(self.course_ids)}   Estado: {estado}")
        print(Fore.CYAN + "-" * 60)
        print(Fore.WHITE + "  1. 📖 Leer configuración de los cursos")
        print(Fore.WHITE + "  2. 👥 Asociar foros a SUBGRUPOS")
        print(Fore.WHITE + "  3. 📌 Fijar foros (pinned)")
        print(Fore.WHITE + "  4. 📊 Generar informe (.xlsx)")
        print(Fore.WHITE + "  5. 🎯 Activar SpeedGrader filtrado por grupo")
        print(Fore.WHITE + "  6. 🌐 Publicar / Despublicar foros")
        print(Fore.WHITE + "  7. 📝 Activar / Desactivar rúbrica para calificar")
        print(Fore.WHITE + "  8. 📆 Cambiar periodos / asignaturas")
        print(Fore.WHITE + "  9. 🧹 Limpiar matrículas de Operador pendientes")
        print(Fore.WHITE + " 10. 🚪 Salir")
        print(Fore.CYAN + "=" * 60)

    def limpiar_matriculas(self):
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "🧹 MATRÍCULAS DE OPERADOR PENDIENTES")
        print(Fore.CYAN + "=" * 60)
        limpiar_matriculas_pendientes(
            self.client, self.user_id, self.diario,
            confirmar_con=confirmar, imprimir=lambda m: print(Fore.WHITE + m))

    def _con_confirmacion(self, accion, etiqueta: str):
        """Envuelve una acción que escribe en Canvas.

        En ejecución real se avisa sobre cuántos cursos va a caer y se pide
        confirmación: estas opciones tocan foros de decenas de cursos de una
        sola tecla y antes no preguntaban nada.

        La precondición se comprueba ANTES de preguntar. Al revés, quien
        todavía no había leído la configuración confirmaba un cambio masivo
        y solo entonces se le decía que no había nada cargado: una
        confirmación que no confirma nada enseña a decir que sí sin leer.
        """
        if not self._require_results():
            return
        if not self.dry_run:
            print(Fore.YELLOW + f"\n  ⚠️  {etiqueta} se aplicará EN CANVAS sobre "
                                f"{len(self.resultados)} foro(s) de "
                                f"{len(self.course_ids)} curso(s).")
            if not confirmar("  ¿Continuar?"):
                print(Fore.YELLOW + "  Cancelado.")
                return
        accion()

    def run(self):
        escriben = {
            "2": (self.associate_subgroups, "Asociar foros a SUBGRUPOS"),
            "3": (self.pin_forums, "Fijar foros"),
            "5": (self.enable_speedgrader_filter, "Activar SpeedGrader por grupo"),
            "6": (self.toggle_publish_forums, "Publicar / despublicar"),
            "7": (self.toggle_rubric_for_grading, "Rúbrica para calificar"),
        }
        solo_leen = {
            "1": self.read_forum_configuration,
            "4": self.generate_report,
        }

        while True:
            self.show_menu()
            try:
                opcion = input(Fore.MAGENTA + "\n🔸 Selecciona (1-10): ").strip()
                if opcion == "10":
                    if self.diario.pendientes:
                        print(Fore.RED + f"\n⚠️  Quedan {len(self.diario.pendientes)} "
                                         "matrícula(s) de Operador sin retirar. "
                                         "Usa la opción 9 antes de salir.")
                        if not confirmar("¿Salir de todas formas?"):
                            continue
                    print(Fore.GREEN + "\n👋 ¡Hasta luego!")
                    break
                if opcion == "8":
                    if self.load_course_data():
                        self.resultados = []
                    continue
                if opcion == "9":
                    self.limpiar_matriculas()
                elif opcion in solo_leen:
                    solo_leen[opcion]()
                elif opcion in escriben:
                    accion, etiqueta = escriben[opcion]
                    self._con_confirmacion(accion, etiqueta)
                else:
                    print(Fore.RED + "❌ Opción no válida. Elige del 1 al 10.")

                input(Fore.YELLOW + "\n⏸️  Presiona Enter para continuar...")

            except KeyboardInterrupt:
                print(Fore.YELLOW + "\n\n⚠️  Programa interrumpido.")
                break
            except Exception as e:
                print(Fore.RED + f"❌ Error inesperado: {e}")
                input(Fore.YELLOW + "⏸️  Presiona Enter para continuar...")


def main():
    print(Fore.CYAN + Style.BRIGHT + "\n" + "=" * 60)
    print(Fore.CYAN + Style.BRIGHT + "  🎯 GESTOR DE FOROS CANVAS")
    print(Fore.CYAN + Style.BRIGHT + "=" * 60)

    dry_run = preguntar_modo()
    manager = CanvasForumManager(dry_run=dry_run)
    if not manager.load_course_data():
        print(Fore.YELLOW + "\n👋 Hasta pronto.")
        return
    manager.run()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(Fore.RED + f"❌ Error al inicializar: {e}")
        input("Presiona Enter para salir...")
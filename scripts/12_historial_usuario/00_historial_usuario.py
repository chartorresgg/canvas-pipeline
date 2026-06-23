"""
Historial de acceso y calificaciones de un estudiante en Canvas LMS.

Busca un estudiante por SIS_ID/PIDM, permite elegir entre sus cursos
activos (agrupados por periodo) y genera un .xlsx con tres pestañas:
  - Resumen: una fila por curso con última conexión, total de visitas,
    actividades sin entregar y promedio de % logrado.
  - Historial_Acceso: páginas visitadas en los cursos elegidos (últimos
    30/60 días), con fecha, hora e IP.
  - Actividades_Calificaciones: todas las actividades de esos cursos con
    fecha de entrega, puntaje obtenido y puntaje máximo.
"""

import re
import sys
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

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import generate_timestamp

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
MAX_WORKERS = 3
OFFSET_COLOMBIA = timedelta(hours=5)
DATE_COLUMNS = {"fecha_hora", "fecha_entrega", "ultima_conexion"}

COL_LABELS_RESUMEN = {
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "ultima_conexion": "Última conexión",
    "total_visitas": "Total visitas",
    "total_actividades": "Total actividades",
    "actividades_sin_entregar": "Actividades sin entregar",
    "promedio_porcentaje": "% Logrado promedio",
}

COL_LABELS_ACCESO = {
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "pagina_visitada": "Página visitada",
    "actividad_nombre": "Nombre de la actividad",
    "url": "URL completa",
    "fecha_hora": "Fecha y hora",
    "ip_remota": "IP",
    "duracion_segundos": "Duración (s)",
}

COL_LABELS_ACTIVIDADES = {
    "curso_id": "ID Curso (URL)",
    "curso_nombre": "Nombre del curso",
    "curso_sis_id": "SIS_ID Curso",
    "actividad_id": "ID Actividad",
    "actividad_nombre": "Nombre actividad",
    "fecha_entrega": "Fecha de entrega",
    "estado": "Estado",
    "puntaje_obtenido": "Puntaje obtenido",
    "puntaje_maximo": "Puntaje máximo",
    "porcentaje": "% Logrado",
}


# Controlador de Canvas (campo "controller" de cada page view) -> patrón
# para extraer el ID del recurso desde la URL visitada.
RESOURCE_PATTERNS = {
    "assignments": re.compile(r"/assignments/(\d+)"),
    "quizzes": re.compile(r"/quizzes/(\d+)"),
    "discussion_topics": re.compile(r"/discussion_topics/(\d+)"),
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

    # ── Búsqueda de estudiante ───────────────────────────────────────────

    def buscar_estudiante_por_sis_id(self, sis_id: str) -> Optional[Dict]:
        resultados = self.client.get(
            f"accounts/{ACCOUNT_ID}/users",
            params={"search_term": sis_id},
            operation=f"Buscar usuario por SIS_ID/PIDM {sis_id}",
        )
        if not resultados:
            return None
        for usuario in resultados:
            if usuario.get("sis_user_id") == sis_id:
                return usuario
        return None

    # ── Cursos activos ───────────────────────────────────────────────────

    def obtener_cursos_activos(self, student_id: int) -> List[Dict]:
        cursos = list(self.client.paginate(
            f"users/{student_id}/courses",
            params={"enrollment_state": "active", "include": ["term"], "per_page": 100},
            operation=f"Cursos activos del usuario {student_id}",
        ))
        for curso in cursos:
            term = curso.get("term") or {}
            curso["term_name"] = term.get("name", "Sin término")
            curso["name"] = extraer_nombre_curso(curso["name"])
        return cursos

    # ── Historial de páginas (page views) ───────────────────────────────

    def obtener_page_views(self, student_id: int, dias: int) -> List[Dict]:
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(days=dias)
        crudos = self.client.paginate(
            f"users/{student_id}/page_views",
            params={
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "per_page": 100,
            },
            operation=f"Page views del usuario {student_id} ({dias} días)",
        )

        # Canvas pagina page_views por bookmark y a veces repite registros
        # en el borde entre páginas: deduplicamos por el id único del evento.
        vistos = set()
        unicos = []
        for pv in crudos:
            pv_id = pv.get("id")
            if pv_id in vistos:
                continue
            vistos.add(pv_id)
            unicos.append(pv)
        return unicos

    @staticmethod
    def filtrar_page_views_por_cursos(page_views: List[Dict], curso_por_id: Dict[int, Dict],
                                       lookup_actividades: Dict[tuple, str]) -> List[Dict]:
        filas = []
        for pv in page_views:
            if pv.get("context_type") != "Course":
                continue
            curso_id = (pv.get("links") or {}).get("context")
            curso = curso_por_id.get(curso_id)
            if not curso:
                continue

            accion = pv.get("action")
            pagina_visitada = f"{pv.get('controller')}/{accion}" if accion else str(pv.get("controller"))

            filas.append({
                "curso_id": curso_id,
                "curso_nombre": curso["name"],
                "curso_sis_id": curso.get("sis_course_id") or "",
                "pagina_visitada": pagina_visitada,
                "actividad_nombre": resolver_nombre_actividad(pv, lookup_actividades),
                "url": pv.get("url"),
                "fecha_hora": _a_fecha_local(pv.get("created_at")),
                "ip_remota": pv.get("remote_ip") or "",
                "duracion_segundos": pv.get("interaction_seconds") or 0,
            })

        filas.sort(key=lambda r: r["fecha_hora"] or datetime.min, reverse=True)
        return filas

    # ── Actividades, foros y calificaciones ──────────────────────────────

    def obtener_actividades_curso(self, course_id: int) -> List[Dict]:
        return list(self.client.paginate(
            f"courses/{course_id}/assignments",
            params={"per_page": 100},
            operation=f"Actividades del curso {course_id}",
        ))

    def obtener_foros_curso(self, course_id: int) -> List[Dict]:
        return list(self.client.paginate(
            f"courses/{course_id}/discussion_topics",
            params={"per_page": 100},
            operation=f"Foros del curso {course_id}",
        ))

    def obtener_submissions_estudiante(self, course_id: int, student_id: int) -> Dict[int, Dict]:
        submissions = self.client.paginate(
            f"courses/{course_id}/students/submissions",
            params={"student_ids[]": student_id, "per_page": 100},
            operation=f"Submissions usuario {student_id} en curso {course_id}",
        )
        return {s["assignment_id"]: s for s in submissions}

    def preparar_curso(self, curso: Dict, student_id: int) -> Dict:
        """Trae actividades + foros + submissions de UN curso (una sola vez) y
        devuelve tanto las filas de calificaciones como el lookup de nombres
        de actividad, que luego se reutiliza para el historial de acceso."""
        course_id = curso["id"]
        actividades = self.obtener_actividades_curso(course_id)
        foros = self.obtener_foros_curso(course_id)
        submissions_map = self.obtener_submissions_estudiante(course_id, student_id)

        lookup: Dict[tuple, str] = {}
        for act in actividades:
            lookup[("assignments", act["id"])] = act.get("name", "")
            if act.get("quiz_id"):
                lookup[("quizzes", act["quiz_id"])] = act.get("name", "")
        for foro in foros:
            lookup[("discussion_topics", foro["id"])] = foro.get("title", "")

        filas_actividades = []
        for act in actividades:
            sub = submissions_map.get(act["id"], {})
            puntos_max = act.get("points_possible") or 0
            score = sub.get("score")
            porcentaje = round((score / puntos_max) * 100, 1) if (score is not None and puntos_max) else None

            filas_actividades.append({
                "curso_id": course_id,
                "curso_nombre": curso["name"],
                "curso_sis_id": curso.get("sis_course_id") or "",
                "actividad_id": act["id"],
                "actividad_nombre": act.get("name"),
                "fecha_entrega": _a_fecha_local(sub.get("submitted_at")),
                "estado": sub.get("workflow_state", "unsubmitted"),
                "puntaje_obtenido": score,
                "puntaje_maximo": puntos_max,
                "porcentaje": porcentaje,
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
            for futuro in as_completed(futuros):
                curso = futuros[futuro]
                try:
                    resultado = futuro.result()
                    lookup_global.update(resultado["lookup"])
                    filas_actividades.extend(resultado["filas_actividades"])
                    print(Fore.GREEN + f"  ✅ {curso['name']} — actividades procesadas")
                except Exception as e:
                    print(Fore.RED + f"  ❌ {curso['name']}: error procesando actividades — {e}")
        return {"lookup": lookup_global, "filas_actividades": filas_actividades}


# ── Selección interactiva de cursos ─────────────────────────────────────

def seleccionar_cursos(cursos: List[Dict]) -> List[Dict]:
    cursos_por_termino = defaultdict(list)
    for curso in cursos:
        cursos_por_termino[curso["term_name"]].append(curso)

    print(f"\n📚 CURSOS ACTIVOS ({len(cursos)}):")
    print("=" * 60)
    idx = 1
    cursos_numerados = []
    for termino in sorted(cursos_por_termino.keys()):
        print(f"\n📅 {termino}")
        print("-" * 60)
        for curso in cursos_por_termino[termino]:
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


def preguntar_dias() -> int:
    print("\n¿Historial de cuántos días hacia atrás?")
    print("  1. 30 días")
    print("  2. 60 días")
    print("  3. Otro número de días")
    opcion = input("Seleccione (1/2/3): ").strip()
    if opcion == "1":
        return 30
    if opcion == "2":
        return 60
    while True:
        try:
            return int(input("¿Cuántos días?: ").strip())
        except ValueError:
            print(Fore.RED + "❌ Ingrese un número válido.")


# ── Resumen por curso ────────────────────────────────────────────────────

def construir_resumen(cursos: List[Dict], filas_acceso: List[Dict], filas_actividades: List[Dict]) -> List[Dict]:
    resumen = []
    for curso in cursos:
        course_id = curso["id"]
        visitas_curso = [f for f in filas_acceso if f["curso_id"] == course_id]
        actividades_curso = [f for f in filas_actividades if f["curso_id"] == course_id]

        ultima_conexion = max(
            (f["fecha_hora"] for f in visitas_curso if f["fecha_hora"]), default=None
        )
        sin_entregar = sum(1 for a in actividades_curso if a["estado"] == "unsubmitted")
        porcentajes = [a["porcentaje"] for a in actividades_curso if a["porcentaje"] is not None]
        promedio_pct = round(sum(porcentajes) / len(porcentajes), 1) if porcentajes else None

        resumen.append({
            "curso_id": course_id,
            "curso_nombre": curso["name"],
            "curso_sis_id": curso.get("sis_course_id") or "",
            "ultima_conexion": ultima_conexion,
            "total_visitas": len(visitas_curso),
            "total_actividades": len(actividades_curso),
            "actividades_sin_entregar": sin_entregar,
            "promedio_porcentaje": promedio_pct,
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


def exportar_reporte(resumen: List[Dict], filas_acceso: List[Dict], filas_actividades: List[Dict],
                      sis_id: str) -> str:
    timestamp = generate_timestamp()
    nombre = f"historial_usuario_{sis_id}_{timestamp}.xlsx"

    wb = Workbook()

    ws0 = wb.active
    ws0.title = "Resumen"
    df0 = pd.DataFrame(resumen, columns=list(COL_LABELS_RESUMEN.keys()))
    _estilizar_hoja(ws0, df0, COL_LABELS_RESUMEN)

    ws1 = wb.create_sheet("Historial_Acceso")
    df1 = pd.DataFrame(filas_acceso, columns=list(COL_LABELS_ACCESO.keys()))
    _estilizar_hoja(ws1, df1, COL_LABELS_ACCESO)

    ws2 = wb.create_sheet("Actividades_Calificaciones")
    df2 = pd.DataFrame(filas_actividades, columns=list(COL_LABELS_ACTIVIDADES.keys()))
    _estilizar_hoja(ws2, df2, COL_LABELS_ACTIVIDADES)

    wb.save(nombre)
    return nombre


# ── Flujo principal ──────────────────────────────────────────────────────

def main():
    manager = HistorialUsuarioManager()

    titulo("🎓 HISTORIAL DE ACCESO Y CALIFICACIONES — CANVAS")

    sis_id = input("\n👤 SIS_ID o PIDM del estudiante: ").strip()
    if not sis_id:
        print(Fore.RED + "❌ Debe ingresar un valor.")
        return

    estudiante = manager.buscar_estudiante_por_sis_id(sis_id)
    if not estudiante:
        print(Fore.RED + f"❌ No se encontró un usuario con SIS_ID/PIDM: {sis_id}")
        return

    print(Fore.GREEN + f"\n✅ Estudiante encontrado: {estudiante['name']} (Canvas ID: {estudiante['id']})")

    print("\n🔍 Obteniendo cursos activos...")
    cursos = manager.obtener_cursos_activos(estudiante["id"])
    if not cursos:
        print(Fore.RED + "❌ No se encontraron cursos activos para este estudiante.")
        return

    cursos_seleccionados = seleccionar_cursos(cursos)
    if not cursos_seleccionados:
        print(Fore.RED + "❌ No se seleccionaron cursos válidos.")
        return

    dias = preguntar_dias()
    curso_por_id = {c["id"]: c for c in cursos_seleccionados}

    titulo("📊 ACTIVIDADES Y CALIFICACIONES")
    resultado_cursos = manager.procesar_cursos_paralelo(cursos_seleccionados, estudiante["id"])
    filas_actividades = resultado_cursos["filas_actividades"]
    lookup_actividades = resultado_cursos["lookup"]
    print(Fore.GREEN + f"✅ {len(filas_actividades)} actividades procesadas en total.")

    titulo(f"📖 HISTORIAL DE ACCESO — últimos {dias} días")
    print("🔍 Consultando page views del estudiante...")
    page_views = manager.obtener_page_views(estudiante["id"], dias)
    print(f"   {len(page_views)} registros totales obtenidos (todos los cursos).")

    filas_acceso = manager.filtrar_page_views_por_cursos(page_views, curso_por_id, lookup_actividades)
    print(Fore.GREEN + f"✅ {len(filas_acceso)} registros dentro de los cursos seleccionados.")

    resumen = construir_resumen(cursos_seleccionados, filas_acceso, filas_actividades)

    titulo("📤 EXPORTANDO INFORME")
    nombre_archivo = exportar_reporte(resumen, filas_acceso, filas_actividades, sis_id)
    print(Fore.GREEN + f"✅ Archivo generado: {nombre_archivo}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

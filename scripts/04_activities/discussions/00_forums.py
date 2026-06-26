import os
import sys
import re
import requests
import pandas as pd
from colorama import Fore, Style, init
from typing import Dict, List, Optional
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import get_output_dir

init(autoreset=True)

IMAGE_URL_TO_CHECK = "https://moodin.mipoli.co/imgmooact/forocolaborativo.jpg"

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
    "course_id", "course_name", "discussion_title",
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
    def __init__(self):
        if not config.validate():
            sys.exit(1)

        self.client = CanvasClient()
        self.API_URL = config.CANVAS_API_URL.rstrip("/")
        self.resultados: List[Dict] = []
        self.df_cursos = None
        self.course_ids: List[int] = []

        self.actividades_deseadas = [
            "Foro: Desarrollo del trabajo - Escenarios 3, 4 y 5",
            "Foro: Unidad 2 - Semana 3 y 4",
        ]

        self.load_course_data()

    # ── Carga inicial ────────────────────────────────────────────────────────

    def load_course_data(self):
        try:
            base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
            file_path = os.path.join(base_path, "Ciencias_Basicas.xlsx")

            if not os.path.exists(file_path):
                print(Fore.RED + f"❌ No se encontró el archivo {file_path}")
                sys.exit(1)

            self.df_cursos = pd.read_excel(file_path, sheet_name="Foros")
            self.df_cursos = self.df_cursos.dropna(subset=["canvas_course_id"])
            self.course_ids = self.df_cursos["canvas_course_id"].astype(int).tolist()
            print(Fore.GREEN + f"✅ Cargados {len(self.course_ids)} cursos desde el archivo Excel")

        except Exception as e:
            print(Fore.RED + f"❌ Error al cargar datos: {e}")
            sys.exit(1)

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
        url = f"{self.API_URL}/courses/{course_id}/group_categories"
        try:
            r = self.client.session.get(url, timeout=10)
            if r.status_code == 200:
                return {cat["id"]: cat["name"] for cat in r.json()}
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error grupos curso {course_id}: {e}")
        return {}

    def get_assignment_details(self, course_id: int, assignment_id: int) -> Dict:
        if not assignment_id:
            return {}
        url = f"{self.API_URL}/courses/{course_id}/assignments/{assignment_id}"
        try:
            r = self.client.session.get(url, timeout=10)
            if r.status_code == 200:
                d = r.json()
                return {
                    "points_possible":        d.get("points_possible"),
                    "unlock_at":              d.get("unlock_at"),
                    "lock_at":                d.get("lock_at"),
                    "rubric_settings":        d.get("rubric_settings"),
                    "rubric":                 d.get("rubric"),
                    "use_rubric_for_grading": d.get("use_rubric_for_grading", False),
                }
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error tarea {assignment_id}: {e}")
        return {
            "points_possible": None, "unlock_at": None, "lock_at": None,
            "rubric_settings": None, "rubric": None, "use_rubric_for_grading": False,
        }

    def get_course_settings(self, course_id: int) -> Dict:
        url = f"{self.API_URL}/courses/{course_id}/settings"
        try:
            r = self.client.session.get(url, timeout=10)
            if r.status_code == 200:
                d = r.json()
                return {
                    "filter_speed_grader_by_student_group":
                        d.get("filter_speed_grader_by_student_group", False),
                }
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error config curso {course_id}: {e}")
        return {"filter_speed_grader_by_student_group": False}

    def get_discussion_by_title(self, course_id: int, title: str) -> Optional[Dict]:
        url = f"{self.API_URL}/courses/{course_id}/discussion_topics?per_page=100"
        try:
            r = self.client.session.get(url, timeout=10)
            if r.status_code == 200:
                for d in r.json():
                    if d.get("title") == title:
                        return d
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error buscando foro en curso {course_id}: {e}")
        return None

    # ── Análisis de contenido ────────────────────────────────────────────────

    def resolve_rubric_association_id(self, course_id: int, rubric_id: int,
                                       assignment_id: Optional[int] = None) -> Optional[int]:
        """
        Resuelve el ID real de la RubricAssociation a partir del ID de la rúbrica.

        rubric_settings.id (en GET /assignments/:id) es el ID de la Rubric,
        NO de la RubricAssociation — por eso PUT /rubric_associations/:id con
        ese valor devuelve 404.

        GET /courses/:course_id/rubrics/:rubric_id?include[]=associations
        requiere permisos de gestión de rúbricas (403 con un token de
        profesor/TA normal), así que en su lugar listamos las asociaciones
        del curso:

            GET /courses/:course_id/rubric_associations

        y filtramos por la rúbrica y el assignment buscados.
        """
        if not rubric_id:
            return None

        url = f"{self.API_URL}/courses/{course_id}/rubric_associations"
        try:
            r = self.client.session.get(url, timeout=10)
            if r.status_code != 200:
                return None

            associations = r.json() or []
            for assoc in associations:
                if assoc.get("rubric_id") != rubric_id:
                    continue
                if assoc.get("association_type") != "Assignment":
                    continue
                if assignment_id and assoc.get("association_id") != assignment_id:
                    continue
                return assoc.get("id")
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"❌ Error resolviendo rubric_association_id "
                             f"(rúbrica {rubric_id}, curso {course_id}): {e}")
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

    def update_discussion_settings(self, course_id: int, disc_id: int, settings: Dict) -> bool:
        url = f"{self.API_URL}/courses/{course_id}/discussion_topics/{disc_id}"
        try:
            r = self.client.session.put(url, json=settings, timeout=10)
            if r.status_code == 200:
                kv = ", ".join(f"{k}={v}" for k, v in settings.items())
                print(Fore.YELLOW + f"    ↳ Curso {course_id}: {kv}")
                return True
            print(Fore.RED + f"    ↳ Curso {course_id}: HTTP {r.status_code}")
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"    ↳ Curso {course_id}: {e}")
        return False

    def update_assignment_settings(self, course_id: int, asgn_id: int, settings: Dict) -> bool:
        url = f"{self.API_URL}/courses/{course_id}/assignments/{asgn_id}"
        try:
            r = self.client.session.put(url, json={"assignment": settings}, timeout=10)
            if r.status_code == 200:
                kv = ", ".join(f"{k}={v}" for k, v in settings.items())
                print(Fore.YELLOW + f"    ↳ Tarea {asgn_id} / Curso {course_id}: {kv}")
                return True
            print(Fore.RED + f"    ↳ Tarea {asgn_id}: HTTP {r.status_code}")
        except requests.exceptions.RequestException as e:
            print(Fore.RED + f"    ↳ Tarea {asgn_id}: {e}")
        return False

    # ── Opción 1 — Leer configuración ───────────────────────────────────────

    def read_forum_configuration(self):
        print(Fore.CYAN + "\n" + "=" * 60)
        print(Fore.CYAN + "📖 LEYENDO CONFIGURACIÓN DE FOROS")
        print(Fore.CYAN + "=" * 60)

        self.resultados = []

        for course_id in self.course_ids:
            try:
                course_name = self.df_cursos.loc[
                    self.df_cursos["canvas_course_id"] == course_id, "course_name"
                ].values[0]

                group_cats    = self.get_all_group_categories(course_id)
                course_config = self.get_course_settings(course_id)

                url = f"{self.API_URL}/courses/{course_id}/discussion_topics?per_page=100"
                r   = self.client.session.get(url, timeout=10)

                if r.status_code != 200:
                    print(Fore.RED + f"❌ Curso {course_id} — HTTP {r.status_code}")
                    continue

                for disc in r.json():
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
                        estado = "Correcto" if group_name == "SUBGRUPOS" else f"Asociado a: {group_name}"
                    else:
                        group_name = ""
                        estado = "No es grupal"

                    self.resultados.append({
                        "course_id":               course_id,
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
                        "rubric_association_id":   rubric_info["rubric_association_id"],
                        "rubric_title":            rubric_info["rubric_title"],
                        "use_rubric_for_grading":  rubric_info["use_rubric_for_grading"],
                        "speedgrader_filter_by_group": course_config["filter_speed_grader_by_student_group"],
                        "has_pdf":                 pdf_info["has_pdf"],
                        "pdf_source":              pdf_info["pdf_source"],
                        "pdf_references":          pdf_info["pdf_references"],
                        "has_imagen_institucional": has_image,
                    })

                print(Fore.GREEN + f"✅ {course_id} — {course_name}")

            except Exception as e:
                print(Fore.RED + f"❌ Error procesando curso {course_id}: {e}")

        print(Fore.CYAN + f"\n📊 {len(self.resultados)} foros encontrados en {len(self.course_ids)} cursos")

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

        ts       = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"reporte_foros_{ts}.xlsx"
        ruta     = get_output_dir(__file__) / filename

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

            url = f"{self.API_URL}/courses/{course_id}/settings"
            try:
                r = self.client.session.put(
                    url, json={"filter_speed_grader_by_student_group": True}, timeout=10)
                if r.status_code == 200:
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

            # rubric_association_id viene de rubric_settings.id en la respuesta
            # del assignment (GET /assignments/:id). Canvas expone ahí el ID de
            # la RubricAssociation, que es el objeto que controla use_for_grading.
            assoc_id = res.get("rubric_association_id")
            if not assoc_id:
                errores += 1
                print(Fore.RED + f"  ❌ Sin rubric_association_id en memoria — "
                                 f"curso {course_id}. Vuelve a ejecutar Opción 1.")
                continue

            if res.get("use_rubric_for_grading") == action:
                omitidos += 1
                continue

            print(Fore.WHITE + f"  {course_id} — {res['discussion_title'][:55]}")

            # Endpoint correcto: PUT /rubric_associations/:assoc_id
            # Campo correcto en el body: "use_for_grading" (≠ "use_rubric_for_grading")
            url     = f"{self.API_URL}/courses/{course_id}/rubric_associations/{assoc_id}"
            payload = {"rubric_association": {"use_for_grading": action}}

            try:
                r = self.client.session.put(url, json=payload, timeout=10)
                if r.status_code == 200:
                    cambios += 1
                    res["use_rubric_for_grading"] = action
                    print(Fore.YELLOW + f"    ↳ Asociación {assoc_id}: use_for_grading={action}")
                else:
                    errores += 1
                    try:
                        err_detail = r.json()
                    except Exception:
                        err_detail = r.text[:300]
                    print(Fore.RED + f"    ↳ HTTP {r.status_code} — {err_detail}")
            except requests.exceptions.RequestException as e:
                errores += 1
                print(Fore.RED + f"    ↳ Error de conexión: {e}")

        print(Fore.GREEN + f"\n✅ Rúbrica {label} en {cambios} foros | "
                           f"Omitidos: {omitidos} | Errores: {errores}")

    # ── Menú ─────────────────────────────────────────────────────────────────

    def show_menu(self):
        estado = (Fore.GREEN + f"({len(self.resultados)} foros cargados)"
                  if self.resultados else Fore.YELLOW + "(sin datos — ejecuta opción 1)")
        print(Fore.CYAN + Style.BRIGHT + "\n" + "=" * 60)
        print(Fore.CYAN + Style.BRIGHT + "  🎯 GESTOR DE FOROS CANVAS")
        print(Fore.CYAN + Style.BRIGHT + "=" * 60)
        print(f"  Estado: {estado}")
        print(Fore.CYAN + "-" * 60)
        print(Fore.WHITE + "  1. 📖 Leer configuración de los cursos")
        print(Fore.WHITE + "  2. 👥 Asociar foros a SUBGRUPOS")
        print(Fore.WHITE + "  3. 📌 Fijar foros (pinned)")
        print(Fore.WHITE + "  4. 📊 Generar informe (.xlsx)")
        print(Fore.WHITE + "  5. 🎯 Activar SpeedGrader filtrado por grupo")
        print(Fore.WHITE + "  6. 🌐 Publicar / Despublicar foros")
        print(Fore.WHITE + "  7. 📝 Activar / Desactivar rúbrica para calificar")
        print(Fore.WHITE + "  8. 🚪 Salir")
        print(Fore.CYAN + "=" * 60)

    def run(self):
        dispatch = {
            "1": self.read_forum_configuration,
            "2": self.associate_subgroups,
            "3": self.pin_forums,
            "4": self.generate_report,
            "5": self.enable_speedgrader_filter,
            "6": self.toggle_publish_forums,
            "7": self.toggle_rubric_for_grading,
        }

        while True:
            self.show_menu()
            try:
                opcion = input(Fore.MAGENTA + "\n🔸 Selecciona (1-8): ").strip()
                if opcion == "8":
                    print(Fore.GREEN + "\n👋 ¡Hasta luego!")
                    break
                elif opcion in dispatch:
                    dispatch[opcion]()
                else:
                    print(Fore.RED + "❌ Opción no válida. Elige del 1 al 8.")

                input(Fore.YELLOW + "\n⏸️  Presiona Enter para continuar...")

            except KeyboardInterrupt:
                print(Fore.YELLOW + "\n\n⚠️  Programa interrumpido.")
                break
            except Exception as e:
                print(Fore.RED + f"❌ Error inesperado: {e}")
                input(Fore.YELLOW + "⏸️  Presiona Enter para continuar...")


if __name__ == "__main__":
    try:
        manager = CanvasForumManager()
        manager.run()
    except Exception as e:
        print(Fore.RED + f"❌ Error al inicializar: {e}")
        input("Presiona Enter para salir...")
#!/usr/bin/env python3
"""
Script de matriculación/desmatriculación masiva de DOCENTES en Canvas LMS,
a partir del Excel "Matriculación de docentes en Canvas.xlsx".

A diferencia de 00_enrollment.py (que recibe IDs de Canvas listos para usar),
este Excel usa identificadores de negocio que hay que resolver contra Canvas:
- PIDM  -> sis_user_id del usuario en Canvas.
- PERIODO + PARTE PERIODO -> term_id de terms.csv -> canvas_term_id.
- NRC   -> último segmento del sis_course_id de un curso de ese término
           (ej. sis_course_id "CSC-51088-202630-S2-10963" -> NRC "10963").

El Excel de origen NUNCA se modifica (es compartido por OneDrive y otra
persona lo edita a mano); este script solo lee.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import getpass
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

# La consola de Windows por defecto (cp1252/cp850) no puede codificar los
# emojis usados en los mensajes; se fuerza UTF-8 para que no truene fuera de
# una terminal ya configurada en UTF-8 (p.ej. al ejecutar el .exe empaquetado).
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Empaquetado como .exe (PyInstaller), canvas_toolkit ya viaja embebido en el
# bundle y no hace falta (ni es válido) tocar sys.path con rutas del repo.
FROZEN = getattr(sys, "frozen", False)
if not FROZEN:
    sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from canvas_toolkit import config, CanvasClient, CanvasAPIError
from canvas_toolkit.io_utils import load_excel, validate_columns, generate_timestamp, save_excel

init(autoreset=True)

# En modo .exe, todo (script, Excel, terms.csv, reportes) vive junto al
# ejecutable; en modo fuente, junto al .py dentro del repo.
SCRIPT_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent

if FROZEN:
    OUTPUT_DIR = SCRIPT_DIR / "resultados"
else:
    PROJECT_ROOT = SCRIPT_DIR.parents[3]
    OUTPUT_DIR = PROJECT_ROOT / "data" / "01_massive_enrollment" / "00_docentes"

# El Excel/CSV de origen viven en la misma carpeta que este script (o que el
# .exe). La ruta es configurable vía variable de entorno por si cambia la
# ubicación.
DOCENTES_SOURCE_DIR = Path(os.getenv("DOCENTES_SOURCE_DIR", str(SCRIPT_DIR)))
EXCEL_FILE = DOCENTES_SOURCE_DIR / "data_docentes.xlsx"
TERMS_FILE = DOCENTES_SOURCE_DIR / "terms.csv"
SHEET_NAME = "Docentes"
TEACHER_ROLE_ID = 4
# Sale de la configuracion (CANVAS_ACCOUNT_ID, por defecto "1") y no de un 1
# escrito a mano: si algun dia se opera sobre otra cuenta, este script se
# quedaba apuntando a la vieja mientras los demas ya usaban la nueva.
ACCOUNT_ID = config.CANVAS_ACCOUNT_ID

REQUIRED_COLUMNS = ["Matricular", "PERIODO", "PARTE PERIODO", "NRC", "PIDM"]
ESTADO_COLUMN = "ESTADO DE MATRICULACIÓN EN CANVAS"

BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def cargar_terms(terms_file: Path) -> Dict[str, int]:
    """Carga terms.csv y devuelve un dict term_id -> canvas_term_id."""
    df = pd.read_csv(terms_file, encoding="utf-8")
    mapping: Dict[str, int] = {}
    for _, row in df.iterrows():
        term_id = row.get("term_id")
        canvas_term_id = row.get("canvas_term_id")
        if pd.isna(term_id) or pd.isna(canvas_term_id):
            continue
        mapping[str(term_id).strip()] = int(canvas_term_id)
    return mapping


class DocenteResolver:
    """Resuelve identificadores de negocio (PIDM, PERIODO/NRC) a IDs de Canvas."""

    def __init__(self, client: CanvasClient, terms_map: Dict[str, int]):
        self.client = client
        self.terms_map = terms_map
        self._cursos_por_term: Dict[int, Dict[str, int]] = {}
        self._usuarios_por_pidm: Dict[str, Optional[int]] = {}

    def resolver_canvas_term_id(self, periodo: str, parte_periodo: str) -> Tuple[Optional[int], Optional[str]]:
        term_id = f"{periodo}-{parte_periodo}"
        canvas_term_id = self.terms_map.get(term_id)
        if canvas_term_id is None:
            return None, f"term_id '{term_id}' no encontrado en terms.csv"
        return canvas_term_id, None

    def _cursos_del_term(self, canvas_term_id: int) -> Dict[str, int]:
        """Indexa (con caché) los cursos de un canvas_term_id por NRC (último
        segmento del sis_course_id)."""
        if canvas_term_id in self._cursos_por_term:
            return self._cursos_por_term[canvas_term_id]

        indice: Dict[str, int] = {}
        cursos = self.client.paginate(
            f"accounts/{ACCOUNT_ID}/courses",
            params={"enrollment_term_id": canvas_term_id, "per_page": 100},
            operation=f"Listar cursos del término {canvas_term_id}",
        )
        for curso in cursos:
            sis_course_id = curso.get("sis_course_id")
            if not sis_course_id:
                continue
            nrc = sis_course_id.rsplit("-", 1)[-1]
            indice[nrc] = curso["id"]

        self._cursos_por_term[canvas_term_id] = indice
        return indice

    def resolver_course_id(self, canvas_term_id: int, nrc: str) -> Tuple[Optional[int], Optional[str]]:
        indice = self._cursos_del_term(canvas_term_id)
        course_id = indice.get(str(nrc))
        if course_id is None:
            return None, f"NRC '{nrc}' no encontrado entre los cursos del término {canvas_term_id}"
        return course_id, None

    def resolver_user_id(self, pidm: str) -> Tuple[Optional[int], Optional[str]]:
        pidm = str(pidm)
        if pidm in self._usuarios_por_pidm:
            user_id = self._usuarios_por_pidm[pidm]
        else:
            response = self.client.get(
                f"users/sis_user_id:{pidm}",
                operation=f"Resolver PIDM {pidm} a usuario Canvas",
            )
            user_id = response["id"] if response else None
            self._usuarios_por_pidm[pidm] = user_id

        if user_id is None:
            return None, f"PIDM '{pidm}' no corresponde a ningún usuario en Canvas"
        return user_id, None


class EnrollmentManager:
    """Operaciones de matriculación/desmatriculación contra la API de Canvas."""

    def __init__(self, client: CanvasClient):
        self.client = client

    def get_user_enrollments(self, course_id: int, user_id: int) -> List[Dict[str, Any]]:
        response = self.client.get(
            f"courses/{course_id}/enrollments",
            params={"user_id": user_id},
            operation=f"Consultar matriculaciones usuario {user_id} en curso {course_id}",
        )
        return response or []

    def enroll_user(self, course_id: int, user_id: int, role_id: int,
                     enrollment_state: str = "active") -> Optional[Dict[str, Any]]:
        data = {
            "enrollment[user_id]": user_id,
            "enrollment[enrollment_state]": enrollment_state,
            "enrollment[role_id]": role_id,
        }
        return self.client.post(
            f"courses/{course_id}/enrollments", data=data,
            operation=f"Matricular usuario {user_id} en curso {course_id}",
        )

    def unenroll_user(self, course_id: int, user_id: int) -> bool:
        """Desmatricula a un usuario concluyendo TODAS sus matriculaciones.

        Usa task=conclude (recuperable): el usuario pierde el acceso pero se
        conservan sus calificaciones e historial, y puede reactivarse. NO se
        usa task=delete, que borra la matrícula y las notas de forma
        irreversible."""
        enrollments = self.get_user_enrollments(course_id, user_id)

        if not enrollments:
            print(Fore.YELLOW + f"      ℹ️  Usuario {user_id} no está matriculado en el curso {course_id}")
            return True

        exitosas = 0
        for enr in enrollments:
            enrollment_id = enr["id"]
            response = self.client.delete(
                f"courses/{course_id}/enrollments/{enrollment_id}",
                params={"task": "conclude"},
                operation=f"Concluir matrícula del usuario {user_id} (enrollment {enrollment_id})",
            )
            if response and response.get("success"):
                exitosas += 1
                print(Fore.YELLOW + f"      ↳ Matriculación {enrollment_id} concluida")
            else:
                print(Fore.RED + f"      ↳ Error concluyendo matriculación {enrollment_id}")

        print(Fore.WHITE + f"      📊 {exitosas}/{len(enrollments)} matriculaciones concluidas")
        return exitosas == len(enrollments)


class DocenteEnrollmentProcessor:
    """Procesa el Excel de matriculación de docentes."""

    def __init__(self, max_retries: int = 3, dry_run: bool = False):
        if not config.validate():
            sys.exit(1)
        self.client = CanvasClient()
        self.manager = EnrollmentManager(self.client)
        self.resolver: Optional[DocenteResolver] = None
        self.max_retries = max_retries
        self.dry_run = dry_run

    def run(self, excel_file: Path, terms_file: Path) -> Dict[str, Any]:
        df = self._cargar_excel(excel_file)
        if df is None:
            return self._empty_results()

        try:
            terms_map = cargar_terms(terms_file)
        except Exception as e:
            print(Fore.RED + f"❌ Error al leer terms.csv: {e}")
            return self._empty_results()

        self.resolver = DocenteResolver(self.client, terms_map)

        filas = list(df.iterrows())
        modo = "🧪 SIMULACIÓN (dry-run)" if self.dry_run else "🚀 EJECUCIÓN REAL"
        titulo(f"{modo} — {len(filas)} operaciones desde {excel_file.name}")

        results = self._empty_results()
        results["total_processed"] = len(filas)

        barra = tqdm(filas, desc="Procesando", unit="fila",
                      bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")

        for index, row in barra:
            fila = index + 2
            self._procesar_fila(fila, row, results)

        barra.close()

        self._print_summary(results)
        self._guardar_reportes(results)

        return results

    # ── Carga y validación de archivo ───────────────────────────────────

    def _cargar_excel(self, excel_file: Path):
        if not excel_file.exists():
            print(Fore.RED + f"❌ No se encontró el archivo: {excel_file}")
            return None

        try:
            df = load_excel(excel_file, sheet_name=SHEET_NAME)
        except Exception as e:
            print(Fore.RED + f"❌ Error al leer el archivo Excel: {e}")
            return None

        df = df.dropna(how="all")

        missing = validate_columns(df, REQUIRED_COLUMNS)
        if missing:
            print(Fore.RED + f"❌ Columnas requeridas faltantes: {missing}")
            return None

        return df

    # ── Procesamiento por fila ──────────────────────────────────────────

    def _procesar_fila(self, fila: int, row, results: Dict[str, Any]) -> None:
        action, periodo, parte_periodo, nrc, pidm, estado_actual = self._parse_row(row)

        if estado_actual:
            results["already_processed"] += 1
            results["processed_operations"].append({
                "row": fila, "action": "—", "pidm": pidm, "nrc": nrc, "periodo": f"{periodo}-{parte_periodo}",
                "canvas_term_id": None, "course_id": None, "user_id": None,
                "success": None, "error": None,
            })
            tqdm.write(Fore.WHITE + f"➖ Fila {fila}: ya tiene estado '{estado_actual}' — se omite")
            return

        if action is None:
            results["skipped_rows"] += 1
            results["errors"].append(f"Fila {fila}: columna 'Matricular' inválida (debe ser 0 o 1)")
            results["processed_operations"].append({
                "row": fila, "action": "—", "pidm": pidm, "nrc": nrc, "periodo": None,
                "canvas_term_id": None, "course_id": None, "user_id": None,
                "success": False, "error": "Columna 'Matricular' inválida",
            })
            tqdm.write(Fore.YELLOW + f"⚠️  Fila {fila}: datos inválidos — se omite")
            return

        label = "matriculación" if action == 1 else "desmatriculación"
        icono = "📥" if action == 1 else "📤"
        tqdm.write(Fore.CYAN + f"\n{icono} Fila {fila} — {label}: PIDM {pidm} / NRC {nrc} / periodo {periodo}-{parte_periodo}")

        # Resolución de identificadores de negocio a IDs de Canvas.
        # Un CanvasAPIError aquí (p.ej. fallo paginando los cursos del término)
        # marca la fila como fallida en vez de tumbar el lote completo.
        try:
            canvas_term_id, motivo = self.resolver.resolver_canvas_term_id(periodo, parte_periodo)
            course_id = user_id = None
            if canvas_term_id is not None:
                course_id, motivo = self.resolver.resolver_course_id(canvas_term_id, nrc)
            if motivo is None:
                user_id, motivo = self.resolver.resolver_user_id(pidm)
        except CanvasAPIError as e:
            canvas_term_id = course_id = user_id = None
            motivo = f"Error de la API de Canvas resolviendo la fila: {e}"

        if motivo is not None:
            results["skipped_rows"] += 1
            results["errors"].append(f"Fila {fila}: {motivo}")
            results["processed_operations"].append({
                "row": fila, "action": label, "pidm": pidm, "nrc": nrc, "periodo": f"{periodo}-{parte_periodo}",
                "canvas_term_id": canvas_term_id, "course_id": course_id, "user_id": user_id,
                "success": False, "error": motivo,
            })
            tqdm.write(Fore.RED + f"   ⛔ {motivo} — fila omitida")
            return

        if self.dry_run:
            tqdm.write(Fore.MAGENTA + f"   🧪 [SIMULADO] Se realizaría: {label} "
                                       f"(course_id={course_id}, user_id={user_id})")
            op_key = "enrollments" if action == 1 else "unenrollments"
            results[f"successful_{op_key}"] += 1
            results["processed_operations"].append({
                "row": fila, "action": label, "pidm": pidm, "nrc": nrc, "periodo": f"{periodo}-{parte_periodo}",
                "canvas_term_id": canvas_term_id, "course_id": course_id, "user_id": user_id,
                "success": True, "error": None, "simulado": True,
            })
            return

        success, error = self._process_with_retries(action, course_id, user_id)

        op_key = "enrollments" if action == 1 else "unenrollments"
        if success:
            results[f"successful_{op_key}"] += 1
            tqdm.write(Fore.GREEN + f"   ✅ {label.capitalize()} exitosa")
        else:
            results[f"failed_{op_key}"] += 1
            results["errors"].append(f"Fila {fila}: {error}")
            tqdm.write(Fore.RED + f"   ❌ {label.capitalize()} fallida: {error}")

        results["processed_operations"].append({
            "row": fila, "action": label, "pidm": pidm, "nrc": nrc, "periodo": f"{periodo}-{parte_periodo}",
            "canvas_term_id": canvas_term_id, "course_id": course_id, "user_id": user_id,
            "success": success, "error": error,
        })

    def _parse_row(self, row):
        try:
            action = int(row["Matricular"])
            if action not in (0, 1):
                action = None
        except (KeyError, ValueError, TypeError):
            action = None

        periodo = str(row.get("PERIODO", "")).strip()
        parte_periodo = str(row.get("PARTE PERIODO", "")).strip()
        nrc = str(row.get("NRC", "")).strip()
        pidm = str(row.get("PIDM", "")).strip()

        estado_raw = row.get(ESTADO_COLUMN)
        estado_actual = "" if pd.isna(estado_raw) else str(estado_raw).strip()

        # pandas puede leer enteros como float (ej. "202630.0"); se normaliza
        periodo = periodo[:-2] if periodo.endswith(".0") else periodo
        nrc = nrc[:-2] if nrc.endswith(".0") else nrc
        pidm = pidm[:-2] if pidm.endswith(".0") else pidm

        return action, periodo, parte_periodo, nrc, pidm, estado_actual

    def _process_with_retries(self, action: int, course_id: int, user_id: int) -> Tuple[bool, Optional[str]]:
        for attempt in range(self.max_retries):
            try:
                if action == 1:
                    result = self.manager.enroll_user(course_id, user_id, TEACHER_ROLE_ID)
                    if result:
                        return True, None
                    error = "Sin respuesta válida de la API"
                else:
                    if self.manager.unenroll_user(course_id, user_id):
                        return True, None
                    error = "No se pudieron eliminar todas las matriculaciones"
            except Exception as e:
                error = str(e)

            if attempt < self.max_retries - 1:
                espera = 2 ** attempt
                tqdm.write(Fore.YELLOW + f"      ⏳ Reintentando en {espera}s "
                                          f"(intento {attempt + 1}/{self.max_retries})...")
                time.sleep(espera)

        return False, error

    # ── Resultados ───────────────────────────────────────────────────────

    @staticmethod
    def _empty_results() -> Dict[str, Any]:
        return {
            "total_processed": 0,
            "successful_enrollments": 0,
            "successful_unenrollments": 0,
            "failed_enrollments": 0,
            "failed_unenrollments": 0,
            "skipped_rows": 0,
            "already_processed": 0,
            "errors": [],
            "processed_operations": [],
        }

    def _print_summary(self, results: Dict[str, Any]) -> None:
        modo = " (simulado)" if self.dry_run else ""
        titulo(f"📊 RESUMEN DE MATRICULACIÓN DE DOCENTES{modo}")

        total = results["total_processed"]
        exitosas = results["successful_enrollments"] + results["successful_unenrollments"]
        fallidas = results["failed_enrollments"] + results["failed_unenrollments"]
        omitidas = results["skipped_rows"]

        def fila_resumen(icono: str, etiqueta: str, valor: int, color) -> None:
            print(color + f"  {icono}  {etiqueta:<32} {valor}")

        fila_resumen("📋", "Total procesado", total, Fore.WHITE)
        fila_resumen("📥", "Matriculaciones exitosas", results["successful_enrollments"], Fore.GREEN)
        fila_resumen("📤", "Desmatriculaciones exitosas", results["successful_unenrollments"], Fore.GREEN)
        fila_resumen("❌", "Matriculaciones fallidas", results["failed_enrollments"], Fore.RED)
        fila_resumen("❌", "Desmatriculaciones fallidas", results["failed_unenrollments"], Fore.RED)
        fila_resumen("⚠️ ", "Filas omitidas", omitidas, Fore.YELLOW)
        fila_resumen("➖", "Ya matriculadas/procesadas", results["already_processed"], Fore.WHITE)

        if total:
            pct_exito = (exitosas / total) * 100
            barra_len = 30
            llenas = int(barra_len * exitosas // total)
            barra_visual = "█" * llenas + "░" * (barra_len - llenas)
            color_pct = Fore.GREEN if pct_exito >= 90 else Fore.YELLOW if pct_exito >= 60 else Fore.RED
            print(Fore.CYAN + "\n  Tasa de éxito:")
            print(color_pct + f"  {barra_visual} {pct_exito:.1f}%")

        if results["errors"]:
            print(Fore.RED + f"\n  ❌ Errores encontrados ({len(results['errors'])}):")
            for error in results["errors"][:5]:
                print(Fore.RED + f"     - {error}")
            if len(results["errors"]) > 5:
                print(Fore.RED + f"     ... y {len(results['errors']) - 5} errores más")

        print(Fore.CYAN + BAR)

    def _guardar_reportes(self, results: Dict[str, Any]) -> None:
        timestamp = generate_timestamp()
        sufijo = "_simulado" if self.dry_run else ""

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        xlsx_path = OUTPUT_DIR / f"matriculaciones_docentes_resultados_{timestamp}{sufijo}.xlsx"
        self._save_results_excel(results, xlsx_path)

        print(Fore.GREEN + f"📊 Reporte de Excel:  {xlsx_path}")

    @staticmethod
    def _save_results_excel(results: Dict[str, Any], output_file: Path) -> None:
        try:
            data = [{
                "Fila": op["row"],
                "Acción": op["action"],
                "PIDM": op["pidm"],
                "NRC": op["nrc"],
                "Periodo": op["periodo"],
                "Canvas_Term_ID": op["canvas_term_id"],
                "Course_ID": op["course_id"],
                "User_ID": op["user_id"],
                "Resultado": "Omitido" if op["success"] is None else ("Éxito" if op["success"] else "Fallo"),
                "Simulado": "Sí" if op.get("simulado") else "No",
                "Error": op.get("error") or "",
            } for op in results["processed_operations"]]

            save_excel(data, output_file, sheet_name="Resultados")
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar reporte de Excel: {e}")


def solicitar_token_si_falta() -> None:
    """Si no hay token de Canvas en el entorno/.env, lo pide por consola
    (oculto, como una contraseña) y opcionalmente lo guarda en el .env
    de la carpeta del ejecutable para no volver a pedirlo."""
    if config.get_access_token():
        return

    print(Fore.YELLOW + "\nNo se encontró un token de acceso a Canvas configurado.")
    token = getpass.getpass(
        Fore.YELLOW + "Pega tu token de acceso a Canvas (no se mostrará en pantalla): " + Style.RESET_ALL
    ).strip()
    if not token:
        return

    os.environ["ACCESS_TOKEN"] = token

    if FROZEN:
        guardar = input(Fore.YELLOW + "¿Guardar este token en .env para no pedirlo la próxima vez? (s/n): "
                                       + Style.RESET_ALL).strip().lower()
        if guardar in ("s", "si", "sí", "y", "yes"):
            env_file = SCRIPT_DIR / ".env"
            env_file.write_text(f"ACCESS_TOKEN={token}\n", encoding="utf-8")
            print(Fore.GREEN + f"Token guardado en {env_file}")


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


def main():
    print(Fore.CYAN + Style.BRIGHT + "\n🎓 Canvas LMS — Matriculación Masiva de Docentes")
    print(Fore.CYAN + BAR)

    solicitar_token_si_falta()
    dry_run = preguntar_modo()

    processor = DocenteEnrollmentProcessor(max_retries=3, dry_run=dry_run)
    processor.run(EXCEL_FILE, TERMS_FILE)

    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
    finally:
        if FROZEN:
            input(Fore.WHITE + "\nPresiona Enter para salir...")

#!/usr/bin/env python3
"""
Script de matriculación/desmatriculación masiva en Canvas LMS desde un archivo Excel.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from colorama import Fore, Style, init
from tqdm import tqdm

# parents[3] = raíz del proyecto (scripts/03_users/01_enrollments está a 3 niveles).
# Redundante si canvas_toolkit está instalado con `pip install -e .`.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import load_excel, validate_columns, generate_timestamp, save_excel, get_output_dir

init(autoreset=True)

REQUIRED_COLUMNS = ["Matriculación", "role", "id_user", "url_course"]
EXCEL_FILE = Path(__file__).resolve().parent / "matriculaciones.xlsx"

BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


class EnrollmentManager:
    """Operaciones de matriculación/desmatriculación contra la API de Canvas."""

    def __init__(self):
        if not config.validate():
            sys.exit(1)
        self.client = CanvasClient()
        self._cursos_validados: Dict[int, bool] = {}
        self._usuarios_validados: Dict[int, bool] = {}

    # ── Validación previa ────────────────────────────────────────────────

    def curso_existe(self, course_id: int) -> bool:
        """Verifica (con caché) que el curso exista y sea accesible."""
        if course_id in self._cursos_validados:
            return self._cursos_validados[course_id]

        response = self.client.get(f"courses/{course_id}", operation=f"Verificar curso {course_id}")
        existe = response is not None
        self._cursos_validados[course_id] = existe
        return existe

    def usuario_existe(self, user_id: int) -> bool:
        """Verifica (con caché) que el usuario exista y sea accesible."""
        if user_id in self._usuarios_validados:
            return self._usuarios_validados[user_id]

        response = self.client.get(f"users/{user_id}", operation=f"Verificar usuario {user_id}")
        existe = response is not None
        self._usuarios_validados[user_id] = existe
        return existe

    # ── Operaciones ──────────────────────────────────────────────────────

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


class MassiveEnrollmentProcessor:
    """Procesa un archivo Excel de matriculaciones/desmatriculaciones masivas."""

    def __init__(self, max_retries: int = 3, dry_run: bool = False):
        self.manager = EnrollmentManager()
        self.max_retries = max_retries
        self.dry_run = dry_run

    def run(self, excel_file: Path) -> Dict[str, Any]:
        df = self._cargar_excel(excel_file)
        if df is None:
            return self._empty_results()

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
            df = load_excel(excel_file)
        except Exception as e:
            print(Fore.RED + f"❌ Error al leer el archivo Excel: {e}")
            return None

        missing = validate_columns(df, REQUIRED_COLUMNS)
        if missing:
            print(Fore.RED + f"❌ Columnas requeridas faltantes: {missing}")
            return None

        return df

    # ── Procesamiento por fila ──────────────────────────────────────────

    def _procesar_fila(self, fila: int, row, results: Dict[str, Any]) -> None:
        action, role_id, user_id, course_id = self._parse_row(row)

        if action is None or any(v is None for v in (role_id, user_id, course_id)):
            results["skipped_rows"] += 1
            results["errors"].append(f"Fila {fila}: datos inválidos")
            results["processed_operations"].append({
                "row": fila, "action": "—", "user_id": None, "course_id": None,
                "role_id": None, "success": False, "error": "Datos inválidos",
            })
            tqdm.write(Fore.YELLOW + f"⚠️  Fila {fila}: datos inválidos — se omite")
            return

        label = "matriculación" if action == 1 else "desmatriculación"
        icono = "📥" if action == 1 else "📤"
        tqdm.write(Fore.CYAN + f"\n{icono} Fila {fila} — {label}: usuario {user_id} / curso {course_id}"
                                + (f" / rol {role_id}" if action == 1 else ""))

        # Validación previa de existencia de curso/usuario
        valido, motivo = self._validar_existencia(course_id, user_id)
        if not valido:
            results["skipped_rows"] += 1
            results["errors"].append(f"Fila {fila}: {motivo}")
            results["processed_operations"].append({
                "row": fila, "action": label, "user_id": user_id, "course_id": course_id,
                "role_id": role_id, "success": False, "error": motivo,
            })
            tqdm.write(Fore.RED + f"   ⛔ {motivo} — fila omitida")
            return

        if self.dry_run:
            tqdm.write(Fore.MAGENTA + f"   🧪 [SIMULADO] Se realizaría: {label}")
            op_key = "enrollments" if action == 1 else "unenrollments"
            results[f"successful_{op_key}"] += 1
            results["processed_operations"].append({
                "row": fila, "action": label, "user_id": user_id, "course_id": course_id,
                "role_id": role_id, "success": True, "error": None, "simulado": True,
            })
            return

        success, error = self._process_with_retries(action, course_id, user_id, role_id)

        op_key = "enrollments" if action == 1 else "unenrollments"
        if success:
            results[f"successful_{op_key}"] += 1
            tqdm.write(Fore.GREEN + f"   ✅ {label.capitalize()} exitosa")
        else:
            results[f"failed_{op_key}"] += 1
            results["errors"].append(f"Fila {fila}: {error}")
            tqdm.write(Fore.RED + f"   ❌ {label.capitalize()} fallida: {error}")

        results["processed_operations"].append({
            "row": fila, "action": label, "user_id": user_id,
            "course_id": course_id, "role_id": role_id,
            "success": success, "error": error,
        })

    def _validar_existencia(self, course_id: int, user_id: int) -> Tuple[bool, Optional[str]]:
        """Verifica que el curso y el usuario existan antes de operar."""
        if not self.manager.curso_existe(course_id):
            return False, f"El curso {course_id} no existe o no es accesible con este token"
        if not self.manager.usuario_existe(user_id):
            return False, f"El usuario {user_id} no existe o no es accesible con este token"
        return True, None

    def _parse_row(self, row):
        try:
            action = int(row["Matriculación"])
            if action not in (0, 1):
                return None, None, None, None
        except (KeyError, ValueError, TypeError):
            return None, None, None, None

        try:
            role_id = int(row["role"])
            user_id = int(row["id_user"])
            course_id = int(row["url_course"])
        except (KeyError, ValueError, TypeError):
            return action, None, None, None

        return action, role_id, user_id, course_id

    def _process_with_retries(self, action: int, course_id: int, user_id: int,
                               role_id: int) -> Tuple[bool, Optional[str]]:
        for attempt in range(self.max_retries):
            try:
                if action == 1:
                    result = self.manager.enroll_user(course_id, user_id, role_id)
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
            "errors": [],
            "processed_operations": [],
        }

    def _print_summary(self, results: Dict[str, Any]) -> None:
        modo = " (simulado)" if self.dry_run else ""
        titulo(f"📊 RESUMEN DE MATRICULACIÓN MASIVA{modo}")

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

        xlsx_path = get_output_dir(__file__) / f"matriculaciones_resultados_{timestamp}{sufijo}.xlsx"
        self._save_results_excel(results, xlsx_path)

        print(Fore.GREEN + f"📊 Reporte de Excel:  {xlsx_path}")

    @staticmethod
    def _save_results_txt(results: Dict[str, Any], output_file: Path) -> None:
        try:
            with open(output_file, "w", encoding="utf-8") as f:
                f.write("RESULTADOS DE MATRICULACIÓN MASIVA\n")
                f.write("=" * 50 + "\n\n")
                f.write(f"Total procesado: {results['total_processed']}\n")
                f.write(f"Matriculaciones exitosas: {results['successful_enrollments']}\n")
                f.write(f"Desmatriculaciones exitosas: {results['successful_unenrollments']}\n")
                f.write(f"Matriculaciones fallidas: {results['failed_enrollments']}\n")
                f.write(f"Desmatriculaciones fallidas: {results['failed_unenrollments']}\n")
                f.write(f"Filas omitidas: {results['skipped_rows']}\n\n")

                if results["errors"]:
                    f.write("ERRORES:\n" + "-" * 20 + "\n")
                    for error in results["errors"]:
                        f.write(f"- {error}\n")
                    f.write("\n")

                f.write("OPERACIONES PROCESADAS:\n" + "-" * 30 + "\n")
                for op in results["processed_operations"]:
                    status = "✅ ÉXITO" if op["success"] else "❌ FALLO"
                    f.write(f"Fila {op['row']}: {op['action'].upper()} - "
                            f"Usuario {op['user_id']} en Curso {op['course_id']} - {status}\n")
                    if not op["success"] and op.get("error"):
                        f.write(f"  Error: {op['error']}\n")
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar reporte de texto: {e}")

    @staticmethod
    def _save_results_excel(results: Dict[str, Any], output_file: Path) -> None:
        try:
            data = [{
                "Fila": op["row"],
                "Acción": op["action"],
                "Usuario ID": op["user_id"],
                "Curso ID": op["course_id"],
                "Rol ID": op["role_id"],
                "Resultado": "Éxito" if op["success"] else "Fallo",
                "Simulado": "Sí" if op.get("simulado") else "No",
                "Error": op.get("error") or "",
            } for op in results["processed_operations"]]

            save_excel(data, output_file, sheet_name="Resultados")
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar reporte de Excel: {e}")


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
    print(Fore.CYAN + Style.BRIGHT + "\n🎓 Canvas LMS — Matriculación Masiva")
    print(Fore.CYAN + BAR)

    dry_run = preguntar_modo()

    processor = MassiveEnrollmentProcessor(max_retries=3, dry_run=dry_run)
    processor.run(EXCEL_FILE)

    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

#!/usr/bin/env python3
"""
Script de creación masiva de cursos en Canvas LMS desde un archivo Excel,
con copia de contenido desde un curso fuente.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

# parents[3] = raíz del proyecto (scripts/02_courses/01_pregrado_presencial está a 3 niveles).
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient
from canvas_toolkit.io_utils import load_excel, validate_columns, generate_timestamp, save_excel, save_csv

init(autoreset=True)

REQUIRED_COLUMNS = ["ID SIS", "NOMBRE_CURSO", "CURSO CREADO"]
EXCEL_FILE = Path(__file__).resolve().parent / "GruposPorFranja.xlsx"
REPORT_DIR = Path(__file__).resolve().parents[3] / "data" / "02_creación_de_cursos" / "00_pregrado_presencial"

ESTADO_CREADO = "Creado"

BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def _ya_creado(valor: Any) -> bool:
    return str(valor).strip().lower() == ESTADO_CREADO.lower()


class CourseManager:
    """Operaciones de creación de cursos y migración de contenido contra la API de Canvas."""

    def __init__(self):
        if not config.validate():
            sys.exit(1)
        self.client = CanvasClient()
        self._cuentas_validadas: Dict[int, bool] = {}
        self._cursos_validados: Dict[int, bool] = {}

    # ── Validación previa ────────────────────────────────────────────────

    def account_existe(self, account_id: int) -> bool:
        if account_id in self._cuentas_validadas:
            return self._cuentas_validadas[account_id]
        response = self.client.get(f"accounts/{account_id}", operation=f"Verificar cuenta {account_id}")
        existe = response is not None
        self._cuentas_validadas[account_id] = existe
        return existe

    def course_existe(self, course_id: int) -> bool:
        if course_id in self._cursos_validados:
            return self._cursos_validados[course_id]
        response = self.client.get(f"courses/{course_id}", operation=f"Verificar curso {course_id}")
        existe = response is not None
        self._cursos_validados[course_id] = existe
        return existe

    # ── Operaciones ──────────────────────────────────────────────────────

    def crear_curso(self, nombre: str, sis_course_id: Optional[str], account_id: int,
                     term_id: int) -> Optional[Dict[str, Any]]:
        data = {
            "course[name]": nombre,
            "course[course_code]": nombre,
            "course[enroll_me]": "false",
            "course[term_id]": term_id,
            "offer": "true",
        }
        if sis_course_id:
            data["course[sis_course_id]"] = sis_course_id

        return self.client.post(
            f"accounts/{account_id}/courses", data=data,
            operation=f"Crear curso '{nombre}'",
        )

    def migrar_contenido(self, course_id: int, source_course_id: int) -> bool:
        data = {
            "migration_type": "course_copy_importer",
            "settings[source_course_id]": str(source_course_id),
        }
        response = self.client.post(
            f"courses/{course_id}/content_migrations", data=data,
            operation=f"Migrar contenido de {source_course_id} a {course_id}",
        )
        return response is not None


class CourseCreationProcessor:
    """Procesa un archivo Excel de creación masiva de cursos."""

    def __init__(self, max_retries: int = 3, dry_run: bool = False):
        self.manager = CourseManager()
        self.max_retries = max_retries
        self.dry_run = dry_run

    def run(self, excel_file: Path, account_id: int, source_course_id: int, term_id: int) -> Dict[str, Any]:
        df = self._cargar_excel(excel_file)
        if df is None:
            return self._empty_results()

        modo = "🧪 SIMULACIÓN (dry-run)" if self.dry_run else "🚀 EJECUCIÓN REAL"
        titulo(f"{modo} — {len(df)} cursos desde {excel_file.name}")

        print(Fore.BLUE + f"\n🔍 Validando cuenta {account_id} y curso fuente {source_course_id}...")
        if not self.manager.account_existe(account_id):
            print(Fore.RED + f"❌ La cuenta {account_id} no existe o no es accesible con este token")
            return self._empty_results()
        if not self.manager.course_existe(source_course_id):
            print(Fore.RED + f"❌ El curso fuente {source_course_id} no existe o no es accesible con este token")
            return self._empty_results()
        print(Fore.GREEN + "✅ Cuenta y curso fuente verificados")

        filas_pendientes, filas_omitidas = self._separar_filas(df)
        results = self._empty_results()
        results["total_processed"] = len(df)
        results["skipped_already_created"] = len(filas_omitidas)

        if filas_omitidas:
            print(Fore.YELLOW + f"\nℹ️  {len(filas_omitidas)} fila(s) ya marcadas como '{ESTADO_CREADO}' — se omiten")

        if not filas_pendientes:
            print(Fore.YELLOW + "\n⚠️  No hay filas pendientes por procesar")
            self._print_summary(results)
            return results

        barra = tqdm(filas_pendientes, desc="Creando cursos", unit="curso",
                      bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")

        filas_creadas_idx: List[int] = []
        for index, row in barra:
            fila = index + 2
            creado_ok = self._procesar_fila(fila, row, account_id, source_course_id, term_id, results)
            if creado_ok:
                filas_creadas_idx.append(index)

        barra.close()

        if not self.dry_run and filas_creadas_idx:
            self._marcar_filas_creadas(excel_file, df, filas_creadas_idx)

        self._print_summary(results)
        self._guardar_reporte_csv(excel_file, results)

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

    def _separar_filas(self, df) -> Tuple[List[Tuple[int, Any]], List[Tuple[int, Any]]]:
        pendientes, omitidas = [], []
        for item in df.iterrows():
            index, row = item
            if _ya_creado(row.get("CURSO CREADO")):
                omitidas.append(item)
            else:
                pendientes.append(item)
        return pendientes, omitidas

    # ── Procesamiento por fila ──────────────────────────────────────────

    def _procesar_fila(self, fila: int, row, account_id: int, source_course_id: int,
                        term_id: int, results: Dict[str, Any]) -> bool:
        nombre_raw = row.get("NOMBRE_CURSO")
        nombre = str(nombre_raw).strip() if not pd.isna(nombre_raw) else ""
        sis_id_raw = row.get("ID SIS")
        sis_course_id = str(sis_id_raw).strip()[:25] if not pd.isna(sis_id_raw) and str(sis_id_raw).strip() else None

        if not nombre:
            results["skipped_rows"] += 1
            results["errors"].append(f"Fila {fila}: nombre de curso vacío")
            results["processed_operations"].append({
                "row": fila, "sis_id": sis_course_id, "nombre": nombre, "course_id": None,
                "success": False, "migration": False, "error": "Nombre de curso vacío",
            })
            tqdm.write(Fore.YELLOW + f"⚠️  Fila {fila}: nombre de curso vacío — se omite")
            return False

        tqdm.write(Fore.CYAN + f"\n📘 Fila {fila} — {nombre} (SIS: {sis_course_id or '—'})")

        if self.dry_run:
            tqdm.write(Fore.MAGENTA + "   🧪 [SIMULADO] Se crearía el curso y se iniciaría la migración de contenido")
            results["successful_creations"] += 1
            results["successful_migrations"] += 1
            results["processed_operations"].append({
                "row": fila, "sis_id": sis_course_id, "nombre": nombre, "course_id": None,
                "success": True, "migration": True, "error": None, "simulado": True,
            })
            return False

        course, error = self._crear_con_reintentos(nombre, sis_course_id, account_id, term_id)

        if not course:
            results["failed_creations"] += 1
            results["errors"].append(f"Fila {fila}: {error}")
            results["processed_operations"].append({
                "row": fila, "sis_id": sis_course_id, "nombre": nombre, "course_id": None,
                "success": False, "migration": False, "error": error,
            })
            tqdm.write(Fore.RED + f"   ❌ Error al crear curso: {error}")
            return False

        course_id = course.get("id")
        results["successful_creations"] += 1
        tqdm.write(Fore.GREEN + f"   ✅ Curso creado (ID: {course_id})")

        migracion_ok = self.manager.migrar_contenido(course_id, source_course_id)
        if migracion_ok:
            results["successful_migrations"] += 1
            tqdm.write(Fore.GREEN + "   📦 Migración de contenido iniciada")
        else:
            results["failed_migrations"] += 1
            results["errors"].append(f"Fila {fila}: curso {course_id} creado, pero falló la migración de contenido")
            tqdm.write(Fore.RED + "   ❌ Error al iniciar la migración de contenido")

        results["processed_operations"].append({
            "row": fila, "sis_id": sis_course_id, "nombre": nombre, "course_id": course_id,
            "success": True, "migration": migracion_ok, "error": None,
        })
        return True

    def _crear_con_reintentos(self, nombre: str, sis_course_id: Optional[str], account_id: int,
                               term_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        error = None
        for attempt in range(self.max_retries):
            try:
                course = self.manager.crear_curso(nombre, sis_course_id, account_id, term_id)
                if course:
                    return course, None
                error = "Sin respuesta válida de la API"
            except Exception as e:
                error = str(e)
            if attempt < self.max_retries - 1:
                espera = 2 ** attempt
                tqdm.write(Fore.YELLOW + f"      ⏳ Reintentando en {espera}s "
                                          f"(intento {attempt + 1}/{self.max_retries})...")
                time.sleep(espera)
        return None, error

    # ── Persistencia de estado en el Excel ──────────────────────────────

    def _marcar_filas_creadas(self, excel_file: Path, df, filas_creadas_idx: List[int]) -> None:
        try:
            df.loc[filas_creadas_idx, "CURSO CREADO"] = ESTADO_CREADO
            save_excel(df, excel_file)
            print(Fore.GREEN + f"\n📝 Excel actualizado: {len(filas_creadas_idx)} fila(s) marcadas como '{ESTADO_CREADO}'")
        except Exception as e:
            print(Fore.RED + f"❌ Error al actualizar el Excel original: {e}")

    # ── Resultados ───────────────────────────────────────────────────────

    @staticmethod
    def _empty_results() -> Dict[str, Any]:
        return {
            "total_processed": 0,
            "successful_creations": 0,
            "failed_creations": 0,
            "successful_migrations": 0,
            "failed_migrations": 0,
            "skipped_rows": 0,
            "skipped_already_created": 0,
            "errors": [],
            "processed_operations": [],
        }

    def _print_summary(self, results: Dict[str, Any]) -> None:
        modo = " (simulado)" if self.dry_run else ""
        titulo(f"📊 RESUMEN DE CREACIÓN DE CURSOS{modo}")
        total = results["total_processed"]

        def fila_resumen(icono: str, etiqueta: str, valor: int, color) -> None:
            print(color + f"  {icono}  {etiqueta:<32} {valor}")

        fila_resumen("📋", "Total en el Excel", total, Fore.WHITE)
        fila_resumen("⏭️ ", "Ya creados (omitidos)", results["skipped_already_created"], Fore.YELLOW)
        fila_resumen("✅", "Cursos creados", results["successful_creations"], Fore.GREEN)
        fila_resumen("❌", "Cursos fallidos", results["failed_creations"], Fore.RED)
        fila_resumen("📦", "Migraciones iniciadas", results["successful_migrations"], Fore.GREEN)
        fila_resumen("❌", "Migraciones fallidas", results["failed_migrations"], Fore.RED)
        fila_resumen("⚠️ ", "Filas con datos inválidos", results["skipped_rows"], Fore.YELLOW)

        procesables = results["successful_creations"] + results["failed_creations"]
        if procesables:
            pct_exito = (results["successful_creations"] / procesables) * 100
            barra_len = 30
            llenas = int(barra_len * results["successful_creations"] // procesables)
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

    def _guardar_reporte_csv(self, excel_file: Path, results: Dict[str, Any]) -> None:
        if not results["processed_operations"]:
            return
        try:
            REPORT_DIR.mkdir(parents=True, exist_ok=True)
            timestamp = generate_timestamp()
            sufijo = "_simulado" if self.dry_run else ""
            csv_path = REPORT_DIR / f"cursos_creados_{timestamp}{sufijo}.csv"

            data = [{
                "Fila": op["row"],
                "SIS ID": op["sis_id"] or "",
                "Nombre Curso": op["nombre"],
                "Curso ID": op["course_id"] or "",
                "Resultado": "Éxito" if op["success"] else "Fallo",
                "Migración Iniciada": "Sí" if op["migration"] else "No",
                "Simulado": "Sí" if op.get("simulado") else "No",
                "Error": op.get("error") or "",
            } for op in results["processed_operations"]]

            save_csv(data, csv_path)
            print(Fore.GREEN + f"\n📄 Reporte CSV: {csv_path}")
        except Exception as e:
            print(Fore.RED + f"❌ Error al guardar reporte CSV: {e}")


def preguntar_parametros() -> Tuple[int, int, int]:
    """Pide interactivamente cuenta, curso fuente y periodo (term_id)."""
    print(Fore.CYAN + "\n⚙️  Parámetros de creación de cursos")

    def pedir_entero(mensaje: str, default: Optional[int] = None) -> int:
        while True:
            sufijo = f" [{default}]" if default is not None else ""
            valor = input(Fore.YELLOW + f"{mensaje}{sufijo}: " + Style.RESET_ALL).strip()
            if not valor and default is not None:
                return default
            try:
                return int(valor)
            except ValueError:
                print(Fore.RED + "Valor inválido, ingresa un número entero.")

    account_id = pedir_entero("ID de la cuenta de Canvas (account_id)", default=208)
    source_course_id = pedir_entero("ID del curso fuente para copiar contenido (source_course_id)", default=65022)
    term_id = pedir_entero("ID del periodo académico (term_id)")
    return account_id, source_course_id, term_id


def preguntar_modo() -> bool:
    """Pregunta al usuario si desea simular (dry-run) o ejecutar de verdad."""
    print(Fore.CYAN + "\n¿Cómo deseas ejecutar el proceso?")
    print(Fore.WHITE + "  1) 🧪 Simulación (dry-run) — valida todo, sin crear nada en Canvas")
    print(Fore.WHITE + "  2) 🚀 Ejecución real — crea los cursos en Canvas")
    while True:
        opcion = input(Fore.YELLOW + "\nElige una opción [1/2]: " + Style.RESET_ALL).strip()
        if opcion == "1":
            return True
        if opcion == "2":
            confirm = input(Fore.RED + "⚠️  Esto creará cursos reales en Canvas. ¿Confirmas? (s/n): "
                                        + Style.RESET_ALL).strip().lower()
            if confirm in ("s", "si", "sí", "y", "yes"):
                return False
            print(Fore.YELLOW + "Cancelado, vuelve a elegir.")
        else:
            print(Fore.RED + "Opción inválida, ingresa 1 o 2.")


def main():
    while True:
        print(Fore.CYAN + Style.BRIGHT + "\n🎓 Canvas LMS — Creación Masiva de Cursos")
        print(Fore.CYAN + BAR)

        account_id, source_course_id, term_id = preguntar_parametros()
        dry_run = preguntar_modo()

        processor = CourseCreationProcessor(max_retries=3, dry_run=dry_run)
        processor.run(EXCEL_FILE, account_id, source_course_id, term_id)

        print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.")

        respuesta = input(Fore.CYAN + "\n¿Deseas ejecutar otro proceso? (s/n): " + Style.RESET_ALL).strip().lower()
        if respuesta not in ("s", "si", "sí", "y", "yes"):
            print(Fore.CYAN + "\n👋 Hasta luego.\n")
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

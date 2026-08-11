#!/usr/bin/env python3
"""
Reasignación de cursos para un usuario par evaluador (PARESMEN) en Canvas LMS.

El proceso operativo es siempre el mismo: se elige UN usuario par de la lista
autorizada, se le retiran TODAS sus matrículas actuales (sin importar el rol)
y se le matriculan los cursos de la solicitud como Observer (role_id 7).

A diferencia de 00_enrollment.py — que procesa un lote de operaciones sueltas,
una por fila — aquí las dos fases forman una sola unidad: primero se vacía al
usuario y solo después se matricula. Si la limpieza falla, no se matricula
nada, para no dejar al par con cursos viejos mezclados con los nuevos.

Fuente de datos: paresmen.xlsx (junto a este script), con dos hojas:
- users:   usuarios par elegibles (canvas_user_id, user_id, login_id)
- courses: cursos a matricular (course_id | sis_course_id, course_name,
           matricular)

El Excel NUNCA se modifica: este script solo lee.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

# La consola de Windows por defecto (cp1252/cp850) no puede codificar los
# emojis usados en los mensajes; se fuerza UTF-8 para no truncar la salida
# fuera de una terminal ya configurada en UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# parents[4] = raíz del proyecto (scripts/03_users/01_enrollments/01_paresmen
# está a 4 niveles).
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from canvas_toolkit import config, CanvasClient, CanvasAPIError
from canvas_toolkit.cli import confirmar, elegir_opcion, preguntar_modo
from canvas_toolkit.io_utils import (
    generate_timestamp, get_output_dir, load_excel, save_excel, validate_columns,
)

init(autoreset=True)

SCRIPT_DIR = Path(__file__).resolve().parent
EXCEL_FILE = SCRIPT_DIR / "paresmen.xlsx"
SHEET_USERS = "users"
SHEET_COURSES = "courses"

OBSERVER_ROLE_ID = 7

REQUIRED_USER_COLUMNS = ["canvas_user_id", "login_id"]
# El curso se identifica por course_id o por sis_course_id: basta con que la
# hoja traiga una de las dos columnas (y la fila, un valor en alguna).
COURSE_ID_COLUMNS = ["course_id", "sis_course_id"]

BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def _texto(valor: Any) -> str:
    """Celda de Excel -> str limpio. Los IDs numéricos llegan como float
    ('54321.0') cuando la columna trae vacíos, y ese sufijo rompe tanto la
    comparación como la URL de la API."""
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    if pd.isna(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


# ── Carga del Excel ──────────────────────────────────────────────────────

class Par:
    """Un usuario par evaluador de la hoja 'users'."""

    def __init__(self, canvas_user_id: int, user_id: str, login_id: str):
        self.canvas_user_id = canvas_user_id
        self.user_id = user_id
        self.login_id = login_id
        # Nombre real en Canvas; se llena al validar contra la API.
        self.nombre: Optional[str] = None

    def etiqueta(self) -> str:
        return f"{self.user_id or self.login_id} (ID {self.canvas_user_id})"


class CursoSolicitado:
    """Una fila de la hoja 'courses' ya normalizada."""

    def __init__(self, fila: int, course_id: str, sis_course_id: str, nombre: str):
        self.fila = fila
        self.course_id = course_id
        self.sis_course_id = sis_course_id
        self.nombre_excel = nombre
        # Resueltos contra Canvas.
        self.canvas_course_id: Optional[int] = None
        self.nombre_canvas: Optional[str] = None
        self.error: Optional[str] = None
        # El curso resolvió, pero el sis_course_id de la fila no corresponde
        # al del curso encontrado: la fila se matricula igual, con aviso.
        self.discrepancia: Optional[str] = None

    def referencia(self) -> str:
        """Cómo se identificó el curso en el Excel, para los mensajes."""
        if self.course_id:
            return f"course_id {self.course_id}"
        return f"sis_course_id {self.sis_course_id}"


def cargar_pares(excel_file: Path) -> List[Par]:
    """Lee la hoja 'users' y devuelve los pares con canvas_user_id válido."""
    df = load_excel(excel_file, sheet_name=SHEET_USERS).dropna(how="all")

    missing = validate_columns(df, REQUIRED_USER_COLUMNS)
    if missing:
        raise ValueError(f"La hoja '{SHEET_USERS}' no tiene las columnas: {missing}")

    pares: List[Par] = []
    for _, row in df.iterrows():
        canvas_user_id = _texto(row.get("canvas_user_id"))
        if not canvas_user_id.isdigit():
            continue
        pares.append(Par(
            canvas_user_id=int(canvas_user_id),
            user_id=_texto(row.get("user_id")),
            login_id=_texto(row.get("login_id")),
        ))

    # El Excel los trae en orden alfabético ('paresmen10' antes que
    # 'paresmen2'), que es incómodo de leer en un menú: se ordena por el
    # número del login cuando lo tiene.
    def orden(par: Par) -> Tuple[int, str]:
        digitos = "".join(c for c in par.user_id if c.isdigit())
        return (int(digitos) if digitos else 10**9, par.user_id)

    return sorted(pares, key=orden)


def cargar_cursos(excel_file: Path) -> Tuple[List[CursoSolicitado], List[str]]:
    """Lee la hoja 'courses'. Devuelve (cursos a matricular, advertencias).

    Se omiten en silencio las filas con matricular=0; las filas sin ningún
    identificador de curso se reportan como advertencia porque suelen ser un
    error de diligenciamiento, no una omisión intencional.
    """
    df = load_excel(excel_file, sheet_name=SHEET_COURSES).dropna(how="all")

    if not any(col in df.columns for col in COURSE_ID_COLUMNS):
        raise ValueError(
            f"La hoja '{SHEET_COURSES}' necesita al menos una de estas columnas: "
            f"{' o '.join(COURSE_ID_COLUMNS)}"
        )

    cursos: List[CursoSolicitado] = []
    advertencias: List[str] = []
    vistos: Dict[str, int] = {}

    for index, row in df.iterrows():
        fila = index + 2  # +1 por el encabezado, +1 porque Excel arranca en 1
        marca = _texto(row.get("matricular")) if "matricular" in df.columns else ""
        if marca in ("0", "0.0", "no", "No", "NO"):
            continue

        course_id = _texto(row.get("course_id"))
        sis_course_id = _texto(row.get("sis_course_id"))
        if not course_id and not sis_course_id:
            advertencias.append(f"Fila {fila}: sin course_id ni sis_course_id — se omite")
            continue

        # Dos filas que apuntan al mismo curso generarían dos matrículas
        # idénticas (Canvas acepta la segunda); se descarta la repetida.
        clave = course_id or f"sis:{sis_course_id}"
        if clave in vistos:
            advertencias.append(
                f"Fila {fila}: {clave} ya aparece en la fila {vistos[clave]} — se omite"
            )
            continue
        vistos[clave] = fila

        cursos.append(CursoSolicitado(
            fila=fila,
            course_id=course_id,
            sis_course_id=sis_course_id,
            nombre=_texto(row.get("course_name")),
        ))

    return cursos, advertencias


# ── Operaciones contra Canvas ────────────────────────────────────────────

class ParesEnrollmentManager:
    """Consultas y cambios de matrícula para un par evaluador."""

    def __init__(self, client: CanvasClient):
        self.client = client

    def obtener_usuario(self, canvas_user_id: int) -> Optional[Dict[str, Any]]:
        return self.client.get(
            f"users/{canvas_user_id}",
            operation=f"Consultar usuario {canvas_user_id}",
        )

    def matriculas_vigentes(self, canvas_user_id: int) -> List[Dict[str, Any]]:
        """Todas las matrículas que aún le dan acceso al usuario.

        Se piden explícitamente los estados active e invited: el default de
        Canvas ya excluye las concluidas/eliminadas, pero deja fuera las
        invitaciones pendientes, que también hay que retirar para que el par
        quede realmente limpio.
        """
        return list(self.client.paginate(
            f"users/{canvas_user_id}/enrollments",
            params={"state[]": ["active", "invited"], "per_page": 100},
            operation=f"Listar matrículas del usuario {canvas_user_id}",
        ))

    def eliminar_matricula(self, course_id: int, enrollment_id: int) -> bool:
        """Elimina la matrícula (task=delete): la borra del curso en vez de
        concluirla, que es lo que pide este proceso — un par 'concluido'
        sigue viendo el curso en su lista y no queda limpio para la siguiente
        asignación. Es irreversible, por eso el script exige confirmación
        antes de llegar aquí."""
        respuesta = self.client.delete(
            f"courses/{course_id}/enrollments/{enrollment_id}",
            params={"task": "delete"},
            operation=f"Eliminar matrícula {enrollment_id} del curso {course_id}",
        )
        return bool(respuesta and respuesta.get("success"))

    def matricular_observer(self, course_id: int, canvas_user_id: int) -> Optional[Dict[str, Any]]:
        """Matricula como Observer en la sección default del curso, activo de
        inmediato: enrollment_state=active evita el correo de invitación y el
        'pendiente de aceptar' que dejaría al par sin acceso real."""
        data = {
            "enrollment[user_id]": canvas_user_id,
            "enrollment[role_id]": OBSERVER_ROLE_ID,
            "enrollment[enrollment_state]": "active",
            "enrollment[notify]": "false",
        }
        return self.client.post(
            f"courses/{course_id}/enrollments", data=data,
            operation=f"Matricular usuario {canvas_user_id} como Observer en curso {course_id}",
        )


# ── Proceso ──────────────────────────────────────────────────────────────

class ParesProcessor:

    def __init__(self, dry_run: bool = False):
        self.client = CanvasClient()
        self.manager = ParesEnrollmentManager(self.client)
        self.dry_run = dry_run
        self.resultados: List[Dict[str, Any]] = []

    # -- Fase 1: retirar todas las matrículas actuales --------------------

    def limpiar_matriculas(self, par: Par, matriculas: List[Dict[str, Any]]) -> Tuple[int, int]:
        """Elimina todas las matrículas dadas. Devuelve (exitosas, fallidas)."""
        if not matriculas:
            print(Fore.WHITE + "  ℹ️  El usuario no tiene matrículas vigentes; nada que retirar.")
            return 0, 0

        exitosas = fallidas = 0
        barra = tqdm(matriculas, desc="Retirando", unit="matrícula",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="yellow")

        for enr in barra:
            course_id = enr.get("course_id")
            enrollment_id = enr.get("id")
            nombre_curso = self._nombre_curso_de_matricula(enr)

            if self.dry_run:
                exitosas += 1
                self._registrar("Retiro (simulado)", course_id, nombre_curso,
                                enr.get("role"), True, None)
                continue

            ok = self.manager.eliminar_matricula(course_id, enrollment_id)
            if ok:
                exitosas += 1
                self._registrar("Retiro", course_id, nombre_curso, enr.get("role"), True, None)
            else:
                fallidas += 1
                error = f"No se pudo eliminar la matrícula {enrollment_id}"
                self._registrar("Retiro", course_id, nombre_curso, enr.get("role"), False, error)
                tqdm.write(Fore.RED + f"  ❌ Curso {course_id}: {error}")

        barra.close()
        return exitosas, fallidas

    @staticmethod
    def _nombre_curso_de_matricula(enr: Dict[str, Any]) -> str:
        """El nombre del curso viene anidado cuando Canvas lo incluye; si no,
        queda el ID como referencia para el reporte."""
        curso = enr.get("course") or {}
        return curso.get("name") or f"(curso {enr.get('course_id')})"

    # -- Fase 2: resolver y matricular los cursos solicitados -------------

    def resolver_cursos(self, cursos: List[CursoSolicitado]) -> None:
        """Resuelve cada fila a un course_id de Canvas y valida que exista.

        Una fila que no resuelva queda marcada con error y no se matricula,
        pero no detiene a las demás: es más útil terminar el resto y reportar
        las que faltaron que abortar por un ID mal escrito.
        """
        for curso in tqdm(cursos, desc="Validando cursos", unit="curso",
                          bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan"):
            try:
                if curso.course_id:
                    datos = self.client.get(
                        f"courses/{curso.course_id}",
                        operation=f"Consultar curso {curso.course_id}",
                    )
                else:
                    datos = self.client.get_by_sis_course_id(curso.sis_course_id)
            except CanvasAPIError as e:
                curso.error = f"Error de la API: {e}"
                continue

            if not datos:
                curso.error = f"No existe en Canvas o no hay permisos ({curso.referencia()})"
                continue

            curso.canvas_course_id = datos.get("id")
            curso.nombre_canvas = datos.get("name")
            self._verificar_coherencia(curso, datos)

    @staticmethod
    def _verificar_coherencia(curso: CursoSolicitado, datos: Dict[str, Any]) -> None:
        """Cuando la fila trae los DOS identificadores, comprueba que apunten
        al mismo curso.

        Se resuelve por course_id, así que un sis_course_id pegado de otra
        fila pasaría inadvertido y el par terminaría matriculado en un curso
        que nadie pidió. La respuesta del GET ya trae el sis_course_id real,
        de modo que el cruce no cuesta llamadas extra. Solo advierte, no
        bloquea: el course_id es el identificador más confiable de los dos y
        el desajuste puede ser un SIS desactualizado en el Excel."""
        if not (curso.course_id and curso.sis_course_id):
            return

        sis_real = _texto(datos.get("sis_course_id"))
        if not sis_real:
            curso.discrepancia = (
                f"el curso {curso.canvas_course_id} no tiene sis_course_id en Canvas, "
                f"no se pudo contrastar con '{curso.sis_course_id}'"
            )
            return

        # Los IDs SIS de Canvas no distinguen mayúsculas de forma consistente
        # entre integraciones; comparar en crudo generaría falsos positivos.
        if sis_real.casefold() != curso.sis_course_id.casefold():
            curso.discrepancia = (
                f"el course_id {curso.course_id} corresponde al SIS '{sis_real}', "
                f"pero la fila dice '{curso.sis_course_id}'"
            )

    def matricular_cursos(self, par: Par, cursos: List[CursoSolicitado]) -> Tuple[int, int]:
        """Matricula al par como Observer en los cursos ya resueltos."""
        exitosas = fallidas = 0
        barra = tqdm(cursos, desc="Matriculando", unit="curso",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="green")

        for curso in barra:
            nombre = curso.nombre_canvas or curso.nombre_excel

            if self.dry_run:
                exitosas += 1
                self._registrar("Matrícula (simulada)", curso.canvas_course_id, nombre,
                                "Observer", True, None, curso.discrepancia)
                continue

            resultado = self.manager.matricular_observer(
                curso.canvas_course_id, par.canvas_user_id
            )
            if resultado:
                exitosas += 1
                self._registrar("Matrícula", curso.canvas_course_id, nombre,
                                "Observer", True, None, curso.discrepancia)
            else:
                fallidas += 1
                error = "Canvas rechazó la matriculación (ver log para el detalle)"
                self._registrar("Matrícula", curso.canvas_course_id, nombre,
                                "Observer", False, error, curso.discrepancia)
                tqdm.write(Fore.RED + f"  ❌ Curso {curso.canvas_course_id}: {error}")

        barra.close()
        return exitosas, fallidas

    # -- Verificación final ----------------------------------------------

    def verificar(self, par: Par, cursos: List[CursoSolicitado]) -> None:
        """Relee las matrículas del par y las compara con lo esperado.

        Es la única comprobación que no depende de lo que respondió cada
        llamada: si un retiro o una matrícula quedó a medias, aquí se ve.
        """
        esperados = {c.canvas_course_id for c in cursos if c.canvas_course_id}
        try:
            actuales_raw = self.manager.matriculas_vigentes(par.canvas_user_id)
        except CanvasAPIError as e:
            print(Fore.YELLOW + f"  ⚠️  No se pudo verificar el estado final: {e}")
            return

        actuales = {enr.get("course_id") for enr in actuales_raw}

        faltantes = esperados - actuales
        sobrantes = actuales - esperados

        if not faltantes and not sobrantes:
            print(Fore.GREEN + f"  ✅ Verificado: el usuario queda con "
                               f"{len(actuales)} matrícula(s), exactamente las solicitadas.")
            return

        if faltantes:
            print(Fore.RED + f"  ❌ Faltan {len(faltantes)} curso(s) solicitados: "
                             + ", ".join(str(c) for c in sorted(faltantes)))
        if sobrantes:
            print(Fore.YELLOW + f"  ⚠️  Quedaron {len(sobrantes)} matrícula(s) no solicitadas: "
                                + ", ".join(str(c) for c in sorted(sobrantes)))

    # -- Reporte ----------------------------------------------------------

    def _registrar(self, accion: str, course_id: Optional[int], nombre_curso: str,
                   rol: Optional[str], exito: bool, error: Optional[str],
                   nota: Optional[str] = None) -> None:
        self.resultados.append({
            "Acción": accion,
            "Curso ID": course_id,
            "Curso": nombre_curso,
            "Rol": rol or "",
            "Resultado": "Éxito" if exito else "Fallo",
            "Error": error or "",
            "Observación": nota or "",
        })

    def guardar_reporte(self, par: Par) -> Optional[Path]:
        if not self.resultados:
            return None

        sufijo = "_simulado" if self.dry_run else ""
        nombre = (f"paresmen_{par.user_id or par.canvas_user_id}_"
                  f"{generate_timestamp()}{sufijo}.xlsx")
        ruta = get_output_dir(__file__) / nombre

        filas = [{"Usuario": par.etiqueta(), **fila} for fila in self.resultados]
        try:
            save_excel(filas, ruta, sheet_name="Resultados")
        except Exception as e:
            print(Fore.RED + f"❌ No se pudo guardar el reporte: {e}")
            return None
        return ruta


# ── Interfaz de consola ──────────────────────────────────────────────────

def seleccionar_par(pares: List[Par]) -> Optional[Par]:
    """Pide el usuario par por login/número, o por posición en la lista.

    Con 34 pares un menú numerado completo es incómodo de leer, así que se
    acepta también escribir el login directamente (que es como llegan las
    solicitudes).
    """
    print(Fore.CYAN + "\nUsuarios par disponibles:")
    for i in range(0, len(pares), 4):
        grupo = pares[i:i + 4]
        print(Fore.WHITE + "  " + "".join(
            f"{str(i + j + 1) + ')':>4} {p.user_id or p.login_id:<14}"
            for j, p in enumerate(grupo)
        ))

    print(Fore.WHITE + "\n  Escribe el número de la lista, el login (ej. paresmen7) "
                       "o 'salir' para cancelar.")

    por_login = {p.user_id.lower(): p for p in pares if p.user_id}
    por_login.update({p.login_id.lower(): p for p in pares if p.login_id})

    while True:
        respuesta = input(Fore.YELLOW + "\nUsuario par: " + Style.RESET_ALL).strip()
        if respuesta.lower() in ("salir", "s", "exit", "q"):
            return None
        if not respuesta:
            print(Fore.RED + "❌ No ingresaste nada.")
            continue

        if respuesta.isdigit() and 1 <= int(respuesta) <= len(pares):
            return pares[int(respuesta) - 1]

        par = por_login.get(respuesta.lower())
        if par:
            return par

        print(Fore.RED + f"❌ '{respuesta}' no está en la lista de usuarios par.")


def mostrar_matriculas(matriculas: List[Dict[str, Any]]) -> None:
    if not matriculas:
        print(Fore.WHITE + "  (ninguna matrícula vigente)")
        return

    print(Fore.CYAN + f"\n  {'CURSO ID':>9}  {'ROL':<18} {'ESTADO':<10} CURSO")
    for enr in matriculas:
        curso = enr.get("course") or {}
        nombre = curso.get("name") or ""
        print(Fore.WHITE + f"  {str(enr.get('course_id')):>9}  "
                           f"{str(enr.get('role') or ''):<18} "
                           f"{str(enr.get('enrollment_state') or ''):<10} {nombre[:40]}")


def mostrar_cursos(cursos: List[CursoSolicitado]) -> None:
    print(Fore.CYAN + f"\n  {'FILA':>4}  {'CURSO ID':>9}  CURSO")
    for curso in cursos:
        if curso.error:
            print(Fore.RED + f"  {curso.fila:>4}  {'—':>9}  "
                             f"{curso.nombre_excel or curso.referencia()} → {curso.error}")
            continue

        print(Fore.WHITE + f"  {curso.fila:>4}  {curso.canvas_course_id:>9}  "
                           f"{curso.nombre_canvas or ''}")
        if curso.discrepancia:
            print(Fore.YELLOW + f"  {'':>4}  {'⚠️':>9}  {curso.discrepancia}")


def main() -> None:
    print(Fore.CYAN + Style.BRIGHT + "\n🎓 Canvas LMS — Reasignación de cursos a par evaluador")
    print(Fore.CYAN + BAR)

    if not config.validate():
        sys.exit(1)

    if not EXCEL_FILE.exists():
        print(Fore.RED + f"❌ No se encontró el archivo: {EXCEL_FILE}")
        sys.exit(1)

    try:
        pares = cargar_pares(EXCEL_FILE)
        cursos, advertencias = cargar_cursos(EXCEL_FILE)
    except PermissionError:
        print(Fore.RED + f"❌ No se pudo leer {EXCEL_FILE.name}. "
                         "¿Está abierto en Excel? Ciérralo y vuelve a intentar.")
        sys.exit(1)
    except (ValueError, KeyError) as e:
        print(Fore.RED + f"❌ Error al leer el Excel: {e}")
        sys.exit(1)

    if not pares:
        print(Fore.RED + f"❌ La hoja '{SHEET_USERS}' no tiene usuarios con canvas_user_id válido.")
        sys.exit(1)

    for advertencia in advertencias:
        print(Fore.YELLOW + f"⚠️  {advertencia}")

    if not cursos:
        print(Fore.RED + f"❌ La hoja '{SHEET_COURSES}' no tiene cursos para matricular. "
                         "Diligénciala antes de ejecutar.")
        sys.exit(1)

    # 1. Elegir el par
    par = seleccionar_par(pares)
    if par is None:
        print(Fore.YELLOW + "Cancelado.")
        return

    dry_run = preguntar_modo()
    processor = ParesProcessor(dry_run=dry_run)

    if not processor.client.validate_token():
        print(Fore.RED + "❌ El token de Canvas no es válido.")
        sys.exit(1)

    # 2. Confirmar identidad del par contra Canvas
    datos_usuario = processor.manager.obtener_usuario(par.canvas_user_id)
    if not datos_usuario:
        print(Fore.RED + f"❌ El usuario {par.canvas_user_id} no existe en Canvas "
                         "o no tienes permisos para consultarlo.")
        sys.exit(1)
    par.nombre = datos_usuario.get("name")

    titulo(f"Usuario seleccionado: {par.nombre} — {par.etiqueta()}")

    # 3. Inventario de matrículas actuales
    try:
        matriculas = processor.manager.matriculas_vigentes(par.canvas_user_id)
    except CanvasAPIError as e:
        print(Fore.RED + f"❌ No se pudieron listar las matrículas actuales: {e}")
        sys.exit(1)

    print(Fore.CYAN + f"\nMatrículas vigentes ({len(matriculas)}) — se RETIRARÁN todas:")
    mostrar_matriculas(matriculas)

    # 4. Resolver los cursos solicitados
    titulo(f"Cursos solicitados en la hoja '{SHEET_COURSES}' ({len(cursos)})")
    processor.resolver_cursos(cursos)
    mostrar_cursos(cursos)

    validos = [c for c in cursos if c.canvas_course_id]
    invalidos = [c for c in cursos if c.error]
    discrepantes = [c for c in validos if c.discrepancia]

    if not validos:
        print(Fore.RED + "\n❌ Ningún curso de la hoja pudo resolverse en Canvas. "
                         "Revisa los IDs antes de continuar.")
        sys.exit(1)

    # 5. Resumen y confirmación
    titulo("Resumen de la operación")
    modo = "🧪 SIMULACIÓN (no se cambia nada en Canvas)" if dry_run else "🚀 EJECUCIÓN REAL"
    print(Fore.WHITE + f"  Modo:     {modo}")
    print(Fore.WHITE + f"  Usuario:  {par.nombre} — {par.etiqueta()}")
    print(Fore.WHITE + f"  Retirar:  {len(matriculas)} matrícula(s) — ELIMINADAS (irreversible)")
    print(Fore.WHITE + f"  Matricular: {len(validos)} curso(s) como Observer (role_id {OBSERVER_ROLE_ID})")
    if invalidos:
        print(Fore.YELLOW + f"  Omitidos: {len(invalidos)} curso(s) que no se pudieron resolver")

    # El desajuste entre los dos IDs suele venir de un copiar/pegar
    # desalineado en el Excel, así que se repite aquí — junto a la
    # confirmación — y no solo en la tabla de arriba, que para entonces puede
    # haberse ido de la pantalla.
    if discrepantes:
        print(Fore.YELLOW + f"\n  ⚠️  {len(discrepantes)} fila(s) con course_id y sis_course_id "
                            "que NO coinciden.\n     Se matriculará según el course_id. "
                            "Revisa que sea el curso correcto:")
        for curso in discrepantes:
            print(Fore.YELLOW + f"     · Fila {curso.fila}: {curso.discrepancia}")

    if not dry_run:
        print(Fore.RED + "\n  ⚠️  Las matrículas se eliminan con task=delete: no se pueden "
                         "restaurar,\n     y con ellas se pierde el historial del par en esos cursos.")
    if not confirmar("\n¿Continuar?"):
        print(Fore.YELLOW + "Cancelado.")
        return

    # 6. Fase de retiro
    titulo("Fase 1 — Retiro de matrículas actuales")
    retiradas, fallos_retiro = processor.limpiar_matriculas(par, matriculas)
    print(Fore.WHITE + f"  Retiradas: {retiradas}   Fallidas: {fallos_retiro}")

    # Si algún retiro falló, el par quedaría con cursos viejos mezclados con
    # los nuevos — justo lo que el proceso busca evitar. Se detiene aquí y se
    # deja decidir: reintentar la limpieza es seguro, matricular encima no.
    if fallos_retiro:
        print(Fore.RED + f"\n❌ {fallos_retiro} matrícula(s) no se pudieron retirar.")
        if not confirmar("¿Matricular los cursos nuevos de todas formas?"):
            print(Fore.YELLOW + "Proceso detenido tras la fase de retiro.")
            ruta = processor.guardar_reporte(par)
            if ruta:
                print(Fore.GREEN + f"📊 Reporte: {ruta}")
            return

    # 7. Fase de matriculación
    titulo(f"Fase 2 — Matriculación como Observer ({len(validos)} cursos)")
    matriculados, fallos_matricula = processor.matricular_cursos(par, validos)
    print(Fore.WHITE + f"  Matriculados: {matriculados}   Fallidos: {fallos_matricula}")

    # 8. Verificación
    titulo("Verificación del estado final")
    if dry_run:
        print(Fore.WHITE + "  (omitida en simulación: no hubo cambios en Canvas)")
    else:
        processor.verificar(par, validos)

    # 9. Reporte
    ruta = processor.guardar_reporte(par)
    if ruta:
        print(Fore.GREEN + f"\n📊 Reporte: {ruta}")

    print(Fore.GREEN + Style.BRIGHT + "\n🎉 Proceso finalizado.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

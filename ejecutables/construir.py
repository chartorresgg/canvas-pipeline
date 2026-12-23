#!/usr/bin/env python3
"""
Construye los .exe de los scripts de mayor valor, cada uno en su carpeta.

Uso, desde la raíz del proyecto:
    python -m pip install pyinstaller          (una sola vez)
    python ejecutables/construir.py            los construye todos
    python ejecutables/construir.py nota_actividad forums     solo esos

Salida, en ejecutables/Ejecutables Canvas/ (no se versiona):
    una carpeta por script, con el .exe, su LEEME.txt y sus archivos de
    entrada; y en la raíz, Configurar.bat y la plantilla del .env, que es uno
    solo para todos.

Volver a construir reemplaza el .exe y el LEEME.txt. Los archivos de entrada
que ya existan NO se tocan: pueden estar llenos.

Los .exe no llevan token ni datos: cada persona crea su .env con Configurar.bat.
"""

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
from canvas_toolkit.io_utils import resolver_en_onedrive  # noqa: E402

SALIDA = Path(__file__).resolve().parent / "Ejecutables Canvas"
PLANTILLAS = RAIZ / "plantillas"
MASTER = RAIZ / "scripts" / "02_courses" / "03_aulas_master"
ASIGNATURAS = (RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.xlsx",
               "data/00_asignaturas")
CALENDARIO = "Calendario de actividades - Oferta Académica Virtual.xlsx"

# Cada construcción usa cerca de 1 GB: más de cuatro a la vez ahoga un portátil.
CONSTRUCCIONES_A_LA_VEZ = 4

CONSULTA = "Solo consulta: no cambia nada en Canvas."
MODIFICA = ("MODIFICA CANVAS. Elige siempre Simulación primero, revisa el Excel que genera\n"
            "y solo después usa Ejecución real.")


@dataclass(frozen=True)
class Ejecutable:
    script: str
    que_hace: str
    aviso: str
    necesita: str
    # (archivo de origen, subcarpeta de destino)
    insumos: tuple = ()

    @property
    def nombre(self) -> str:
        """03_matricula_por_nrc.py -> matricula_por_nrc"""
        base = Path(self.script).stem
        return base.split("_", 1)[1] if base[:2].isdigit() else base


def _calendario():
    return resolver_en_onedrive("Repositorio", "Ambientes de Aprendizaje",
                                "2 - Procesos del área", "7 - Horarios y calendarios",
                                "Posgrados", CALENDARIO) or Path(CALENDARIO)


EJECUTABLES = (
    Ejecutable("06_notas/nota_actividad.py",
               "Notas por actividad o por curso, entregas tardías y sin calificar.", CONSULTA,
               "IDs de curso o de término. Se escriben en pantalla."),
    Ejecutable("02_courses/00_auditoria/06_auditoria_cursos.py",
               "Revisa los cursos de un periodo: actividades, profesores, estudiantes y subgrupos.",
               CONSULTA, "El ID de término del periodo. Se escribe en pantalla."),
    Ejecutable("04_activities/assignments/03_informe_actividades.py",
               "Puntajes y fechas de las actividades de uno o varios periodos.", CONSULTA,
               "El nivel y el periodo. Se eligen en pantalla."),
    Ejecutable("03_users/00_history_user/00_historial_usuario.py",
               "Historial de un estudiante: cursos, notas, entregas y accesos.", CONSULTA,
               "El PIDM del estudiante. Se escribe en pantalla."),
    Ejecutable("03_users/01_enrollments/03_matricula_por_nrc.py",
               "Matricula a una o varias personas en uno o varios NRC.", MODIFICA,
               "PIDM o correo, y NRC. Para muchas personas, llena matriculas_nrc.xlsx.",
               ((PLANTILLAS / "matriculas_nrc.xlsx", ""),)),
    Ejecutable("03_users/04_subgrupos/00_subgrupos.py",
               "Crea subgrupos, reparte estudiantes e informa los pendientes.",
               MODIFICA + "\nCUIDADO: la opción 4 elimina grupos y no se puede deshacer.",
               "Las asignaturas de data\\00_asignaturas\\asignaturas_subgrupos.xlsx.",
               (ASIGNATURAS,)),
    Ejecutable("04_activities/assignments/02_ampliacion_actividades.py",
               "Amplía fechas y da intentos extra. La opción 8 revierte.", MODIFICA,
               "PIDM, cédula, ID Banner o cursos. Para estudiantes tardíos, llena\n"
               "estudiantes_tardíos.xlsx. Las bases de solicitudes y de matriculados las\n"
               "busca en tu OneDrive institucional.",
               ((PLANTILLAS / "estudiantes_tardíos.xlsx", ""),)),
    Ejecutable("04_activities/assignments/01_fechas_actividades.py",
               "Pone las fechas de todas las actividades de un periodo.",
               MODIFICA + "\nUn error aquí afecta a todos los cursos del periodo.",
               f"{CALENDARIO}\ny recesos_academicos.csv, actualizados.",
               ((_calendario(), ""),
                (RAIZ / "scripts/04_activities/assignments/recesos_academicos.csv", ""))),
    Ejecutable("04_activities/discussions/01_forums.py",
               "Revisa y configura foros: subgrupos, publicación, rúbrica y SpeedGrader.",
               MODIFICA, "Las asignaturas de data\\00_asignaturas\\asignaturas_subgrupos.xlsx.",
               (ASIGNATURAS,)),
    Ejecutable("02_courses/03_aulas_master/inventario_aulas_master.py",
               "Inventario y administración de Aulas Máster.",
               "Los informes no cambian nada. Las opciones que dicen ESCRIBE sí MODIFICAN\n"
               "CANVAS: usa siempre la simulación primero.",
               "Nada para los informes. Para duplicar aulas, llena duplicar_master.xlsx.\n"
               "Para moverlas de subcuenta, data\\diseno_instruccional_aulas_master.xlsx.",
               ((PLANTILLAS / "duplicar_master.xlsx", ""),
                (PLANTILLAS / "diseno_instruccional_aulas_master.xlsx", "data"))),
    Ejecutable("02_courses/03_aulas_master/script_cargue_contenidos.py",
               "Monta un Aula Máster desde el ZIP del proveedor.", MODIFICA,
               "El ZIP, en tu carpeta Documentos.\n"
               "ANTES DE CADA MÓDULO llena la hoja Cargar de GM_ESC562.xlsx. Si no la\n"
               "cambias, el curso queda con los textos y videos de otro módulo.",
               tuple((MASTER / f, "") for f in
                     ("GM_ESC562.xlsx", "templates_aulasmaster.xlsx", "course_front.html"))),
)

LEEME = """{nombre}
{raya}

{que_hace}

{aviso}

QUÉ NECESITA
{necesita}

CÓMO USARLO
1. Si es la primera vez, ejecuta Configurar.bat, en la carpeta de arriba, y
   escribe tu token.
2. Si usa un Excel de esta carpeta, llénalo, guárdalo y ciérralo.
3. Abre {nombre}.exe con doble clic. Tarda unos segundos en responder.
4. Al terminar, busca los informes en la carpeta data, aquí mismo.

Los informes tienen datos de estudiantes: no los compartas ni los subas a
SharePoint.

Versión: {version}
"""

# ${USERPROFILE} lo resuelve cada equipo, así el archivo sirve para todos.
ENV_EJEMPLO = r"""# Reemplaza tu_token_aqui por tu token de Canvas, guarda y cierra.
# El token es personal: no compartas este archivo.
ACCESS_TOKEN=tu_token_aqui
TERMS_FILE=${USERPROFILE}\OneDrive - Politécnico Grancolombiano\Ambientes de Aprendizaje BI\Canvas Data\terms_power_bi.csv
"""

CONFIGURAR_BAT = """@echo off
cd /d "%~dp0"
if not exist ".env" copy "env.ejemplo.txt" ".env" >nul
notepad ".env"
"""

ARRANQUE = '''import atexit, sys
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except Exception:
        pass
print({titulo!r})


def _pausa():
    # Sin esto la ventana se cierra y un error no se alcanza a leer.
    try:
        input("\\nPresiona ENTER para cerrar esta ventana...")
    except (EOFError, KeyboardInterrupt):
        pass


atexit.register(_pausa)
'''


def version_actual() -> str:
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ,
                                         text=True).strip()
        if subprocess.check_output(["git", "status", "--porcelain", "-uno"], cwd=RAIZ, text=True):
            commit += "+cambios"
    except (OSError, subprocess.CalledProcessError):
        commit = "sin-git"
    return f"{datetime.now():%Y-%m-%d} ({commit})"


def construir(exe: Ejecutable, version: str, trabajo: Path) -> str:
    """Devuelve el motivo del fallo, o "" si quedó construido."""
    propio = trabajo / exe.nombre
    propio.mkdir()
    arranque = propio / "arranque.py"
    arranque.write_text(ARRANQUE.format(titulo=f"{exe.nombre} · versión {version}"),
                        encoding="utf-8")
    resultado = subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--console",
         "--log-level", "ERROR", "--name", exe.nombre, "--paths", str(RAIZ),
         "--runtime-hook", str(arranque), "--distpath", str(propio / "dist"),
         "--workpath", str(propio / "build"), "--specpath", str(propio),
         str(RAIZ / "scripts" / exe.script)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if resultado.returncode:
        return resultado.stderr.strip()[-600:] or "PyInstaller falló"

    carpeta = SALIDA / exe.nombre
    carpeta.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(propio / "dist" / f"{exe.nombre}.exe", carpeta)
    except PermissionError:
        return "el .exe está abierto: ciérralo y repite"
    (carpeta / "LEEME.txt").write_text(
        LEEME.format(nombre=exe.nombre, raya="=" * len(exe.nombre), que_hace=exe.que_hace,
                     aviso=exe.aviso, necesita=exe.necesita, version=version),
        encoding="utf-8-sig")
    return ""


def copiar_insumos(exe: Ejecutable) -> list:
    """Copia los que falten. Devuelve los que no se encontraron."""
    faltan = []
    for origen, subcarpeta in exe.insumos:
        destino = SALIDA / exe.nombre / subcarpeta / origen.name
        if destino.exists():
            continue
        if not origen.is_file():
            faltan.append(origen.name)
            continue
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, destino)
    return faltan


def main() -> int:
    pedidos = sys.argv[1:]
    desconocidos = set(pedidos) - {e.nombre for e in EJECUTABLES}
    if desconocidos:
        print(f"No existe: {', '.join(sorted(desconocidos))}")
        print("Disponibles: " + ", ".join(e.nombre for e in EJECUTABLES))
        return 1
    elegidos = [e for e in EJECUTABLES if not pedidos or e.nombre in pedidos]

    SALIDA.mkdir(exist_ok=True)
    (SALIDA / "env.ejemplo.txt").write_text(ENV_EJEMPLO, encoding="utf-8")
    (SALIDA / "Configurar.bat").write_text(CONFIGURAR_BAT, encoding="ascii")

    version = version_actual()
    print(f"Construyendo {len(elegidos)} ejecutable(s), versión {version}. "
          "Cada uno tarda cerca de un minuto.")
    fallos = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
            ThreadPoolExecutor(CONSTRUCCIONES_A_LA_VEZ) as pool:
        motivos = pool.map(lambda e: construir(e, version, Path(tmp)), elegidos)
        for exe, motivo in zip(elegidos, motivos):
            if motivo:
                fallos += 1
                print(f"  X  {exe.nombre}: {motivo}")
                continue
            faltan = copiar_insumos(exe)
            print(f"  OK {exe.nombre}" + (f" - FALTA: {', '.join(faltan)}" if faltan else ""))
    print(f"\nCarpeta: {SALIDA}")
    return 1 if fallos else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())

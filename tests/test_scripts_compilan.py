"""Smoke test: todos los scripts del pipeline deben compilar (sintaxis
válida). No los importa (muchos ejecutan lógica a nivel de módulo).

También comprueba que las rutas de script que los demás tests cargan por
ruta sigan existiendo. Eso no es teórico: al renombrar 01_migrar_a_nrcs.py a
contents_migration.py, su test quedó apuntando a un archivo inexistente y
falló al IMPORTARSE, no al ejecutarse. pytest aborta la recolección entera
cuando eso pasa, así que dejaron de correr 39 pruebas sin que nada avisara —
la suite seguía diciendo "passed" con 225 de 264.
"""

import ast
import py_compile
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = RAIZ / "scripts"
TESTS_DIR = Path(__file__).resolve().parent


class TestScriptsCompilan(unittest.TestCase):
    def test_todos_los_scripts_compilan(self):
        archivos = sorted(SCRIPTS_DIR.rglob("*.py"))
        # Umbral holgado: solo verifica que el glob encontró los scripts, sin
        # atarse al número exacto (que cambia al agregar/retirar scripts).
        self.assertGreater(len(archivos), 15, "no se encontraron los scripts")
        errores = []
        for archivo in archivos:
            if "__pycache__" in archivo.parts:
                continue
            try:
                py_compile.compile(str(archivo), doraise=True)
            except py_compile.PyCompileError as e:
                errores.append(f"{archivo.relative_to(RAIZ)}: {e.msg}")
        self.assertEqual(errores, [], "scripts con errores de sintaxis:\n" + "\n".join(errores))

    def test_canvas_toolkit_compila(self):
        for archivo in sorted((RAIZ / "canvas_toolkit").glob("*.py")):
            py_compile.compile(str(archivo), doraise=True)

    def test_canvas_warehouse_compila(self):
        archivos = sorted((RAIZ / "canvas_warehouse").glob("*.py"))
        self.assertTrue(archivos, "no se encontró el paquete canvas_warehouse")
        for archivo in archivos:
            py_compile.compile(str(archivo), doraise=True)

    def test_las_rutas_de_script_de_los_tests_existen(self):
        """Ningún test debe apuntar a un script que ya no está.

        Se leen los `SCRIPT = RAIZ / "scripts" / ...` de cada test con ast, sin
        importarlos: importar es justamente lo que revienta cuando la ruta está
        mal, y este test tiene que sobrevivir a eso para poder informar.
        """
        faltantes = []
        for test in sorted(TESTS_DIR.glob("test_*.py")):
            arbol = ast.parse(test.read_text(encoding="utf-8"))
            for nodo in ast.walk(arbol):
                if not isinstance(nodo, ast.Assign):
                    continue
                nombres = [d.id for d in nodo.targets if isinstance(d, ast.Name)]
                if "SCRIPT" not in nombres:
                    continue
                # RAIZ / "scripts" / "02_courses" / ... es una cadena de BinOp
                # con Constant a la derecha; se recogen de dentro hacia fuera.
                tramos, actual = [], nodo.value
                while isinstance(actual, ast.BinOp) and isinstance(actual.right, ast.Constant):
                    tramos.insert(0, actual.right.value)
                    actual = actual.left
                if tramos and (RAIZ.joinpath(*tramos)).is_file():
                    continue
                if tramos:
                    faltantes.append(f"{test.name} -> {'/'.join(tramos)}")

        self.assertEqual(
            faltantes, [],
            "tests que apuntan a scripts inexistentes (renombrados o borrados);\n"
            "esto aborta la recolección de pytest y silencia toda su suite:\n"
            + "\n".join(faltantes))



class TestConfiguracionDocumentada(unittest.TestCase):
    """Toda variable de entorno que el código lee debe estar en .env.example.

    Son opcionales por diseño, pero son lo primero que hace falta ajustar al
    usar el repositorio en otro equipo. Sin documentar, solo se descubren
    leyendo el código, que es como se perdieron cinco de ellas.
    """

    PATRON = re.compile(r'getenv\(\s*["\']([A-Z_][A-Z0-9_]*)["\']')

    def test_las_variables_de_entorno_estan_en_env_example(self):
        usadas = set()
        for carpeta in (SCRIPTS_DIR, RAIZ / "canvas_toolkit"):
            for archivo in carpeta.rglob("*.py"):
                if "__pycache__" in archivo.parts:
                    continue
                usadas |= set(self.PATRON.findall(
                    archivo.read_text(encoding="utf-8", errors="replace")))

        ejemplo = (RAIZ / ".env.example").read_text(encoding="utf-8")
        # Las opcionales van comentadas, así que el '#' inicial es opcional.
        documentadas = set(re.findall(r"^#?\s*([A-Z_][A-Z0-9_]*)=", ejemplo, re.M))

        faltan = sorted(usadas - documentadas)
        self.assertEqual(
            faltan, [],
            "variables de entorno que el código lee y .env.example no explica:\n  "
            + "\n  ".join(faltan))


class TestCatalogoCompleto(unittest.TestCase):
    """docs/automatizacion/catalogo-scripts.md debe tener una ficha por script, y ninguna de más.

    El catálogo es donde se mira "qué hace este script y qué necesita" antes de
    ejecutarlo. Se desincronizó dos veces: siete scripts sin ficha —entre ellos
    subgrupos, de los más usados— y cuatro fichas apuntando a nombres previos a
    renombrados que nunca se reflejaron ahí.
    """

    CATALOGO = RAIZ / "docs" / "automatizacion" / "catalogo-scripts.md"

    def _fichas_y_scripts(self):
        texto = self.CATALOGO.read_text(encoding="utf-8")
        fichas = set(re.findall(r"### `(scripts/[^`]+\.py)`", texto))
        scripts = {f.relative_to(RAIZ).as_posix()
                   for f in SCRIPTS_DIR.rglob("*.py")
                   if "__pycache__" not in f.parts}
        return fichas, scripts

    def test_todo_script_tiene_su_ficha(self):
        fichas, scripts = self._fichas_y_scripts()
        faltan = sorted(scripts - fichas)
        self.assertEqual(faltan, [],
                         "scripts sin ficha en docs/automatizacion/catalogo-scripts.md: "
                         + ", ".join(faltan))

    def test_toda_ficha_apunta_a_un_script_existente(self):
        fichas, scripts = self._fichas_y_scripts()
        sobran = sorted(fichas - scripts)
        self.assertEqual(sobran, [],
                         "fichas del catálogo que apuntan a scripts inexistentes "
                         "(renombrados o borrados): " + ", ".join(sobran))

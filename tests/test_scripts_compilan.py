"""Smoke test: todos los scripts del pipeline deben compilar (sintaxis
válida). No los importa (muchos ejecutan lógica a nivel de módulo)."""

import py_compile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = RAIZ / "scripts"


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


if __name__ == "__main__":
    unittest.main()

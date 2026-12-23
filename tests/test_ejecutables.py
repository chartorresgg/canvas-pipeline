"""El catálogo de ejecutables/construir.py debe apuntar a archivos que existen
y no puede dejar un token en lo que se reparte."""

import importlib.util
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("construir", RAIZ / "ejecutables" / "construir.py")
construir = importlib.util.module_from_spec(_spec)
sys.modules["construir"] = construir
_spec.loader.exec_module(construir)

# No se versionan: cada equipo los tiene, o el constructor avisa que faltan.
SOLO_LOCALES = {"asignaturas_subgrupos.xlsx", construir.CALENDARIO}


class TestEjecutables(unittest.TestCase):
    def test_scripts_e_insumos_existen(self):
        for exe in construir.EJECUTABLES:
            with self.subTest(exe=exe.nombre):
                self.assertTrue((RAIZ / "scripts" / exe.script).is_file())
                for origen, _ in exe.insumos:
                    if origen.name not in SOLO_LOCALES:
                        self.assertTrue(origen.is_file(), origen)

    def test_nombres_unicos_y_sin_numero(self):
        nombres = [e.nombre for e in construir.EJECUTABLES]
        self.assertEqual(len(set(nombres)), 11)
        self.assertIn("matricula_por_nrc", nombres)

    def test_no_se_reparte_un_token(self):
        self.assertIn("ACCESS_TOKEN=tu_token_aqui\n", construir.ENV_EJEMPLO)

    def test_ningun_script_guarda_junto_a_su_codigo(self):
        """Dentro de un .exe, __file__ es temporal: lo escrito ahí se pierde."""
        for exe in construir.EJECUTABLES:
            texto = (RAIZ / "scripts" / exe.script).read_text(encoding="utf-8")
            for linea in texto.splitlines():
                if "__file__" in linea and "sys.path.insert" not in linea:
                    with self.subTest(exe=exe.nombre):
                        self.assertRegex(
                            linea, r"(carpeta_script|find_project_root|get_output_dir)\(__file__\)")


if __name__ == "__main__":
    unittest.main()

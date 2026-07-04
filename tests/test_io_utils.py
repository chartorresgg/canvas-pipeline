"""Pruebas de io_utils: detección de raíz del proyecto, rutas de salida y
validación de DataFrames."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import pandas as pd  # noqa: E402

from canvas_toolkit.io_utils import (  # noqa: E402
    find_project_root, get_output_dir, validate_columns,
    clean_dataframe, generate_timestamp,
)


class TestFindProjectRoot(unittest.TestCase):
    def test_encuentra_raiz_desde_script_profundo(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "canvas_toolkit").mkdir()
            script = raiz / "scripts" / "a" / "b" / "c" / "script.py"
            script.parent.mkdir(parents=True)
            script.write_text("# fake")
            self.assertEqual(find_project_root(script), raiz)

    def test_sin_marcador_usa_raiz_del_paquete(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "script.py"
            script.write_text("# fake")
            raiz = find_project_root(script)
            self.assertTrue((raiz / "canvas_toolkit").is_dir())


class TestGetOutputDir(unittest.TestCase):
    def test_crea_data_con_nombre_de_carpeta_del_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "canvas_toolkit").mkdir()
            script = raiz / "scripts" / "03_users" / "01_enrollments" / "s.py"
            script.parent.mkdir(parents=True)
            script.write_text("# fake")
            out = get_output_dir(script)
            self.assertEqual(out, raiz / "data" / "01_enrollments")
            self.assertTrue(out.is_dir())


class TestDataFrames(unittest.TestCase):
    def test_validate_columns_reporta_faltantes(self):
        df = pd.DataFrame({"A": [1], "B": [2]})
        self.assertEqual(validate_columns(df, ["A", "C"]), ["C"])
        self.assertEqual(validate_columns(df, ["A", "B"]), [])

    def test_clean_dataframe_elimina_filas_vacias_y_espacios(self):
        df = pd.DataFrame({"A": [" x ", None], "B": ["y", None]})
        limpio = clean_dataframe(df)
        self.assertEqual(len(limpio), 1)
        self.assertEqual(limpio.iloc[0]["A"], "x")

    def test_generate_timestamp_formato(self):
        ts = generate_timestamp()
        self.assertRegex(ts, r"^\d{8}_\d{6}$")


if __name__ == "__main__":
    unittest.main()

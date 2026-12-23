"""Pruebas de io_utils: detección de raíz del proyecto, rutas de salida y
validación de DataFrames."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import pandas as pd  # noqa: E402

from canvas_toolkit import io_utils  # noqa: E402
from canvas_toolkit.io_utils import (  # noqa: E402
    carpeta_script, find_project_root, get_output_dir, validate_columns,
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


class TestComoEjecutable(unittest.TestCase):
    """En un .exe todo cuelga de su carpeta: __file__ es temporal y se borra."""

    def test_insumos_e_informes_van_junto_al_exe(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp).resolve() / "notas"
            carpeta.mkdir()
            with mock.patch.object(sys, "frozen", True, create=True), \
                    mock.patch.object(sys, "executable", str(carpeta / "notas.exe")):
                self.assertEqual(carpeta_script("X:/temporal/a.py"), carpeta)
                self.assertEqual(find_project_root("X:/temporal/a.py"), carpeta)
                self.assertEqual(get_output_dir("X:/temporal/a.py"), carpeta / "data")

    def test_desde_el_codigo_usa_la_carpeta_del_script(self):
        self.assertEqual(carpeta_script(__file__), Path(__file__).resolve().parent)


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


class TestOneDrive(unittest.TestCase):
    """Resolución de rutas en OneDrive.

    El caso que motivó esto: cuando OneDrive resincroniza la cuenta sobre un
    perfil que ya tenía la carpeta, crea una variante "(1)" y deja la original
    vacía. Un script con la ruta fija al nombre sin sufijo deja de encontrar
    sus archivos en ese equipo, y con la ruta fija a "(1)" deja de funcionar
    en el otro.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = Path(self.tmp)
        self._patch = mock.patch.object(Path, "home", staticmethod(lambda: self.home))
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _crear(self, nombre):
        carpeta = self.home / nombre
        carpeta.mkdir(parents=True, exist_ok=True)
        return carpeta

    def test_la_carpeta_sin_sufijo_va_primero(self):
        self._crear(io_utils.CARPETA_ONEDRIVE + " (1)")
        self._crear(io_utils.CARPETA_ONEDRIVE)
        nombres = [c.name for c in io_utils.carpetas_onedrive()]
        self.assertEqual(nombres[0], io_utils.CARPETA_ONEDRIVE)

    def test_encuentra_el_archivo_en_la_variante_numerada(self):
        carpeta = self._crear(io_utils.CARPETA_ONEDRIVE + " (1)")
        self._crear(io_utils.CARPETA_ONEDRIVE)          # existe pero vacía
        (carpeta / "base.xlsx").write_text("x", encoding="utf-8")
        self.assertEqual(io_utils.resolver_en_onedrive("base.xlsx"),
                         carpeta / "base.xlsx")

    def test_gana_la_sin_sufijo_cuando_el_archivo_esta_en_ambas(self):
        sin = self._crear(io_utils.CARPETA_ONEDRIVE)
        con = self._crear(io_utils.CARPETA_ONEDRIVE + " (1)")
        for carpeta in (sin, con):
            (carpeta / "base.xlsx").write_text("x", encoding="utf-8")
        self.assertEqual(io_utils.resolver_en_onedrive("base.xlsx"),
                         sin / "base.xlsx")

    def test_devuelve_none_si_no_esta_en_ninguna(self):
        self._crear(io_utils.CARPETA_ONEDRIVE)
        self.assertIsNone(io_utils.resolver_en_onedrive("no_existe.xlsx"))

    def test_las_candidatas_se_listan_aunque_no_existan(self):
        # El mensaje de error necesita decir dónde se buscó, incluso si la
        # carpeta preferida no está en este equipo.
        self._crear(io_utils.CARPETA_ONEDRIVE + " (1)")
        candidatas = io_utils.candidatas_onedrive("sub", "base.xlsx")
        self.assertEqual(len(candidatas), 2)
        self.assertTrue(all(str(c).endswith("base.xlsx") for c in candidatas))

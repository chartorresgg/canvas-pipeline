"""Pruebas de las funciones puras del cargue de Aulas Máster.

El propio import del módulo es parte de la prueba: en v2 el script pedía
input() y validaba el ZIP al importarse; en v3 debe importarse limpio.
"""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

_RUTA = (Path(__file__).resolve().parent.parent
         / "scripts" / "02_courses" / "03_aulas_master" / "script_cargue_contenidos.py")
_spec = importlib.util.spec_from_file_location("script_cargue_contenidos", _RUTA)
aulas = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(aulas)


class TestSanitizeFilename(unittest.TestCase):
    def test_reemplaza_caracteres_invalidos(self):
        self.assertEqual(aulas.sanitize_filename('a<b>c:d"e.pdf'), "a_b_c_d_e.pdf")

    def test_trunca_nombres_largos(self):
        nombre = "x" * 300 + ".pdf"
        resultado = aulas.sanitize_filename(nombre)
        self.assertLessEqual(len(resultado), 255)
        self.assertTrue(resultado.endswith(".pdf"))


class TestLimpiarTexto(unittest.TestCase):
    def test_quita_tildes_y_separadores(self):
        self.assertEqual(aulas.limpiar_texto("Presentación_del Curso-1"), "presentaciondelcurso1")


class TestContenidoInteractivo(unittest.TestCase):
    def test_detecta_formatos_de_carpeta(self):
        archivos_ids = {
            "2. Material fundamental/U1_Material fundamental/story.html": 111,
            "2. Material fundamental/MF_U2/story.html": 222,
            "2. Material fundamental/U4_MF3/story.html": 333,
            "2. Material fundamental/U1_Lectura_Fundamental.pdf": 999,  # no es interactivo
            "3. Material de trabajo/U1_Taller.pdf": 888,
        }
        detectado = aulas.detectar_contenido_interactivo(archivos_ids)
        self.assertEqual(set(detectado.keys()), {1, 2, 4})
        self.assertEqual(detectado[1][0]["file_id"], 111)
        self.assertEqual(detectado[2][0]["file_id"], 222)
        self.assertEqual(detectado[4][0]["numero"], 3)  # U4_MF3 -> contenido 3

    def test_codigo_imagen_secuencial(self):
        self.assertEqual(aulas.generar_codigo_imagen_interactivo(1), "022ri01")
        self.assertEqual(aulas.generar_codigo_imagen_interactivo(12), "022ri12")


class TestCorregirEstructura(unittest.TestCase):
    def test_normaliza_carpetas_y_renombra_pdfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            raiz = base / "1_archivos"
            (raiz / "Presentacion").mkdir(parents=True)
            matfund = raiz / "material fundamental"
            matfund.mkdir()
            (matfund / "U1 Lectura fundamental.pdf").write_bytes(b"%PDF")
            comp = raiz / "complementos"
            comp.mkdir()
            (comp / "unidad 2 complementaria.pdf").write_bytes(b"%PDF")

            aulas.corregir_estructura_contenido(str(base))

            nueva_raiz = base / "1. Archivos"
            self.assertTrue(nueva_raiz.is_dir())
            self.assertTrue((nueva_raiz / "1. Presentación").is_dir())
            self.assertTrue(
                (nueva_raiz / "2. Material fundamental" / "U1_Lectura_Fundamental.pdf").is_file())
            self.assertTrue(
                (nueva_raiz / "4. Complementos" / "U2_Lectura_Complementaria.pdf").is_file())

    def test_sin_carpeta_archivos_lanza_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                aulas.corregir_estructura_contenido(tmp)


class TestConfiguracion(unittest.TestCase):
    def test_zip_dir_por_defecto_es_documents_del_usuario_actual(self):
        # Salvo override por AULAS_MASTER_ZIP_DIR, ZIP_DIR debe derivarse de la
        # carpeta del usuario actual (Path.home()), nunca de una ruta fija a
        # otro usuario. Comparar contra Path.home() ya cubre ambas cosas y no
        # depende de qué usuario ejecute las pruebas.
        if not os.getenv("AULAS_MASTER_ZIP_DIR"):
            self.assertEqual(aulas.ZIP_DIR, Path.home() / "Documents")

    def test_recursos_del_proceso_existen(self):
        # Los tres recursos versionados deben estar junto al script
        aulas.validar_recursos_del_proceso()  # no debe lanzar


if __name__ == "__main__":
    unittest.main()

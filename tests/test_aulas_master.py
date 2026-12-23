"""Pruebas de las funciones puras del cargue de Aulas Máster.

El propio import del módulo es parte de la prueba: en v2 el script pedía
input() y validaba el ZIP al importarse; en v3 debe importarse limpio.
"""

import importlib.util
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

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


class TestSimulacion(unittest.TestCase):
    """main() completo con un ZIP de ejemplo y un Canvas que rechaza escrituras."""

    def _correr(self, respuestas):
        real = mock.Mock()
        real.request.side_effect = AssertionError("la simulación escribió en Canvas")
        real.paginate.side_effect = lambda endpoint, **k: iter(
            [{"id": 7, "name": "Unidad 1 - Actividad formativa", "description": None}]
            if endpoint.endswith("/assignments") else [])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            with zipfile.ZipFile(tmp / "aula.zip", "w") as z:
                for nombre in ("Presentacion/index.html", "Cierre/index.html",
                               "Material Fundamental/U1 Actividad formativa.pdf",
                               "Material Fundamental/MF_U1/story.html"):
                    z.writestr("1. Archivos/" + nombre, "x")
            guardado = []
            with mock.patch.object(aulas, "ZIP_DIR", tmp), \
                    mock.patch.object(aulas, "CanvasClient", return_value=real), \
                    mock.patch.object(aulas.config, "validate", return_value=True), \
                    mock.patch.object(aulas.requests, "post",
                                      side_effect=AssertionError("subió un archivo")), \
                    mock.patch.object(aulas, "guardar_reporte_simulacion",
                                      side_effect=guardado.extend), \
                    mock.patch("builtins.input", side_effect=respuestas), \
                    mock.patch("builtins.print"):
                aulas.main()
            self.assertFalse((tmp / "aula_temp").exists())
        leidos = [c.args[0] for c in real.paginate.call_args_list]
        return [(f["Acción"], f["Destino"]) for f in guardado], leidos

    def test_curso_nuevo_lee_la_plantilla_y_no_escribe(self):
        cambios, leidos = self._correr(["1", "aula", "1", "1", "1", "1", "CURSO DE PRUEBA"])
        self.assertEqual(cambios[0], ("Crear curso", "CURSO DE PRUEBA"))
        self.assertEqual(sum(a == "Subir archivo" for a, _ in cambios), 4)
        self.assertIn(("Actualizar página", "front-del-curso"), cambios)
        self.assertIn(("Actualizar actividad", "7"), cambios)
        self.assertIn("courses/69243/assignments", leidos)

    def test_curso_existente_no_escribe(self):
        cambios, leidos = self._correr(["1", "aula", "2", "555"])
        self.assertNotIn("Crear curso", [a for a, _ in cambios])
        self.assertIn(("Actualizar página", "inicio-presentacion"), cambios)
        self.assertIn("courses/555/assignments", leidos)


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

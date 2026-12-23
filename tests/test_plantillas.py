"""Las plantillas vacías deben servirle al script que las lee.

Cada una se llena con los ejemplos de su propia hoja Instrucciones y se pasa
por el lector real. Si alguien renombra una columna en el código y no en la
plantilla, falla aquí y no en el equipo de quien la está usando.
"""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd
from openpyxl import load_workbook

RAIZ = Path(__file__).resolve().parents[1]
PLANTILLAS = RAIZ / "plantillas"
sys.path.insert(0, str(RAIZ))


def cargar(ruta):
    nombre = "plantilla_" + Path(ruta).stem
    spec = importlib.util.spec_from_file_location(nombre, RAIZ / "scripts" / ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nombre] = modulo
    spec.loader.exec_module(modulo)
    return modulo


def filas_instrucciones(libro):
    return [f[:5] for f in libro["Instrucciones"].iter_rows(min_row=7, values_only=True) if f[0]]


class TestPlantillas(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)

    def llena(self, nombre):
        libro = load_workbook(PLANTILLAS / f"{nombre}.xlsx")
        for hoja, columna, _, _, ejemplo in filas_instrucciones(libro):
            encabezados = [c.value for c in libro[hoja][1]]
            libro[hoja].cell(2, encabezados.index(columna) + 1, ejemplo)
        ruta = Path(self._tmp.name) / f"{nombre}.xlsx"
        libro.save(ruta)
        return ruta

    def test_estan_vacias(self):
        """Se versionan: una plantilla llena subiría datos personales."""
        for ruta in PLANTILLAS.glob("*.xlsx"):
            libro = load_workbook(ruta)
            for hoja in libro.sheetnames:
                if hoja != "Instrucciones":
                    with self.subTest(plantilla=ruta.name, hoja=hoja):
                        self.assertEqual(libro[hoja].max_row, 1)

    def test_instrucciones_describen_todas_las_columnas(self):
        for ruta in PLANTILLAS.glob("*.xlsx"):
            libro = load_workbook(ruta)
            descritas = [(f[0], f[1]) for f in filas_instrucciones(libro)]
            reales = [(h, c.value) for h in libro.sheetnames if h != "Instrucciones"
                      for c in libro[h][1]]
            with self.subTest(plantilla=ruta.name):
                self.assertEqual(descritas, reales)

    def test_el_readme_las_lista_todas(self):
        texto = (PLANTILLAS / "README.md").read_text(encoding="utf-8")
        for ruta in PLANTILLAS.glob("*.xlsx"):
            self.assertIn(f"`{ruta.name}`", texto)

    def test_columnas_requeridas(self):
        casos = {
            "GruposPorFranja": ("02_courses/01_pregrado_presencial/00_courses.py", 0),
            "matriculaciones": ("03_users/01_enrollments/00_enrollment.py", 0),
            "data_docentes": ("03_users/01_enrollments/00_docentes/01_enrollment_docentes.py",
                              "Docentes"),
        }
        for nombre, (script, hoja) in casos.items():
            with self.subTest(plantilla=nombre):
                columnas = pd.read_excel(self.llena(nombre), sheet_name=hoja).columns
                self.assertEqual(set(cargar(script).REQUIRED_COLUMNS) - set(columnas), set())

    def test_matriculaciones_se_interpreta(self):
        modulo = cargar("03_users/01_enrollments/00_enrollment.py")
        fila = pd.read_excel(self.llena("matriculaciones")).iloc[0]
        lector = next(v for v in vars(modulo).values() if hasattr(v, "_parse_row"))
        self.assertNotIn(None, lector._parse_row(None, fila))

    def test_duplicar_cursos(self):
        modulo = cargar("02_courses/duplicacion/duplicate_courses.py")
        ruta = self.llena("cursos")
        cliente = mock.Mock()
        cliente.get.return_value = {"id": 1, "name": "X"}
        with mock.patch.object(modulo, "CanvasClient", return_value=cliente), \
                mock.patch.object(modulo, "get_output_dir", return_value=ruta.parent), \
                mock.patch("builtins.print"):
            stats = modulo.process_courses_from_excel_concurrent(str(ruta), dry_run=True)
        self.assertEqual(stats["exitosos"], 1)

    def test_cursos_plantilla(self):
        columnas = set(pd.read_excel(self.llena("cursos_plantilla")).columns)
        self.assertEqual(columnas, {"NOMBRE_CURSO", "ID_SIS", "ACCOUNT_ID", "TERM_ID",
                                    "SOURCE_COURSE_ID"})

    def test_inventario(self):
        modulo = cargar("02_courses/03_aulas_master/inventario_aulas_master.py")
        dup, = modulo.leer_duplicaciones(self.llena("duplicar_master"))
        self.assertTrue(modulo.PATRON_AULA_MASTER.match(dup.nuevo_sis_id))
        disenos, rechazadas = modulo.leer_disenos(
            self.llena("diseno_instruccional_aulas_master"))
        self.assertEqual((len(disenos), rechazadas), (1, []))

    def test_profesores(self):
        modulo = cargar("02_courses/03_aulas_master/agregar_profesores_estudiantes.py")
        hojas = pd.read_excel(self.llena("cursos_para_profesores"), sheet_name=None)
        self.assertEqual(modulo.columna_de_curso(hojas["Datos"]), "curso_id")
        self.assertIsNone(modulo.columna_de_curso(hojas["Instrucciones"]))

    def test_matriculas_nrc(self):
        modulo = cargar("03_users/01_enrollments/03_matricula_por_nrc.py")
        roles = modulo.ROLES_CONOCIDOS
        solicitudes, errores = modulo.leer_archivo(self.llena("matriculas_nrc"), roles, roles[0])
        self.assertEqual(errores, [])
        self.assertEqual(len(solicitudes[0]["nrcs"]), 2)

    def test_paresmen(self):
        modulo = cargar("03_users/01_enrollments/01_paresmen/02_enrollment_paresmen.py")
        ruta = self.llena("paresmen")
        self.assertEqual(len(modulo.cargar_pares(ruta)), 1)
        cursos, advertencias = modulo.cargar_cursos(ruta)
        self.assertEqual((len(cursos), advertencias), (1, []))

    def test_ampliaciones(self):
        por_pidm = cargar("04_activities/ampliacion_tardios/01_ampliacion_por_pidm.py")
        registros, descartes = por_pidm.leer_entrada(self.llena("data_pidm"))
        self.assertEqual((registros, descartes), ([("146451", "202680")], []))

        por_sis = por_pidm.aps
        periodo = mock.Mock(canvas_term_id=1, ingreso="202680-K1")
        with mock.patch.object(por_sis, "resolver_periodo", return_value=periodo):
            filas, descartes = por_sis.leer_entrada(self.llena("data"), pd.DataFrame())
        self.assertEqual((len(filas), descartes), (1, []))

        registros, errores = por_sis.motor.leer_base_tardios(self.llena("estudiantes_tardíos"))
        self.assertEqual((len(registros), errores), (1, []))


if __name__ == "__main__":
    unittest.main()

"""Pruebas de canvas_toolkit.terms: lectura de terms_power_bi.csv, resolución
de periodos por INGRESO y selección de periodos vigentes.

El CSV real es un export manual que cambia cada semestre, así que las pruebas
escriben su propio archivo en un directorio temporal: lo que se verifica es la
lógica, no el contenido del export de turno.
"""

import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import pandas as pd  # noqa: E402

from canvas_toolkit.terms import (  # noqa: E402
    DIAS_RETROSPECTIVA, IngresoDeOtroNivel, IngresoNoEncontrado,
    IngresoSinTermCanvas, PeriodoSeleccionado, TermsFileNoEncontrado,
    buscar_por_term_id, cargar_terms, filtrar_por_nivel, resolver_periodo,
    rutas_candidatas_terms, seleccionar_periodos_vigentes, sugerir_ingresos,
    terms_file_path,
)

# Un CSV mínimo con los casos que importan: dos niveles, un periodo sin
# ID TERM CANVAS (hay decenas así en el archivo real) y fechas de inicio a
# ambos lados de hoy para el modo lote.
FILAS_BASE = [
    # INGRESO, ID TERM CANVAS, INICIO, FIN, MODALIDAD, NAME TERM, NIVEL
    ("202660-A1", 1001, "2020-01-15", "2020-03-15", "Virtual", "PRIMER 2020 PREGRADO", "Pregrado"),
    ("202660-B1", 1002, "2020-02-20", "2020-04-20", "Virtual", "PRIMER 2020 PREGRADO B", "Pregrado"),
    ("202680-K1", 1003, "2020-01-20", "2020-03-20", "Virtual", "PRIMER 2020 POSGRADO", "Posgrado"),
    ("202660-SN", None, "2020-05-01", "2020-07-01", "Virtual", "SIN TERMINO EN CANVAS", "Pregrado"),
]


def escribir_csv(directorio: Path, filas=FILAS_BASE, columnas=None) -> Path:
    """Crea un terms_power_bi.csv de prueba, con BOM como el real."""
    columnas = columnas or ["INGRESO", "ID TERM CANVAS", "INICIO DE CLASES",
                            "FIN DE CLASES", "MODALIDAD", "NAME TERM",
                            "NIVEL DE ESTUDIO"]
    path = directorio / "terms_power_bi.csv"
    pd.DataFrame(filas, columns=columnas).to_csv(path, index=False, encoding="utf-8-sig")
    return path


class TestCargarTerms(unittest.TestCase):
    def test_lee_el_bom_sin_ensuciar_la_primera_columna(self):
        with tempfile.TemporaryDirectory() as tmp:
            df = cargar_terms(escribir_csv(Path(tmp)))
            # Con encoding utf-8 (en vez de utf-8-sig) la columna llegaría
            # como "﻿INGRESO" y ningún lookup funcionaría.
            self.assertIn("INGRESO", df.columns)
            self.assertEqual(len(df), 4)

    def test_normaliza_el_ingreso_para_buscar(self):
        with tempfile.TemporaryDirectory() as tmp:
            df = cargar_terms(escribir_csv(Path(tmp)))
            self.assertEqual(list(df["_ingreso_norm"])[0], "202660-A1")

    def test_falla_con_mensaje_claro_si_faltan_columnas(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "terms_power_bi.csv"
            pd.DataFrame([("202660-A1", 1001)],
                         columns=["INGRESO", "ID TERM CANVAS"]).to_csv(path, index=False)
            with self.assertRaises(ValueError) as ctx:
                cargar_terms(path)
            self.assertIn("NIVEL DE ESTUDIO", str(ctx.exception))


class TestResolverPeriodo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.df = cargar_terms(escribir_csv(Path(self._tmp.name)))

    def tearDown(self):
        self._tmp.cleanup()

    def test_resuelve_ingreso_exacto(self):
        periodo = resolver_periodo("202660-A1", self.df)
        self.assertEqual(periodo.canvas_term_id, 1001)
        self.assertEqual(periodo.nivel_estudio, "Pregrado")
        self.assertEqual(periodo.inicio_clases, pd.Timestamp("2020-01-15"))

    def test_resuelve_sin_importar_mayusculas_ni_espacios(self):
        self.assertEqual(resolver_periodo("  202660-a1 ", self.df).canvas_term_id, 1001)

    def test_ingreso_inexistente_sugiere_parecidos(self):
        with self.assertRaises(IngresoNoEncontrado) as ctx:
            resolver_periodo("202660", self.df)
        # "202660" no es un INGRESO, pero es prefijo de tres: se ofrecen.
        self.assertIn("202660-A1", ctx.exception.sugerencias)

    def test_ingreso_de_otro_nivel_se_rechaza_diciendo_cual_es(self):
        with self.assertRaises(IngresoDeOtroNivel) as ctx:
            resolver_periodo("202680-K1", self.df, nivel="Pregrado")
        self.assertEqual(ctx.exception.nivel_real, "Posgrado")
        self.assertEqual(ctx.exception.nivel_esperado, "Pregrado")

    def test_ingreso_sin_id_term_canvas(self):
        with self.assertRaises(IngresoSinTermCanvas):
            resolver_periodo("202660-SN", self.df)

    def test_las_sugerencias_respetan_el_nivel(self):
        # Buscando en Posgrado no tiene sentido proponer ingresos de Pregrado
        # que después se van a rechazar.
        with self.assertRaises(IngresoNoEncontrado) as ctx:
            resolver_periodo("2026", self.df, nivel="Posgrado")
        self.assertEqual(ctx.exception.sugerencias, ["202680-K1"])


class TestBuscarPorTermId(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.df = cargar_terms(escribir_csv(Path(self._tmp.name)))

    def tearDown(self):
        self._tmp.cleanup()

    def test_encuentra_por_id_numerico(self):
        self.assertEqual(buscar_por_term_id(1002, self.df).ingreso, "202660-B1")

    def test_acepta_el_id_como_texto(self):
        self.assertEqual(buscar_por_term_id("1002", self.df).ingreso, "202660-B1")

    def test_id_desconocido_devuelve_none(self):
        self.assertIsNone(buscar_por_term_id(999999, self.df))

    def test_id_no_numerico_devuelve_none(self):
        self.assertIsNone(buscar_por_term_id("no-es-un-id", self.df))


class TestPeriodoSeleccionado(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.df = cargar_terms(escribir_csv(Path(self._tmp.name)))

    def tearDown(self):
        self._tmp.cleanup()

    def test_desde_periodo_usa_el_ingreso_como_etiqueta(self):
        sel = PeriodoSeleccionado.desde_periodo(resolver_periodo("202660-A1", self.df))
        self.assertEqual((sel.term_id, sel.etiqueta, sel.nivel), ("1001", "202660-A1", "Pregrado"))

    def test_desde_term_id_recupera_el_ingreso_si_esta_en_el_csv(self):
        sel = PeriodoSeleccionado.desde_term_id(1003, self.df)
        self.assertEqual(sel.etiqueta, "202680-K1")
        self.assertEqual(sel.nivel, "Posgrado")

    def test_desde_term_id_desconocido_queda_con_etiqueta_generica(self):
        sel = PeriodoSeleccionado.desde_term_id("999999", self.df)
        self.assertEqual((sel.term_id, sel.etiqueta), ("999999", "term-999999"))
        self.assertEqual(sel.nivel, "")
        self.assertEqual(sel.nombre, "")

    def test_sin_df_no_intenta_resolver(self):
        self.assertEqual(PeriodoSeleccionado.desde_term_id(1003).etiqueta, "term-1003")


class TestFiltrarPorNivel(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.df = cargar_terms(escribir_csv(Path(self._tmp.name)))

    def tearDown(self):
        self._tmp.cleanup()

    def test_filtra_ignorando_mayusculas(self):
        self.assertEqual(len(filtrar_por_nivel(self.df, "pregrado")), 3)

    def test_sin_nivel_devuelve_todo(self):
        self.assertEqual(len(filtrar_por_nivel(self.df, None)), 4)

    def test_sugerir_ingresos_limita_resultados(self):
        self.assertEqual(len(sugerir_ingresos("2026", self.df, limite=2)), 2)


class TestSeleccionarPeriodosVigentes(unittest.TestCase):
    """El modo lote: periodos que empiezan desde hace DIAS_RETROSPECTIVA."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        hoy = pd.Timestamp("2026-06-15")
        self.hoy = hoy
        # timedelta de la librería estándar y no pd.Timedelta: con NumPy 2.x
        # este último emite un DeprecationWarning al multiplicarse por un
        # entero "pelado" (misma razón que en seleccionar_periodos_vigentes).
        dia = timedelta(days=1)
        filas = [
            # muy viejo: fuera del rango
            ("P-VIEJO", 2001, str((hoy - dia * 60).date()), "2026-12-01", "V", "T", "Pregrado"),
            # empezo dentro de la ventana de retrospectiva: entra
            ("P-RECIEN", 2002, str((hoy - dia * 3).date()), "2026-12-01", "V", "T", "Pregrado"),
            # justo en el borde de la ventana: entra
            ("P-BORDE", 2003, str((hoy - dia * DIAS_RETROSPECTIVA).date()), "2026-12-01", "V", "T", "Pregrado"),
            # un dia antes del borde: fuera
            ("P-FUERA", 2004, str((hoy - dia * (DIAS_RETROSPECTIVA + 1)).date()), "2026-12-01", "V", "T", "Pregrado"),
            # futuro: entra
            ("P-FUTURO", 2005, str((hoy + dia * 30).date()), "2026-12-01", "V", "T", "Pregrado"),
            # futuro pero de otro nivel
            ("P-POSGRADO", 2006, str((hoy + dia * 10).date()), "2026-12-01", "V", "T", "Posgrado"),
            # futuro y sin termino en Canvas: se reporta aparte
            ("P-SINTERM", None, str((hoy + dia * 5).date()), "2026-12-01", "V", "T", "Pregrado"),
        ]
        self.df = cargar_terms(escribir_csv(Path(self._tmp.name), filas))

    def tearDown(self):
        self._tmp.cleanup()

    def test_incluye_futuros_y_recien_iniciados_del_nivel(self):
        periodos, _ = seleccionar_periodos_vigentes(self.df, self.hoy, "Pregrado")
        self.assertEqual([p.ingreso for p in periodos],
                         ["P-BORDE", "P-RECIEN", "P-FUTURO"])  # ordenados por inicio

    def test_reporta_los_que_no_tienen_id_term_canvas(self):
        _, sin_term = seleccionar_periodos_vigentes(self.df, self.hoy, "Pregrado")
        self.assertEqual(sin_term, ["P-SINTERM"])

    def test_sin_nivel_mezcla_los_dos(self):
        periodos, _ = seleccionar_periodos_vigentes(self.df, self.hoy, None)
        self.assertIn("P-POSGRADO", [p.ingreso for p in periodos])

    def test_nivel_sin_periodos_vigentes_devuelve_vacio(self):
        periodos, _ = seleccionar_periodos_vigentes(self.df, pd.Timestamp("2030-01-01"), "Pregrado")
        self.assertEqual(periodos, [])

    def test_la_ventana_es_de_cinco_semanas(self):
        """El rango acordado, fijado aquí y no solo en el comentario.

        Las demás pruebas usan la constante, así que pasan con cualquier
        valor: verifican el borde, no cuál es. Este lo ancla porque el rango
        lo comparten tres scripts y uno de ellos —01_fechas_actividades—
        decide con él qué periodos ofrece para ESCRIBIR fechas en Canvas.
        Ampliarlo sin querer le haría ofrecer periodos con más clases dadas.
        """
        self.assertEqual(timedelta(days=DIAS_RETROSPECTIVA), timedelta(weeks=5))

    def test_un_periodo_de_un_mes_atras_sigue_dentro(self):
        # El caso que motivó ampliar el rango: con las dos semanas de antes,
        # un periodo con un mes de clases se caía del lote y había que
        # teclearlo por INGRESO.
        periodos, _ = seleccionar_periodos_vigentes(
            self.df, self.hoy + timedelta(days=30), "Pregrado")
        self.assertIn("P-RECIEN", [p.ingreso for p in periodos])


class TestLocalizacionDelArchivo(unittest.TestCase):
    def test_la_variable_de_entorno_manda(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = escribir_csv(Path(tmp))
            anterior = os.environ.get("TERMS_FILE")
            os.environ["TERMS_FILE"] = str(path)
            try:
                self.assertEqual(terms_file_path(), path)
            finally:
                if anterior is None:
                    del os.environ["TERMS_FILE"]
                else:
                    os.environ["TERMS_FILE"] = anterior

    def test_la_ruta_canonica_esta_en_data_00_terms(self):
        # Con TERMS_FILE y FECHAS_SOURCE_DIR sin definir, la primera opción
        # debe ser data/00_terms/: si alguien mueve el archivo, este test
        # avisa antes de que falle en producción.
        entorno = {k: os.environ.pop(k) for k in ("TERMS_FILE", "FECHAS_SOURCE_DIR")
                   if k in os.environ}
        try:
            primera = rutas_candidatas_terms()[0]
            self.assertEqual(primera.parent.name, "00_terms")
            self.assertEqual(primera.parent.parent.name, "data")
        finally:
            os.environ.update(entorno)

    def test_error_util_si_no_existe_en_ninguna_ruta(self):
        entorno = {k: os.environ.pop(k) for k in ("TERMS_FILE", "FECHAS_SOURCE_DIR")
                   if k in os.environ}
        os.environ["TERMS_FILE"] = str(Path(tempfile.gettempdir()) / "no-existe-jamas.csv")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                # Se apunta la búsqueda a un árbol vacío para que ninguna
                # ruta candidata exista.
                from unittest.mock import patch
                with patch("canvas_toolkit.terms.find_project_root", return_value=Path(tmp)):
                    with self.assertRaises(TermsFileNoEncontrado) as ctx:
                        terms_file_path()
            self.assertIn("terms_power_bi.csv", str(ctx.exception))
            self.assertIn("TERMS_FILE", str(ctx.exception))
        finally:
            os.environ.pop("TERMS_FILE", None)
            os.environ.update(entorno)


if __name__ == "__main__":
    unittest.main()

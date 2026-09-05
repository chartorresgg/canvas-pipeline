"""Pruebas de las utilidades de consola compartidas (canvas_toolkit.cli)."""

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit.client import CanvasAPIError  # noqa: E402
from canvas_toolkit.cli import (  # noqa: E402
    a_fecha_local, a_iso_utc, contar, extraer_course_id, extraer_nombre_curso,
    formatear_fecha, leer_sis_de_archivo, resolver_cursos_por_id,
    resolver_cursos_por_sis,
)


class TestExtraerNombreCurso(unittest.TestCase):
    def test_toma_lo_que_sigue_al_ultimo_slash(self):
        self.assertEqual(
            extraer_nombre_curso("Bloque 1/Cálculo I-[Grupo 2]"),
            "Cálculo I-[Grupo 2]",
        )

    def test_sin_slash_devuelve_igual(self):
        self.assertEqual(extraer_nombre_curso("Cálculo I"), "Cálculo I")

    def test_none_o_vacio(self):
        self.assertEqual(extraer_nombre_curso(""), "")
        self.assertEqual(extraer_nombre_curso(None), "")


class TestFechas(unittest.TestCase):
    def test_a_fecha_local_resta_5_horas(self):
        # 05:00 UTC == 00:00 Colombia
        dt = a_fecha_local("2026-05-05T05:00:00Z")
        self.assertEqual(dt, datetime(2026, 5, 5, 0, 0, 0))
        self.assertIsNone(dt.tzinfo)

    def test_a_fecha_local_none(self):
        self.assertIsNone(a_fecha_local(None))
        self.assertIsNone(a_fecha_local(""))

    def test_formatear_fecha(self):
        self.assertEqual(formatear_fecha("2026-05-05T05:00:00Z"), "2026-05-05 05:00:00")
        self.assertEqual(formatear_fecha(None), "No definida")
        self.assertEqual(formatear_fecha("texto-raro"), "texto-raro")


class TestAIsoUtc(unittest.TestCase):
    """a_iso_utc es lo que usa 01_fechas_actividades para escribir en Canvas:
    si se rompe, se aplican fechas equivocadas a cursos reales."""

    def test_medianoche_local_es_las_5_utc_del_mismo_dia(self):
        self.assertEqual(a_iso_utc(datetime(2026, 5, 12, 0, 0, 0)), "2026-05-12T05:00:00Z")

    def test_cierre_nocturno_local_cae_en_el_dia_siguiente_utc(self):
        # 23:55:59 del 11 en Colombia son las 04:55:59 UTC del 12.
        self.assertEqual(a_iso_utc(datetime(2026, 5, 11, 23, 55, 59)), "2026-05-12T04:55:59Z")

    def test_es_el_inverso_exacto_de_a_fecha_local(self):
        for iso in ("2026-05-12T05:00:00Z", "2026-05-12T04:55:59Z",
                    "2026-01-01T00:00:00Z", "2026-12-31T19:00:00Z"):
            self.assertEqual(a_iso_utc(a_fecha_local(iso)), iso)


class TestContar(unittest.TestCase):
    def test_singular_y_plural(self):
        self.assertEqual(contar(1, "curso"), "1 curso")
        self.assertEqual(contar(3, "curso"), "3 cursos")
        self.assertEqual(contar(0, "curso"), "0 cursos")

    def test_plural_irregular_explicito(self):
        self.assertEqual(contar(2, "actividad", "actividades"), "2 actividades")



class TestExtraerCourseId(unittest.TestCase):
    """El ID pegado por el usuario: número suelto o URL del navegador."""

    def test_numero_suelto(self):
        self.assertEqual(extraer_course_id("96855"), "96855")
        self.assertEqual(extraer_course_id("  96855  "), "96855")

    def test_url_completa(self):
        self.assertEqual(
            extraer_course_id("https://poli.instructure.com/courses/96855"), "96855")
        self.assertEqual(
            extraer_course_id("https://poli.instructure.com/courses/96855/users"),
            "96855")

    def test_lo_que_no_es_un_curso(self):
        self.assertIsNone(extraer_course_id(""))
        self.assertIsNone(extraer_course_id("IPA-51176-202680-K1-10639"))
        # Una URL de otra sección no lleva el curso: no se puede adivinar.
        self.assertIsNone(extraer_course_id("https://poli.instructure.com/users/123"))


class TestLeerSisDeArchivo(unittest.TestCase):
    """La columna del ID SIS se reconoce con tolerancia; sin encabezado se
    usa la primera columna y su primera fila NO se pierde."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def _csv(self, contenido: str, nombre: str = "cursos.csv") -> Path:
        ruta = Path(self.dir.name) / nombre
        ruta.write_text(contenido, encoding="utf-8")
        return ruta

    def test_encabezado_id_sis(self):
        ruta = self._csv("ID_SIS\nIPA-51176-202680-K1-10639\nIPA-51176-202680-K1-10640\n")
        self.assertEqual(leer_sis_de_archivo(ruta),
                         ["IPA-51176-202680-K1-10639", "IPA-51176-202680-K1-10640"])

    def test_encabezado_alternativo_y_columnas_de_mas(self):
        ruta = self._csv("NOMBRE,CANVAS\nCálculo,IPA-51176-202680-K1-10639\n")
        self.assertEqual(leer_sis_de_archivo(ruta), ["IPA-51176-202680-K1-10639"])

    def test_sin_encabezado_conserva_la_primera_fila(self):
        ruta = self._csv("IPA-51176-202680-K1-10639\nIPA-51176-202680-K1-10640\n")
        self.assertEqual(leer_sis_de_archivo(ruta),
                         ["IPA-51176-202680-K1-10639", "IPA-51176-202680-K1-10640"])

    def test_ignora_vacios_y_espacios(self):
        ruta = self._csv("ID_SIS\n IPA-51176-202680-K1-10639 \n\n\n")
        self.assertEqual(leer_sis_de_archivo(ruta), ["IPA-51176-202680-K1-10639"])

    def test_excel(self):
        ruta = Path(self.dir.name) / "cursos.xlsx"
        pd.DataFrame({"SIS_ID": ["IPA-51176-202680-K1-10639"]}).to_excel(ruta, index=False)
        self.assertEqual(leer_sis_de_archivo(ruta), ["IPA-51176-202680-K1-10639"])

    def test_archivo_inexistente(self):
        with self.assertRaises(FileNotFoundError):
            leer_sis_de_archivo(Path(self.dir.name) / "no-existe.csv")


class TestResolverCursosDirecto(unittest.TestCase):
    """Un identificador que no resuelve se anota y los demás siguen."""

    def _client(self, por_id=None, por_sis=None):
        client = MagicMock()
        client.get.side_effect = lambda endpoint, **kw: (por_id or {}).get(endpoint)
        client.get_by_sis_course_id.side_effect = lambda sis, **kw: (por_sis or {}).get(sis)
        return client

    def test_por_id_agrupa_por_periodo_y_reporta_fallos(self):
        client = self._client(por_id={
            "courses/96855": {"id": 96855, "sis_course_id": "A-1-202680-K1-1",
                              "enrollment_term_id": 300},
            "courses/96860": {"id": 96860, "sis_course_id": "A-1-202680-K1-2",
                              "enrollment_term_id": 300},
        })
        seleccion, fallos = resolver_cursos_por_id(
            client, ["96855", "https://x/courses/96860", "99999", "pepito"])

        self.assertEqual(len(seleccion), 1, "mismo término => un solo grupo")
        periodo, cursos = seleccion[0]
        self.assertEqual(periodo.term_id, "300")
        self.assertEqual([c["id"] for c in cursos], [96855, 96860])
        self.assertEqual([f[0] for f in fallos], ["99999", "pepito"])

    def test_por_id_no_repite_el_mismo_curso(self):
        client = self._client(por_id={
            "courses/96855": {"id": 96855, "enrollment_term_id": 300}})
        seleccion, fallos = resolver_cursos_por_id(
            client, ["96855", "https://x/courses/96855/users", " 96855 "])
        self.assertEqual(sum(len(c) for _, c in seleccion), 1)
        self.assertEqual(fallos, [])

    def test_por_sis_usa_el_lookup_exacto(self):
        client = self._client(por_sis={
            "IPA-51176-202680-K1-10639": {"id": 96855, "enrollment_term_id": 300}})
        seleccion, fallos = resolver_cursos_por_sis(
            client, ["IPA-51176-202680-K1-10639", "NO-EXISTE-1"])

        client.get_by_sis_course_id.assert_any_call("IPA-51176-202680-K1-10639")
        self.assertEqual(sum(len(c) for _, c in seleccion), 1)
        self.assertEqual([f[0] for f in fallos], ["NO-EXISTE-1"])

    def test_curso_sin_termino_no_revienta(self):
        client = self._client(por_id={"courses/96855": {"id": 96855}})
        seleccion, fallos = resolver_cursos_por_id(client, ["96855"])
        self.assertEqual(fallos, [])
        self.assertEqual(seleccion[0][0].etiqueta, "sin periodo")

    def test_un_error_de_la_api_no_tumba_el_lote(self):
        client = MagicMock()

        def get(endpoint, **kw):
            if endpoint == "courses/96860":
                raise CanvasAPIError("500 Server Error")
            return {"id": 96855, "enrollment_term_id": 300}

        client.get.side_effect = get
        seleccion, fallos = resolver_cursos_por_id(client, ["96855", "96860"])
        self.assertEqual(sum(len(c) for _, c in seleccion), 1)
        self.assertEqual(len(fallos), 1)

if __name__ == "__main__":
    unittest.main()

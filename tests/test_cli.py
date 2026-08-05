"""Pruebas de las utilidades de consola compartidas (canvas_toolkit.cli)."""

import os
import unittest
from datetime import datetime

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit.cli import (  # noqa: E402
    a_fecha_local, a_iso_utc, contar, extraer_nombre_curso, formatear_fecha,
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


if __name__ == "__main__":
    unittest.main()

"""Pruebas de las utilidades de consola compartidas (canvas_toolkit.cli)."""

import os
import unittest
from datetime import datetime

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit.cli import (  # noqa: E402
    a_fecha_local, extraer_nombre_curso, formatear_fecha,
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


if __name__ == "__main__":
    unittest.main()

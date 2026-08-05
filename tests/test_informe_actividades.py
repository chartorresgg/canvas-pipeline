"""Pruebas del recorrido tolerante a fallos de 03_informe_actividades.py.

Lo que se protege aquí es la decisión de reintentar o no: un 403 de permisos
reintentado en una cuenta con cientos de cursos ajenos son cientos de
peticiones inútiles contra la cuota de la API, y un 5xx no reintentado es un
informe incompleto sin necesidad.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit import CanvasAPIError  # noqa: E402
from canvas_toolkit.terms import PeriodoSeleccionado  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "04_activities" / "assignments" / "03_informe_actividades.py"


def cargar_script():
    spec = importlib.util.spec_from_file_location("informe_actividades", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    modulo.ESPERA_ANTES_DE_REINTENTAR = 0  # las pruebas no esperan
    return modulo


informe = cargar_script()

PERIODO = PeriodoSeleccionado(term_id="1327", etiqueta="202660-B1")
CURSOS = [{"id": i, "name": f"Curso {i}"} for i in (1, 2, 3)]


def recorrer(accion, **kwargs):
    """Ejecuta _recorrer_cursos silenciando la salida de consola.

    Se redirige también stderr porque las barras de tqdm van ahí, no a
    stdout, y ensuciarían la salida de las pruebas."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return informe._recorrer_cursos([(PERIODO, CURSOS)], accion, **kwargs)


class TestValeReintentar(unittest.TestCase):
    def test_los_5xx_son_transitorios(self):
        for estado in (500, 502, 503, 504):
            self.assertTrue(informe._vale_reintentar(
                CanvasAPIError("x", estado, "boom", "op")), estado)

    def test_429_es_transitorio(self):
        self.assertTrue(informe._vale_reintentar(CanvasAPIError("x", 429, "too many", "op")))

    def test_403_de_throttling_si_se_reintenta(self):
        # Canvas usa 403 para "Rate Limit Exceeded" (así lo dice su doc de
        # Throttling), y eso sí se recupera solo.
        self.assertTrue(informe._vale_reintentar(
            CanvasAPIError("x", 403, "403 Forbidden (Rate Limit Exceeded)", "op")))

    def test_403_de_permisos_no_se_reintenta(self):
        self.assertFalse(informe._vale_reintentar(
            CanvasAPIError("x", 403, "user not authorized to perform that action", "op")))

    def test_404_y_401_no_se_reintentan(self):
        self.assertFalse(informe._vale_reintentar(CanvasAPIError("x", 404, "not found", "op")))
        self.assertFalse(informe._vale_reintentar(CanvasAPIError("x", 401, "bad token", "op")))

    def test_error_de_red_se_reintenta(self):
        # No es CanvasAPIError: no hay status que mirar y puede ser pasajero.
        self.assertTrue(informe._vale_reintentar(ConnectionError("se cayo la red")))


class TestRecorrerCursos(unittest.TestCase):
    def test_un_curso_roto_no_detiene_el_recorrido(self):
        procesados = []

        def accion(sel, curso):
            if curso["id"] == 2:
                raise CanvasAPIError("x", 403, "not authorized", "op")
            procesados.append(curso["id"])

        errores = recorrer(accion)
        self.assertEqual(procesados, [1, 3])
        self.assertEqual([e["Curso_ID"] for e in errores], [2])

    def test_fallo_transitorio_se_recupera_en_el_reintento(self):
        intentos, procesados = {}, []

        def accion(sel, curso):
            intentos[curso["id"]] = intentos.get(curso["id"], 0) + 1
            if curso["id"] == 2 and intentos[curso["id"]] == 1:
                raise CanvasAPIError("x", 503, "unavailable", "op")
            procesados.append(curso["id"])

        errores = recorrer(accion)
        self.assertEqual(errores, [])
        self.assertEqual(sorted(procesados), [1, 2, 3])

    def test_fallo_permanente_no_gasta_un_segundo_intento(self):
        intentos = {}

        def accion(sel, curso):
            intentos[curso["id"]] = intentos.get(curso["id"], 0) + 1
            if curso["id"] == 2:
                raise CanvasAPIError("x", 403, "not authorized", "op")

        errores = recorrer(accion)
        self.assertEqual(intentos[2], 1)
        self.assertEqual(errores[0]["Reintentado"], "No")

    def test_se_reintenta_una_sola_vez(self):
        intentos = {}

        def accion(sel, curso):
            intentos[curso["id"]] = intentos.get(curso["id"], 0) + 1
            if curso["id"] == 2:
                raise CanvasAPIError("x", 500, "sigue roto", "op")

        errores = recorrer(accion)
        self.assertEqual(intentos[2], 2)  # original + un reintento, no más
        self.assertEqual(errores[0]["Reintentado"], "Sí")

    def test_la_hoja_errores_identifica_periodo_y_curso(self):
        def accion(sel, curso):
            if curso["id"] == 2:
                raise CanvasAPIError("x", 404, "not found", "op")

        fila = recorrer(accion)[0]
        self.assertEqual(fila["Periodo"], "202660-B1")
        self.assertEqual(fila["Periodo_ID"], "1327")
        self.assertEqual(fila["Curso_Nombre"], "Curso 2")
        self.assertIn("404", fila["Error"])

    def test_se_puede_desactivar_el_reintento(self):
        intentos = {}

        def accion(sel, curso):
            intentos[curso["id"]] = intentos.get(curso["id"], 0) + 1
            if curso["id"] == 2:
                raise CanvasAPIError("x", 500, "roto", "op")

        recorrer(accion, reintentar=False)
        self.assertEqual(intentos[2], 1)


class TestFechasLocales(unittest.TestCase):
    """Las fechas del informe van en hora de Colombia; Canvas entrega UTC."""

    def test_convierte_a_hora_de_colombia(self):
        self.assertEqual(informe._fecha_local("2026-08-20T04:55:59Z"), "2026-08-19 23:55:59")

    def test_sin_fecha(self):
        self.assertEqual(informe._fecha_local(None), informe.SIN_FECHA)

    def test_dias_restantes_no_redondea_a_cero_lo_que_vence_hoy(self):
        from datetime import timedelta
        vence = (informe._ahora_local() + timedelta(hours=23)).strftime("%Y-%m-%d %H:%M:%S")
        fila = {"Fecha_Inicio": "x", "Fecha_Bloqueo": "x", "Fecha_Vencimiento": vence}
        proximas = informe._proximas_a_vencer([fila])
        self.assertEqual(len(proximas), 1)
        self.assertGreater(proximas[0]["Dias_Restantes"], 0)

    def test_ignora_lo_vencido_y_lo_lejano(self):
        from datetime import timedelta
        ahora = informe._ahora_local()
        filas = [
            {"Fecha_Inicio": "x", "Fecha_Bloqueo": "x",
             "Fecha_Vencimiento": (ahora - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")},
            {"Fecha_Inicio": "x", "Fecha_Bloqueo": "x",
             "Fecha_Vencimiento": (ahora + timedelta(days=40)).strftime("%Y-%m-%d %H:%M:%S")},
        ]
        self.assertEqual(informe._proximas_a_vencer(filas), [])


if __name__ == "__main__":
    unittest.main()

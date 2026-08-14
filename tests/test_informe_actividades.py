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
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import pandas as pd  # noqa: E402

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
    Devuelve (resultados, filas de error).

    Se redirige también stderr porque las barras de tqdm van ahí, no a
    stdout, y ensuciarían la salida de las pruebas."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        return informe._recorrer_cursos([(PERIODO, CURSOS)], accion, **kwargs)


class Contador:
    """Cuenta intentos por curso desde varios hilos.

    Un dict pelado bastaría mientras cada hilo toque solo su clave, pero
    entonces la prueba dependería de ese detalle: con lock, mide lo que
    quiere medir y no la suerte del planificador."""

    def __init__(self):
        self._valores = {}
        self._lock = threading.Lock()

    def contar(self, clave) -> int:
        with self._lock:
            self._valores[clave] = self._valores.get(clave, 0) + 1
            return self._valores[clave]

    def __getitem__(self, clave) -> int:
        return self._valores[clave]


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
        def accion(sel, curso):
            if curso["id"] == 2:
                raise CanvasAPIError("x", 403, "not authorized", "op")
            return curso["id"]

        resultados, errores = recorrer(accion)
        self.assertEqual(resultados, [1, 3])
        self.assertEqual([e["Curso_ID"] for e in errores], [2])

    def test_fallo_transitorio_se_recupera_en_el_reintento(self):
        intentos = Contador()

        def accion(sel, curso):
            if curso["id"] == 2 and intentos.contar(curso["id"]) == 1:
                raise CanvasAPIError("x", 503, "unavailable", "op")
            return curso["id"]

        resultados, errores = recorrer(accion)
        self.assertEqual(errores, [])
        self.assertEqual(sorted(resultados), [1, 2, 3])

    def test_fallo_permanente_no_gasta_un_segundo_intento(self):
        intentos = Contador()

        def accion(sel, curso):
            intentos.contar(curso["id"])
            if curso["id"] == 2:
                raise CanvasAPIError("x", 403, "not authorized", "op")

        _, errores = recorrer(accion)
        self.assertEqual(intentos[2], 1)
        self.assertEqual(errores[0]["Reintentado"], "No")

    def test_se_reintenta_una_sola_vez(self):
        intentos = Contador()

        def accion(sel, curso):
            intentos.contar(curso["id"])
            if curso["id"] == 2:
                raise CanvasAPIError("x", 500, "sigue roto", "op")

        _, errores = recorrer(accion)
        self.assertEqual(intentos[2], 2)  # original + un reintento, no más
        self.assertEqual(errores[0]["Reintentado"], "Sí")

    def test_la_hoja_errores_identifica_periodo_y_curso(self):
        def accion(sel, curso):
            if curso["id"] == 2:
                raise CanvasAPIError("x", 404, "not found", "op")

        fila = recorrer(accion)[1][0]
        self.assertEqual(fila["Periodo"], "202660-B1")
        self.assertEqual(fila["Periodo_ID"], "1327")
        self.assertEqual(fila["Curso_Nombre"], "Curso 2")
        self.assertIn("404", fila["Error"])

    def test_se_puede_desactivar_el_reintento(self):
        intentos = Contador()

        def accion(sel, curso):
            intentos.contar(curso["id"])
            if curso["id"] == 2:
                raise CanvasAPIError("x", 500, "roto", "op")

        recorrer(accion, reintentar=False)
        self.assertEqual(intentos[2], 1)


class TestParalelismo(unittest.TestCase):
    """El barrido va en varios hilos; el Excel no puede depender de eso."""

    def test_los_resultados_salen_en_el_orden_de_entrada(self):
        # Se invierte deliberadamente el orden de finalización: el curso 1
        # tarda más que el 3. Sin reordenar, el Excel saldría distinto en
        # cada corrida.
        def accion(sel, curso):
            time.sleep(0.05 * (4 - curso["id"]))
            return curso["id"]

        resultados, _ = recorrer(accion)
        self.assertEqual(resultados, [1, 2, 3])

    def test_los_errores_tambien_salen_ordenados(self):
        def accion(sel, curso):
            time.sleep(0.05 * (4 - curso["id"]))
            raise CanvasAPIError("x", 404, "not found", "op")

        _, errores = recorrer(accion)
        self.assertEqual([e["Curso_ID"] for e in errores], [1, 2, 3])

    def test_realmente_corre_en_paralelo(self):
        # Tres cursos de 0.3 s cada uno: en serie serían 0.9 s.
        def accion(sel, curso):
            time.sleep(0.3)
            return curso["id"]

        inicio = time.monotonic()
        recorrer(accion)
        self.assertLess(time.monotonic() - inicio, 0.6)

    def test_con_un_hilo_sigue_funcionando(self):
        # CANVAS_HILOS=1 es la vía de escape si Canvas empieza a limitar.
        with patch.dict(os.environ, {"CANVAS_HILOS": "1"}):
            self.assertEqual(informe._hilos(), 1)
            resultados, _ = recorrer(lambda sel, curso: curso["id"])
        self.assertEqual(resultados, [1, 2, 3])

    def test_hilos_se_acota_a_un_rango_sensato(self):
        casos = {"0": 1, "-4": 1, "99": informe.HILOS_MAXIMO,
                 "no-es-un-numero": informe.HILOS_POR_DEFECTO}
        for valor, esperado in casos.items():
            with patch.dict(os.environ, {"CANVAS_HILOS": valor}):
                self.assertEqual(informe._hilos(), esperado, valor)

    def test_sin_variable_de_entorno_usa_el_valor_por_defecto(self):
        entorno = {k: v for k, v in os.environ.items() if k != "CANVAS_HILOS"}
        with patch.dict(os.environ, entorno, clear=True):
            self.assertEqual(informe._hilos(), informe.HILOS_POR_DEFECTO)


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


class TestDiaDeLaSemana(unittest.TestCase):
    """El día se calcula sobre la hora de Colombia y con nombres propios, no
    con strftime('%A'): ese depende del locale del sistema."""

    def test_dia_en_espanol(self):
        # 2026-08-11 fue un martes.
        self.assertEqual(informe._dia_local("2026-08-11T15:00:00Z"), "Martes")

    def test_usa_el_dia_local_y_no_el_de_utc(self):
        # Martes 20:00 en Bogotá es miércoles 01:00 en UTC; el día que
        # interesa es el primero.
        self.assertEqual(informe._fecha_local("2026-08-12T01:00:00Z"),
                         "2026-08-11 20:00:00")
        self.assertEqual(informe._dia_local("2026-08-12T01:00:00Z"), "Martes")

    def test_sin_fecha(self):
        self.assertEqual(informe._dia_local(None), informe.SIN_FECHA)

    def test_fecha_ilegible(self):
        self.assertEqual(informe._dia_local("mañana"), informe.SIN_FECHA)


class TestActividadesOmitidas(unittest.TestCase):
    """Los nombres los teclea cada docente y casi nunca coinciden exactamente
    con la lista: 'Foro de dudas - Semana 3' es el mismo foro de dudas."""

    def test_omite_con_prefijo_o_sufijo(self):
        self.assertTrue(informe._se_omite("Foro de dudas - Semana 3"))
        self.assertTrue(informe._se_omite("Semana 3 - Foros de dudas"))
        self.assertTrue(informe._se_omite("Validación de módulo 2"))

    def test_ignora_tildes_y_mayusculas(self):
        self.assertTrue(informe._se_omite("VALIDACION DE MODULO"))
        self.assertTrue(informe._se_omite("validación de módulo"))

    def test_no_omite_una_actividad_normal(self):
        self.assertFalse(informe._se_omite("Entrega final"))
        self.assertFalse(informe._se_omite("Foro de discusión semana 2"))


class TestSumas(unittest.TestCase):
    """Canvas admite points_possible decimal; truncar hacía que el 'Resumen'
    contradijera al 'Detalle_Cursos'."""

    def test_total_conserva_los_decimales(self):
        self.assertEqual(informe._total(pd.Series([12.5, 12.5, 5.5])), 30.5)

    def test_total_limpia_el_ruido_de_coma_flotante(self):
        # 0.1 + 0.2 da 0.30000000000000004 en float puro, y eso acabaría
        # escrito tal cual en el Excel.
        self.assertEqual(informe._total(pd.Series([0.1, 0.2])), 0.3)

    def test_total_sobre_columna_vacia(self):
        # Una columna sin filas queda con dtype object (ver _a_dataframe).
        self.assertEqual(informe._total(pd.Series([], dtype=object)), 0.0)

    def test_conteo_devuelve_entero(self):
        total = informe._conteo(pd.Series([1, 2, 3]))
        self.assertEqual(total, 6)
        self.assertIsInstance(total, int)


class TestProcesarCurso(unittest.TestCase):
    """Las filas de curso y de actividad salen de la misma pasada; lo que se
    filtra o se añade aquí aparece en los DOS informes."""

    ACTIVIDADES = [
        {"id": 1, "name": "Entrega final", "points_possible": 30,
         "unlock_at": "2026-08-11T15:00:00Z", "due_at": "2026-08-15T04:55:00Z"},
        {"id": 2, "name": "Foro de dudas - Semana 1", "points_possible": 5},
        {"id": 3, "name": "Validación de módulo 2", "points_possible": 10},
    ]

    def _procesar(self, curso, actividades=None):
        with patch.object(informe, "_listar_actividades",
                          return_value=actividades if actividades is not None
                          else self.ACTIVIDADES):
            return informe._procesar_curso(None, PERIODO, curso)

    def test_las_omitidas_no_cuentan_en_los_totales(self):
        fila, filas_act, omitidas = self._procesar({"id": 7, "name": "Curso 7"})
        self.assertEqual(omitidas, 2)
        self.assertEqual(len(filas_act), 1)
        self.assertEqual(fila["Total_Actividades"], 1)
        # Sin el filtro serían 45: el foro y la validación no deben sumar.
        self.assertEqual(fila["Ponderacion_Total"], 30)

    def test_sis_id_nulo_no_revienta_y_queda_vacio(self):
        # Canvas manda sis_course_id: null para los cursos sin SIS; con
        # .get("sis_course_id", "") esto sería None y no cadena vacía.
        fila, _, _ = self._procesar({"id": 7, "name": "Curso 7",
                                     "sis_course_id": None})
        self.assertEqual(fila["Curso_SIS_ID"], "")

    def test_sis_id_presente(self):
        fila, filas_act, _ = self._procesar(
            {"id": 7, "name": "Curso 7", "sis_course_id": "CSC-51088-202630-S2-10963"})
        self.assertEqual(fila["Curso_SIS_ID"], "CSC-51088-202630-S2-10963")
        # También viaja a las filas de actividad, que comparten el dict base.
        self.assertEqual(filas_act[0]["Curso_SIS_ID"], "CSC-51088-202630-S2-10963")

    def test_columnas_de_dia_junto_a_su_fecha(self):
        _, filas_act, _ = self._procesar({"id": 7, "name": "Curso 7"})
        fila = filas_act[0]
        self.assertEqual(fila["dia_inicio"], "Martes")        # 11/08/2026
        self.assertEqual(fila["dia_fin"], "Viernes")          # 14/08 23:55 local
        self.assertEqual(fila["Fecha_Vencimiento"], "2026-08-14 23:55:00")

    def test_actividad_sin_fechas(self):
        _, filas_act, _ = self._procesar(
            {"id": 7, "name": "Curso 7"},
            [{"id": 1, "name": "Entrega", "points_possible": 10}])
        self.assertEqual(filas_act[0]["dia_inicio"], informe.SIN_FECHA)
        self.assertEqual(filas_act[0]["dia_fin"], informe.SIN_FECHA)

    def test_el_orden_de_las_claves_sigue_a_las_constantes(self):
        # _a_dataframe solo impone COLUMNAS_ACTIVIDAD cuando NO hay filas; con
        # filas, el orden del Excel es el de las claves del dict.
        _, filas_act, _ = self._procesar({"id": 7, "name": "Curso 7"})
        self.assertEqual(list(filas_act[0]), informe.COLUMNAS_ACTIVIDAD)

    def test_el_orden_de_la_fila_de_curso_sigue_a_su_constante(self):
        fila, _, _ = self._procesar({"id": 7, "name": "Curso 7"})
        self.assertEqual(list(fila), informe.COLUMNAS_CURSO)


class TestHojasSiemprePresentes(unittest.TestCase):
    """Las hojas condicionales rompían el consumo automático del Excel: un mes
    sin errores hacía desaparecer la hoja 'Errores', que es justamente la que
    avisa de datos incompletos."""

    HOJAS_PONDERACIONES = [
        "Detalle_Cursos", "Resumen", "Comparativa_Periodos",
        "Top_20_Actividades", "Top_20_Ponderacion", "Cursos_Sin_Actividades",
        "Errores",
    ]
    HOJAS_FECHAS = [
        "Actividades_Detalladas", "Resumen_Por_Cursos", "Estadisticas",
        "Proximas_30_Dias", "Sin_Fechas", "Errores",
    ]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._output_original = informe.OUTPUT_DIR
        informe.OUTPUT_DIR = Path(self._tmp.name)

    def tearDown(self):
        informe.OUTPUT_DIR = self._output_original
        self._tmp.cleanup()

    def _recoleccion_vacia(self):
        """Ni un curso, ni una actividad, ni un error: el peor caso para las
        hojas condicionales."""
        return informe.Recoleccion(seleccion=[(PERIODO, [])])

    def _generar(self, funcion, datos):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return funcion(datos)

    @staticmethod
    def _hojas(path):
        # Con `with`: en Windows, un ExcelFile abierto impide borrar el
        # directorio temporal en tearDown.
        with pd.ExcelFile(path) as xl:
            return xl.sheet_names

    def test_ponderaciones_escribe_todas_sus_hojas_sin_datos(self):
        path = self._generar(informe.generar_informe_ponderaciones, self._recoleccion_vacia())
        self.assertEqual(self._hojas(path), self.HOJAS_PONDERACIONES)

    def test_fechas_escribe_todas_sus_hojas_sin_datos(self):
        path = self._generar(informe.generar_informe_fechas, self._recoleccion_vacia())
        self.assertEqual(self._hojas(path), self.HOJAS_FECHAS)

    def test_las_hojas_vacias_conservan_sus_encabezados(self):
        path = self._generar(informe.generar_informe_fechas, self._recoleccion_vacia())
        errores = pd.read_excel(path, "Errores")
        self.assertEqual(list(errores.columns), informe.COLUMNAS_ERROR)
        self.assertTrue(errores.empty)
        self.assertEqual(list(pd.read_excel(path, "Proximas_30_Dias").columns),
                         informe.COLUMNAS_PROXIMAS)


class TestCancelacion(unittest.TestCase):
    """Ctrl+C durante un informe vuelve al menú y no deja basura en disco."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._output_original = informe.OUTPUT_DIR
        informe.OUTPUT_DIR = Path(self._tmp.name)

    def tearDown(self):
        informe.OUTPUT_DIR = self._output_original
        self._tmp.cleanup()

    def test_generar_atrapa_el_ctrl_c(self):
        def cancelar():
            raise KeyboardInterrupt

        salida = io.StringIO()
        with redirect_stdout(salida):
            informe._generar(cancelar)  # no debe propagarse
        self.assertIn("Cancelado", salida.getvalue())

    def test_generar_sigue_atrapando_los_errores_normales(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            informe._generar(lambda: (_ for _ in ()).throw(
                CanvasAPIError("x", 500, "boom", "op")))
        self.assertIn("La API de Canvas falló", salida.getvalue())

    def test_el_excel_no_queda_a_medias_si_se_cancela(self):
        path = informe.OUTPUT_DIR / "informe.xlsx"
        with self.assertRaises(KeyboardInterrupt):
            with informe._excel(path) as writer:
                pd.DataFrame({"a": [1]}).to_excel(writer, sheet_name="Una", index=False)
                raise KeyboardInterrupt  # a mitad de las hojas

        self.assertFalse(path.exists(), "quedó un informe incompleto")
        self.assertEqual(list(informe.OUTPUT_DIR.iterdir()), [],
                         "quedó el archivo temporal sin borrar")

    def test_el_excel_aparece_solo_cuando_esta_completo(self):
        path = informe.OUTPUT_DIR / "informe.xlsx"
        with informe._excel(path) as writer:
            pd.DataFrame({"a": [1]}).to_excel(writer, sheet_name="Una", index=False)
            # Mientras se escribe, el nombre definitivo todavía no existe.
            self.assertFalse(path.exists())
        self.assertTrue(path.exists())
        self.assertEqual([p.name for p in informe.OUTPUT_DIR.iterdir()], ["informe.xlsx"])


if __name__ == "__main__":
    unittest.main()

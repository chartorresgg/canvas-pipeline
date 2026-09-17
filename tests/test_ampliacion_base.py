"""Pruebas de la opción 6 de 02_ampliacion_actividades.py: ampliación por lote
desde la base de Excel compartida.

Lo que se protege aquí es lo que un reporte posterior ya no puede deshacer:

- Que una fecha DD/MM/YYYY no se lea al revés. En la base hay 139 fechas donde
  ambos números son <= 12, o sea 139 formas de aplicar el mes equivocado sin
  que nadie lo note.
- Que solo se procesen las solicitudes PENDIENTES: fila del día con unlock_at
  y lock_at vacías. Una fila con fechas ya se atendió; una con texto en
  unlock_at es un rechazo del analista. Reprocesar cualquiera de las dos
  reabre actividades en cursos cerrados.
- Que el nombre del examen empareje aunque falten tildes, que es el rechazo
  más repetido del archivo real.
- Que una fila que no se puede resolver se salte con su motivo y no arrastre
  al resto del lote.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import unittest
from unittest import mock
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "04_activities" / "assignments" / "02_ampliacion_actividades.py"


def cargar_script():
    spec = importlib.util.spec_from_file_location("ampliacion", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


amp = cargar_script()


def base_con(filas, ruta):
    """Escribe una base de Excel con las columnas reales del archivo."""
    columnas = ["username", "sis_course_id", "nombre_examen", "unlock_at",
                "lock_at", "Analista", "Fecha de solicitud", "# Caso"]
    df = pd.DataFrame(filas, columns=columnas)
    df.to_excel(ruta, sheet_name=amp.HOJA_AMPLIACIONES, index=False)
    return ruta


def fila(correo="ana@poligran.edu.co", sis="ECA-48801-202660-A1-10126",
         examen="Evaluacion final - Escenario 8", unlock=None, lock=None,
         solicitud="2026-08-31"):
    return {"username": correo, "sis_course_id": sis, "nombre_examen": examen,
            "unlock_at": unlock, "lock_at": lock, "Analista": "Camilo",
            "Fecha de solicitud": pd.Timestamp(solicitud) if solicitud else None,
            "# Caso": "TKTPOLI-1"}


# ── Fechas ───────────────────────────────────────────────────────────────

class TestLecturaDeFechas(unittest.TestCase):

    def test_el_dia_va_primero(self):
        """'06/07/2026' es 6 de julio. Leído a la americana serían 7 de junio:
        un mes de diferencia en la fecha de un examen."""
        self.assertEqual(amp._a_fecha("06/07/2026"), date(2026, 7, 6))
        self.assertEqual(amp._a_fecha("06/07/2026 23:59"), date(2026, 7, 6))

    def test_un_dia_mayor_que_doce_no_es_ambiguo(self):
        self.assertEqual(amp._a_fecha("13/06/2026 00:00"), date(2026, 6, 13))

    def test_acepta_una_fecha_real_de_excel(self):
        self.assertEqual(amp._a_fecha(pd.Timestamp("2026-08-31")), date(2026, 8, 31))
        self.assertEqual(amp._a_fecha(datetime(2026, 8, 31, 10, 30)), date(2026, 8, 31))

    def test_lo_que_no_es_fecha_devuelve_none(self):
        for valor in (None, "", "   ", float("nan"),
                      "No se encuentra estudinate en el curso"):
            self.assertIsNone(amp._a_fecha(valor), valor)


class TestCeldaVacia(unittest.TestCase):

    def test_vacios(self):
        for valor in (None, "", "   ", float("nan"), pd.NaT):
            self.assertTrue(amp._celda_vacia(valor), valor)

    def test_con_contenido(self):
        for valor in ("13/06/2026", 0, "No se ejecuta ampliación",
                      pd.Timestamp("2026-08-31")):
            self.assertFalse(amp._celda_vacia(valor), valor)


# ── Emparejamiento del nombre del examen ─────────────────────────────────

class TestClaveActividad(unittest.TestCase):

    def test_ignora_tildes(self):
        """En la base se escribe sin tildes y en Canvas puede llevarlas."""
        self.assertEqual(amp._clave_actividad("Evaluacion final - Escenario 8"),
                         amp._clave_actividad("Evaluación final - Escenario 8"))

    def test_ignora_mayusculas_y_espacios_de_mas(self):
        self.assertEqual(amp._clave_actividad("  QUIZ   -  Escenario 3 "),
                         amp._clave_actividad("Quiz - Escenario 3"))

    def test_no_confunde_actividades_distintas(self):
        self.assertNotEqual(amp._clave_actividad("Quiz - Escenario 3"),
                            amp._clave_actividad("Quiz - Escenario 4"))


# ── Selección de filas pendientes ────────────────────────────────────────

class TestLeerBase(unittest.TestCase):

    def leer(self, filas, fecha=date(2026, 8, 31)):
        with TemporaryDirectory() as tmp:
            ruta = base_con(filas, Path(tmp) / "base.xlsx")
            return amp.leer_base_ampliaciones(ruta, fecha)

    def test_una_fila_del_dia_sin_fechas_esta_pendiente(self):
        pendientes, descartadas, error = self.leer([fila()])
        self.assertIsNone(error)
        self.assertEqual(len(pendientes), 1)
        self.assertEqual(pendientes[0]["username"], "ana@poligran.edu.co")
        self.assertEqual(pendientes[0]["fila"], 2)
        self.assertEqual(descartadas, [])

    def test_una_fila_ya_atendida_no_se_reprocesa(self):
        pendientes, descartadas, _ = self.leer(
            [fila(unlock="05/09/2026 00:00", lock="08/09/2026 23:55")])
        self.assertEqual(pendientes, [])
        self.assertIn("ya tiene fechas", descartadas[0]["motivo"])

    def test_basta_una_de_las_dos_fechas_para_no_estar_pendiente(self):
        """64 filas del archivo real tienen unlock_at y no lock_at."""
        pendientes, _, _ = self.leer([fila(unlock="05/09/2026 00:00")])
        self.assertEqual(pendientes, [])
        pendientes, _, _ = self.leer([fila(lock="08/09/2026 23:55")])
        self.assertEqual(pendientes, [])

    def test_un_rechazo_escrito_en_unlock_at_no_se_procesa(self):
        """El analista usa unlock_at para responder por qué no se hizo."""
        pendientes, descartadas, _ = self.leer(
            [fila(unlock="No se ejecuta ampliación, revisar nombre de la actividad")])
        self.assertEqual(pendientes, [])
        self.assertEqual(len(descartadas), 1)

    def test_las_filas_de_otro_dia_no_se_miran_ni_se_reportan(self):
        pendientes, descartadas, _ = self.leer([fila(solicitud="2026-06-19")])
        self.assertEqual(pendientes, [])
        self.assertEqual(descartadas, [])

    def test_una_fila_sin_datos_clave_se_descarta_con_su_motivo(self):
        pendientes, descartadas, _ = self.leer([fila(examen=None)])
        self.assertEqual(pendientes, [])
        self.assertIn("nombre_examen", descartadas[0]["motivo"])

    def test_las_duplicadas_se_aplican_una_sola_vez(self):
        pendientes, descartadas, _ = self.leer([fila(), fila()])
        self.assertEqual(len(pendientes), 1)
        self.assertIn("duplicada", descartadas[0]["motivo"])

    def test_la_duplicada_se_detecta_aunque_cambien_tildes_o_mayusculas(self):
        pendientes, _, _ = self.leer([
            fila(examen="Evaluacion final - Escenario 8"),
            fila(examen="EVALUACIÓN FINAL - Escenario 8"),
        ])
        self.assertEqual(len(pendientes), 1)

    def test_una_hoja_sin_las_columnas_esperadas_da_error_claro(self):
        with TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "base.xlsx"
            pd.DataFrame([{"otra": 1}]).to_excel(
                ruta, sheet_name=amp.HOJA_AMPLIACIONES, index=False)
            pendientes, _, error = amp.leer_base_ampliaciones(ruta, date(2026, 8, 31))
        self.assertEqual(pendientes, [])
        self.assertIn("faltan columnas", error)

    def test_un_archivo_inexistente_no_revienta(self):
        pendientes, _, error = amp.leer_base_ampliaciones(
            Path("no_existe_en_ninguna_parte.xlsx"), date(2026, 8, 31))
        self.assertEqual(pendientes, [])
        self.assertTrue(error)

    def test_la_base_original_no_se_toca(self):
        """Se lee sobre una copia: el archivo compartido no se abre ni se
        bloquea, porque lo tienen abierto en Excel varias personas."""
        with TemporaryDirectory() as tmp:
            ruta = base_con([fila()], Path(tmp) / "base.xlsx")
            antes = ruta.stat().st_mtime_ns
            amp.leer_base_ampliaciones(ruta, date(2026, 8, 31))
            self.assertEqual(ruta.stat().st_mtime_ns, antes)


# ── Resolución contra Canvas ─────────────────────────────────────────────

class ClienteFalso:
    def __init__(self, estudiante=None, curso=None, matriculas=None):
        self._estudiante, self._curso = estudiante, curso
        self._matriculas = matriculas if matriculas is not None else [{"id": 1}]

    def get_by_sis_login_id(self, login_id, operation=""):
        return self._estudiante

    def get_by_sis_course_id(self, sis_course_id, params=None, operation=""):
        return self._curso

    def get(self, endpoint, params=None, operation=""):
        return self._matriculas


class TestResolverFila(unittest.TestCase):

    ESTUDIANTE = {"id": 271853, "name": "SOFIA MORENO LLANES"}
    CURSO = {"id": 102009, "name": "Curso"}

    def setUp(self):
        self._client = amp.client
        self._actividades = amp.obtener_actividades_con_datos_completos

    def tearDown(self):
        amp.client = self._client
        amp.obtener_actividades_con_datos_completos = self._actividades

    def montar(self, actividades=(), **kwargs):
        kwargs.setdefault("estudiante", self.ESTUDIANTE)
        kwargs.setdefault("curso", self.CURSO)
        amp.client = ClienteFalso(**kwargs)
        amp.obtener_actividades_con_datos_completos = lambda c, e: list(actividades)

    def test_empareja_la_actividad_aunque_falten_tildes(self):
        self.montar(actividades=[{"id": 7, "name": "Evaluación final - Escenario 8"}])
        datos, motivo = amp._resolver_fila(
            {"username": "a@b.co", "sis_course_id": "X",
             "nombre_examen": "Evaluacion final - Escenario 8"}, {})
        self.assertIsNone(motivo)
        self.assertEqual(datos["actividad"]["id"], 7)

    def test_estudiante_inexistente(self):
        self.montar(estudiante=None)
        datos, motivo = amp._resolver_fila(
            {"username": "nadie@b.co", "sis_course_id": "X", "nombre_examen": "Q"}, {})
        self.assertIsNone(datos)
        self.assertIn("estudiante no encontrado", motivo)

    def test_curso_inexistente(self):
        self.montar(curso=None)
        _, motivo = amp._resolver_fila(
            {"username": "a@b.co", "sis_course_id": "NO-1", "nombre_examen": "Q"}, {})
        self.assertIn("curso no encontrado", motivo)

    def test_estudiante_no_matriculado(self):
        """Es uno de los rechazos que los analistas escriben a mano hoy."""
        self.montar(matriculas=[], actividades=[{"id": 7, "name": "Q"}])
        _, motivo = amp._resolver_fila(
            {"username": "a@b.co", "sis_course_id": "X", "nombre_examen": "Q"}, {})
        self.assertIn("no está matriculado", motivo)

    def test_actividad_que_no_existe_sugiere_la_parecida(self):
        self.montar(actividades=[{"id": 7, "name": "Quiz - Escenario 3"}])
        _, motivo = amp._resolver_fila(
            {"username": "a@b.co", "sis_course_id": "X",
             "nombre_examen": "Quiz - Escenario 30"}, {})
        self.assertIn("no existe", motivo)
        self.assertIn("Quiz - Escenario 3", motivo)

    def test_las_actividades_del_curso_se_piden_una_sola_vez(self):
        llamadas = []
        self.montar(actividades=[{"id": 7, "name": "Q"}])
        real = amp.obtener_actividades_con_datos_completos

        def contar(course_id, student_id):
            llamadas.append((course_id, student_id))
            return real(course_id, student_id)

        amp.obtener_actividades_con_datos_completos = contar
        cache = {}
        for _ in range(3):
            amp._resolver_fila({"username": "a@b.co", "sis_course_id": "X",
                                "nombre_examen": "Q"}, cache)
        self.assertEqual(len(llamadas), 1)


class TestSolicitarCierreYApertura(unittest.TestCase):
    """La apertura es OPCIONAL y por defecto no se toca.

    Es la diferencia entre darle mas plazo al estudiante tardio y volver a
    esconderle una actividad que ya veia, asi que el default tiene que ser
    conservar y la alternativa tiene que costar teclear algo."""

    INICIO = datetime(2026, 9, 1, 0, 0)
    FIN = datetime(2026, 9, 30, 23, 55)

    def _pedir(self, *respuestas, preset=(INICIO, FIN)):
        contestadas = iter(respuestas)
        with mock.patch.object(amp, "solicitar_fechas_extension",
                               return_value=(preset[0], preset[1], False)), \
             mock.patch("builtins.input", lambda *a: next(contestadas)):
            return amp.solicitar_cierre_y_apertura("alcance")

    def test_por_defecto_se_conserva_la_apertura(self):
        """ENTER: fecha_inicio None, que es como el motor expresa
        'copiale al override la apertura de su actividad'."""
        inicio, fin = self._pedir("")
        self.assertIsNone(inicio)
        self.assertEqual(fin, self.FIN)

    def test_elegir_1_tambien_conserva(self):
        inicio, _ = self._pedir("1")
        self.assertIsNone(inicio)

    def test_se_puede_fijar_una_apertura_para_todos(self):
        inicio, fin = self._pedir("2", "10/09/2026")
        self.assertEqual(inicio, datetime(2026, 9, 10, 0, 0))
        self.assertEqual(fin, self.FIN)

    def test_enter_acepta_la_sugerencia_del_preset(self):
        """El inicio del preset ya se vio en la tabla: no hay que retecearlo."""
        inicio, _ = self._pedir("2", "")
        self.assertEqual(inicio, self.INICIO)

    def test_una_apertura_posterior_al_cierre_se_rechaza_y_se_vuelve_a_pedir(self):
        """Canvas rechazaria el override entero con 'Lock date cannot be
        before unlock date'. Mejor atajarlo antes de la corrida."""
        inicio, _ = self._pedir("2", "15/12/2026", "10/09/2026")
        self.assertEqual(inicio, datetime(2026, 9, 10, 0, 0))

    def test_una_fecha_mal_escrita_se_vuelve_a_pedir(self):
        inicio, _ = self._pedir("2", "10-09-2026", "10/09/2026")
        self.assertEqual(inicio, datetime(2026, 9, 10, 0, 0))

    def test_cancelar_el_cierre_cancela_todo(self):
        inicio, fin = self._pedir(preset=(None, None))
        self.assertIsNone(inicio)
        self.assertIsNone(fin)


class TestConservarInicioEnElOverride(unittest.TestCase):
    """Conservar el inicio es MANDARLO, no omitirlo.

    Omitir unlock_at dejaba al override sin fecha de apertura, y esa es la que
    vale para el estudiante: no hereda la de la actividad. Es un solo campo,
    pero decide si al estudiante se le da mas plazo conservando su apertura, o
    se le deja la actividad sin fecha de inicio."""

    def _payload(self, fecha_inicio="2026-09-01T00:00:00", override_existente=None,
                 unlock_base="2026-08-20T05:00:00Z", fecha_fin="2026-09-30T23:55:00"):
        capturado = {}

        class Respuesta:
            status_code = 201
            text = ""

        def request(metodo, endpoint, json=None, **kw):
            capturado["payload"] = json
            return Respuesta()

        with mock.patch.object(amp, "obtener_override_del_estudiante",
                               return_value=override_existente),              mock.patch.object(amp, "unlock_base_actividad",
                               return_value=unlock_base),              mock.patch.object(amp.client, "request", side_effect=request):
            amp.extender_actividad_estudiante(
                1, 2, 3, fecha_inicio, fecha_fin,
                "Quiz", {"name": "Estudiante"})
        return capturado["payload"]["assignment_override"]

    def test_con_inicio_none_se_copia_la_apertura_de_la_actividad(self):
        """Lo que "conservar el inicio" siempre quiso decir: el estudiante ve
        la actividad desde el mismo dia que sus companeros."""
        override = self._payload(fecha_inicio=None)
        self.assertEqual(override["unlock_at"], "2026-08-20T05:00:00Z")
        self.assertEqual(override["due_at"], "2026-09-30T23:55:00")
        self.assertEqual(override["lock_at"], "2026-09-30T23:55:00")

    def test_el_override_que_ya_tenia_apertura_manda_sobre_la_de_la_actividad(self):
        """Una apertura propia es una decision previa: no se le pisa."""
        override = self._payload(
            fecha_inicio=None,
            override_existente={"id": 42, "unlock_at": "2026-08-15T00:00:00Z"})
        self.assertEqual(override["unlock_at"], "2026-08-15T00:00:00Z")

    def test_un_override_viejo_sin_apertura_se_repara_con_la_de_la_actividad(self):
        """Los overrides creados antes de esto quedaron sin unlock_at.
        Volver a pasar la ampliacion tiene que arreglarlos."""
        override = self._payload(
            fecha_inicio=None, override_existente={"id": 42, "unlock_at": None})
        self.assertEqual(override["unlock_at"], "2026-08-20T05:00:00Z")

    def test_sin_apertura_que_heredar_no_se_manda_el_campo(self):
        """Una actividad sin unlock_at no tiene nada que copiar."""
        override = self._payload(fecha_inicio=None, unlock_base=None)
        self.assertNotIn("unlock_at", override)

    def test_no_se_manda_una_apertura_posterior_al_cierre(self):
        """Canvas rechaza el override entero con 'Lock date cannot be before
        unlock date': mejor ampliar sin apertura que no ampliar."""
        override = self._payload(fecha_inicio=None,
                                 unlock_base="2026-12-01T05:00:00Z")
        self.assertNotIn("unlock_at", override)
        self.assertEqual(override["due_at"], "2026-09-30T23:55:00")

    def test_por_defecto_se_sigue_mandando_unlock_at(self):
        """Las opciones 4, 5 y 6 comparten esta funcion: el default no cambia."""
        override = self._payload()
        self.assertEqual(override["unlock_at"], "2026-09-01T00:00:00")


class TestUnlockBaseActividad(unittest.TestCase):
    """La apertura que se copia es la BASE, no la efectiva del estudiante."""

    def setUp(self):
        amp._cache_assignments.clear()
        self.addCleanup(amp._cache_assignments.clear)

    def test_se_lee_de_la_cache_sin_pedirsela_a_canvas(self):
        amp._cache_assignments[9] = [{"id": 7, "unlock_at": "2026-08-20T05:00:00Z"}]
        with mock.patch.object(amp.client, "get") as get:
            self.assertEqual(amp.unlock_base_actividad(9, 7), "2026-08-20T05:00:00Z")
        get.assert_not_called()

    def test_si_no_esta_en_cache_se_pide(self):
        with mock.patch.object(amp.client, "get",
                               return_value={"unlock_at": "2026-08-20T05:00:00Z"}):
            self.assertEqual(amp.unlock_base_actividad(9, 7), "2026-08-20T05:00:00Z")

    def test_un_fallo_al_leerla_no_tumba_la_ampliacion(self):
        with mock.patch.object(amp.client, "get",
                               side_effect=amp.CanvasAPIError("500")):
            self.assertIsNone(amp.unlock_base_actividad(9, 7))


class TestCacheDeAssignments(unittest.TestCase):
    """La lista de actividades de un curso se pide una vez, no una por alumno.

    Con 7 estudiantes por curso de media, sin cache 6 de cada 7 llamadas son
    identicas. Lo que hay que proteger es que cachearla no mezcle a los
    estudiantes: el override personal se busca dentro de esa misma respuesta."""

    ASSIGNMENTS = [{
        "id": 10, "name": "Quiz A", "submission_types": ["online_quiz"],
        "quiz_id": None, "allowed_attempts": 1, "points_possible": 10,
        "due_at": "2026-08-01T05:00:00Z",
        "all_dates": [{"base": True, "due_at": "2026-08-01T05:00:00Z"}],
        "overrides": [{"id": 99, "student_ids": [777],
                       "due_at": "2026-12-01T05:00:00Z"}],
    }]

    def setUp(self):
        amp.limpiar_cache()
        self.addCleanup(amp.limpiar_cache)

    def _correr(self, estudiantes):
        llamadas = []

        def paginate(endpoint, params=None, **kw):
            if endpoint.endswith("/assignments"):
                llamadas.append(endpoint)
                return iter(self.ASSIGNMENTS)
            return iter([])

        resultados = []
        with mock.patch.object(amp.client, "paginate", side_effect=paginate), \
             mock.patch.object(amp, "obtener_submissions_estudiante_bulk", return_value={}), \
             mock.patch.object(amp, "obtener_submission_individual", return_value={}):
            for estudiante in estudiantes:
                resultados.append(
                    amp.obtener_actividades_con_datos_completos(500, estudiante))
        return resultados, llamadas

    def test_el_curso_se_consulta_una_sola_vez(self):
        _, llamadas = self._correr([555, 777, 555])
        self.assertEqual(len(llamadas), 1)

    def test_cada_estudiante_conserva_su_fecha_efectiva(self):
        """777 tiene override propio a diciembre; 555 no y se queda con la base.
        Si la cache devolviera lo ya calculado, 555 heredaria la fecha de 777."""
        (a555, a777, a555_otra), _ = self._correr([555, 777, 555])
        self.assertFalse(a555[0]["tiene_override_personal"])
        self.assertTrue(a777[0]["tiene_override_personal"])
        self.assertFalse(a555_otra[0]["tiene_override_personal"])
        self.assertEqual(a777[0]["due_at"], "2026-12-01T05:00:00Z")
        self.assertEqual(a555[0]["due_at"], "2026-08-01T05:00:00Z")

    def test_escribir_un_override_invalida_la_cache(self):
        """Tras aplicar una ampliacion la lista cacheada quedo vieja: si no se
        invalida, una consulta posterior diria que la actividad sigue vencida."""
        self._correr([555])
        self.assertIn(500, amp._cache_assignments)

        class Respuesta:
            status_code = 200
            text = ""

        with mock.patch.object(amp, "obtener_override_del_estudiante", return_value=None), \
             mock.patch.object(amp.client, "request", return_value=Respuesta()):
            amp.extender_actividad_estudiante(
                500, 10, 555, "2026-09-01T00:00:00", "2026-09-30T23:55:00",
                "Quiz A", {"name": "Estudiante"})
        self.assertNotIn(500, amp._cache_assignments)

    def test_la_fecha_base_no_la_mueve_el_override_de_otro(self):
        """Regresion de la corrida del 08/09/2026 (opcion 5).

        Al ampliarle a un estudiante, Canvas empieza a devolver all_dates con
        una entrada mas. Leer la fecha base de ahi -- sobre una lista cacheada
        por curso -- le mostraba a los COMPANEROS el calendario del ya
        ampliado: los 21 restantes de MYE-41203-202660-B1-14991 quedaron en
        'sin_vencidas' con la actividad todavia vencida para ellos.

        Aqui all_dates trae la fecha corrida a diciembre y due_at conserva la
        base de agosto. El estudiante sin override propio debe ver agosto."""
        assignments = [{
            "id": 10, "name": "Quiz A", "submission_types": ["online_quiz"],
            "quiz_id": None, "allowed_attempts": 1, "points_possible": 10,
            "due_at": "2026-08-01T05:00:00Z",
            "all_dates": [{"base": True, "due_at": "2026-12-01T05:00:00Z"}],
            "overrides": [{"id": 99, "student_ids": [777],
                           "due_at": "2026-12-01T05:00:00Z"}],
        }]

        def paginate(endpoint, params=None, **kw):
            if endpoint.endswith("/assignments"):
                return iter(assignments)
            return iter([])

        with mock.patch.object(amp.client, "paginate", side_effect=paginate), \
             mock.patch.object(amp, "obtener_submissions_estudiante_bulk", return_value={}), \
             mock.patch.object(amp, "obtener_submission_individual", return_value={}):
            companero = amp.obtener_actividades_con_datos_completos(500, 555)

        self.assertFalse(companero[0]["tiene_override_personal"])
        self.assertEqual(companero[0]["due_at"], "2026-08-01T05:00:00Z")


if __name__ == "__main__":
    unittest.main()

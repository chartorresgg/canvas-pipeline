"""Pruebas de los cinco scripts de creación de cursos y matrícula genérica.

Son los que quedaban escribiendo en Canvas sin ninguna prueba:

    02_courses/01_pregrado_presencial/00_courses.py
    02_courses/04_plantilla/00_crear_desde_plantilla.py
    02_courses/duplicacion/duplicate_courses.py
    03_users/01_enrollments/00_enrollment.py
    04_activities/assignments/01_fechas_actividades.py

Van juntos porque comparten las dos salvaguardas que importan y se prueban
igual:

- La IDEMPOTENCIA. Los tres de creación releen el mismo Excel en cada corrida
  y se saltan las filas ya marcadas. Sin eso, volver a ejecutar por un fallo a
  mitad de lote crea los cursos otra vez, duplicados y con el mismo SIS.
- El GUARDIA dry_run, que es la única forma de ver qué se va a crear antes de
  crearlo.

Y una que solo aplica a la matrícula genérica: desmatricular usa
task=conclude, que conserva calificaciones, y NUNCA delete. El script de pares
sí usa delete, deliberadamente; que cada uno mantenga el suyo es lo que se
fija aquí.

Nada de esto toca la red.
"""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent


def cargar(*tramos):
    """Carga por ruta un script que no se puede importar por nombre."""
    ruta = RAIZ.joinpath(*tramos)
    if not ruta.is_file():
        raise unittest.SkipTest(
            f"No se encontró {ruta.name} en {ruta.parent}. Si el script se "
            "renombró, actualiza la ruta en este archivo.")
    spec = importlib.util.spec_from_file_location(ruta.stem.lstrip("0_"), ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


cu = cargar("scripts", "02_courses", "01_pregrado_presencial", "00_courses.py")
pl = cargar("scripts", "02_courses", "04_plantilla", "00_crear_desde_plantilla.py")
du = cargar("scripts", "02_courses", "duplicacion", "duplicate_courses.py")
en = cargar("scripts", "03_users", "01_enrollments", "00_enrollment.py")


# ── Dobles de prueba ─────────────────────────────────────────────────────

class Respuesta:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class ClienteFalso:
    """Cliente que no sale a la red y anota lo que se le pide."""

    def __init__(self, respuesta_post=None, respuesta_request=None,
                 matriculas=None, respuesta_delete=True):
        self._post = respuesta_post if respuesta_post is not None else {"id": 999}
        self._request = respuesta_request or Respuesta(200, {"id": 999})
        self.matriculas = matriculas or {}
        self._delete_ok = respuesta_delete
        self.escrituras = []

    def get(self, endpoint, params=None, operation=None):
        if "/enrollments" in endpoint:
            course_id = int(endpoint.split("/")[1])
            return self.matriculas.get((course_id, (params or {}).get("user_id")), [])
        return {"id": 101, "name": "Curso"}

    def post(self, endpoint, data=None, operation=None):
        self.escrituras.append(("POST", endpoint, dict(data or {})))
        return self._post

    def put(self, endpoint, data=None, operation=None):
        self.escrituras.append(("PUT", endpoint, dict(data or {})))
        return {"id": 101}

    def delete(self, endpoint, params=None, operation=None):
        self.escrituras.append(("DELETE", endpoint, dict(params or {})))
        return {"success": True} if self._delete_ok else None

    def request(self, metodo, endpoint, **kwargs):
        self.escrituras.append((metodo, endpoint, kwargs))
        return self._request


class FilaFalsa(dict):
    """Una fila de pandas: get() con default, como la usan los scripts."""


# ══ Idempotencia ═════════════════════════════════════════════════════════

class TestIdempotenciaCreacionCursos(unittest.TestCase):
    """00_courses.py se salta las filas ya marcadas como creadas.

    El Excel se relee entero en cada corrida: sin esta marca, repetir el lote
    tras un fallo a mitad crea de nuevo los cursos que sí salieron.
    """

    def test_una_fila_marcada_como_creada_se_omite(self):
        self.assertTrue(cu._ya_creado("Creado"))

    def test_la_marca_se_reconoce_sin_importar_mayusculas_ni_espacios(self):
        """La escribe el propio script, pero también se corrige a mano."""
        for valor in ("creado", "CREADO", "  Creado  ", "CrEaDo"):
            self.assertTrue(cu._ya_creado(valor), valor)

    def test_una_fila_vacia_esta_pendiente(self):
        for valor in ("", "   ", None, float("nan")):
            self.assertFalse(cu._ya_creado(valor), repr(valor))

    def test_otro_texto_no_cuenta_como_creado(self):
        """Un 'Error' o una nota del analista no debe saltarse la fila."""
        for valor in ("Error", "Pendiente", "Revisar"):
            self.assertFalse(cu._ya_creado(valor), valor)

    def test_las_filas_se_separan_en_pendientes_y_omitidas(self):
        proc = cu.CourseCreationProcessor.__new__(cu.CourseCreationProcessor)
        df = mock.Mock()
        df.iterrows.return_value = [
            (0, FilaFalsa({"CURSO CREADO": "Creado"})),
            (1, FilaFalsa({"CURSO CREADO": ""})),
            (2, FilaFalsa({"CURSO CREADO": "Creado"})),
        ]
        pendientes, omitidas = proc._separar_filas(df)
        self.assertEqual([i for i, _ in pendientes], [1])
        self.assertEqual([i for i, _ in omitidas], [0, 2])


# ══ Creación de cursos ═══════════════════════════════════════════════════

class TestCrearCurso(unittest.TestCase):
    def test_el_curso_se_crea_en_la_cuenta_y_periodo_indicados(self):
        cliente = ClienteFalso()
        manager = cu.CourseManager.__new__(cu.CourseManager)
        manager.client = cliente
        manager.crear_curso("Cálculo I", "MYE-1-202680-K1-10639", account_id=10, term_id=77)

        metodo, endpoint, data = cliente.escrituras[0]
        self.assertEqual((metodo, endpoint), ("POST", "accounts/10/courses"))
        self.assertEqual(data["course[name]"], "Cálculo I")
        self.assertEqual(data["course[term_id]"], 77)
        self.assertEqual(data["course[sis_course_id]"], "MYE-1-202680-K1-10639")

    def test_sin_sis_no_se_manda_el_campo(self):
        """Mandar sis_course_id vacío hace que Canvas rechace la creación."""
        cliente = ClienteFalso()
        manager = cu.CourseManager.__new__(cu.CourseManager)
        manager.client = cliente
        manager.crear_curso("Curso suelto", None, account_id=10, term_id=77)
        self.assertNotIn("course[sis_course_id]", cliente.escrituras[0][2])

    def test_quien_crea_no_se_matricula_en_el_curso(self):
        """enroll_me=true dejaría al operador como docente de cada curso
        creado, decenas por lote."""
        cliente = ClienteFalso()
        manager = cu.CourseManager.__new__(cu.CourseManager)
        manager.client = cliente
        manager.crear_curso("Curso", None, account_id=10, term_id=77)
        self.assertEqual(cliente.escrituras[0][2]["course[enroll_me]"], "false")

    def test_la_migracion_apunta_al_curso_origen(self):
        cliente = ClienteFalso()
        manager = cu.CourseManager.__new__(cu.CourseManager)
        manager.client = cliente
        self.assertTrue(manager.migrar_contenido(101, 18418))

        _, endpoint, data = cliente.escrituras[0]
        self.assertEqual(endpoint, "courses/101/content_migrations")
        self.assertEqual(data["migration_type"], "course_copy_importer")
        self.assertEqual(data["settings[source_course_id]"], "18418")

    def test_una_migracion_sin_respuesta_no_se_da_por_buena(self):
        cliente = ClienteFalso()
        cliente.post = lambda *a, **k: None
        manager = cu.CourseManager.__new__(cu.CourseManager)
        manager.client = cliente
        self.assertFalse(manager.migrar_contenido(101, 18418))


class TestCrearDesdePlantilla(unittest.TestCase):
    def test_el_curso_se_crea_en_su_cuenta_con_sis_y_periodo(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(201, {"id": 202}))
        pl.crear_curso(cliente, "Curso nuevo", "10", "SIS-1", "77")

        metodo, endpoint, kwargs = cliente.escrituras[0]
        self.assertEqual((metodo, endpoint), ("POST", "accounts/10/courses"))
        curso = kwargs["json"]["course"]
        self.assertEqual(curso["name"], "Curso nuevo")
        self.assertEqual(curso["sis_course_id"], "SIS-1")
        self.assertEqual(curso["enrollment_term_id"], 77)

    def test_sin_sis_ni_periodo_esos_campos_no_viajan(self):
        """Mandarlos vacíos hace que Canvas rechace la creación."""
        cliente = ClienteFalso(respuesta_request=Respuesta(201, {"id": 202}))
        pl.crear_curso(cliente, "Curso suelto", "10", None, None)

        curso = cliente.escrituras[0][2]["json"]["course"]
        self.assertNotIn("sis_course_id", curso)
        self.assertNotIn("enrollment_term_id", curso)

    def test_un_error_al_crear_no_devuelve_curso(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(422))
        with mock.patch("builtins.print"):
            self.assertIsNone(pl.crear_curso(cliente, "X", "10", None, None))

    def test_la_migracion_desde_la_plantilla_apunta_al_origen(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(200, {"id": 5001}))
        pl.iniciar_migracion(cliente, 101, "18418")

        _, endpoint, kwargs = cliente.escrituras[0]
        self.assertEqual(endpoint, "courses/101/content_migrations")
        self.assertEqual(kwargs["json"]["migration_type"], "course_copy_importer")
        self.assertEqual(kwargs["json"]["settings"]["source_course_id"], 18418)


class TestDuplicarCursos(unittest.TestCase):
    def test_un_curso_existente_se_valida_con_su_nombre(self):
        existe, nombre = du.validate_course_exists(101, ClienteFalso())
        self.assertTrue(existe)
        self.assertEqual(nombre, "Curso")

    def test_un_curso_inexistente_no_se_duplica(self):
        cliente = ClienteFalso()
        cliente.get = lambda *a, **k: None
        existe, nombre = du.validate_course_exists(999, cliente)
        self.assertFalse(existe)
        self.assertIsNone(nombre)

    def test_el_curso_vacio_se_crea_en_la_cuenta_destino(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(201, {"id": 202}))
        self.assertEqual(du.create_empty_course("Copia", cliente), 202)
        self.assertEqual(cliente.escrituras[0][1],
                         f"accounts/{du.TARGET_ACCOUNT_ID}/courses")

    def test_un_error_al_crear_no_devuelve_id(self):
        """Devolver un id inventado encadenaría la migración a un curso que no
        existe."""
        cliente = ClienteFalso(respuesta_request=Respuesta(422))
        with mock.patch("builtins.print"):
            self.assertIsNone(du.create_empty_course("Copia", cliente))

    def test_la_migracion_devuelve_su_id_para_seguirla(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(200, {"id": 5001}))
        self.assertEqual(du.start_migration(101, 202, cliente), 5001)

    def test_una_migracion_rechazada_no_devuelve_id(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(500))
        with mock.patch("builtins.print"):
            self.assertIsNone(du.start_migration(101, 202, cliente))

    def test_el_estado_de_una_migracion_perdida_es_error(self):
        """Sin esto, el sondeo trataría la respuesta vacía como 'aún no
        termina' y esperaría para siempre."""
        cliente = ClienteFalso()
        cliente.get = lambda *a, **k: None
        self.assertEqual(du.check_migration_status(202, 5001, cliente), "error")

    def test_publicar_usa_el_evento_offer(self):
        cliente = ClienteFalso()
        self.assertTrue(du.publish_course(202, cliente))
        self.assertEqual(cliente.escrituras[0][2]["course[event]"], "offer")


# ══ Simulación de los dos scripts de creación ════════════════════════════

class TestSimulacionDuplicar(unittest.TestCase):
    """duplicate_courses.py no tenía dry-run ni confirmación: abrirlo con el
    Excel presente ya creaba y publicaba cursos."""

    def _correr(self, dry_run, cliente):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(du, "CanvasClient", return_value=cliente), \
                mock.patch.object(du, "get_output_dir", return_value=Path(tmp)), \
                mock.patch.object(du.time, "sleep"), mock.patch("builtins.print"):
            entrada = Path(tmp) / "cursos.xlsx"
            pd.DataFrame({"course_id": [101], "course_name": ["Cálculo"]}).to_excel(
                entrada, index=False)
            stats = du.process_courses_from_excel_concurrent(str(entrada), dry_run=dry_run)
            reporte = next(Path(tmp).glob("cursos_duplicados_*.xlsx"))
            return stats, reporte.name, pd.read_excel(reporte)

    def test_simular_no_escribe_en_canvas(self):
        cliente = ClienteFalso()
        stats, nombre, reporte = self._correr(True, cliente)
        self.assertEqual(cliente.escrituras, [])
        self.assertEqual(stats["exitosos"], 1)
        self.assertTrue(nombre.endswith("_simulado.xlsx"))
        self.assertEqual(reporte.loc[0, "Resultado"], "Simulado")

    def test_simular_informa_el_curso_inexistente(self):
        cliente = ClienteFalso()
        cliente.get = lambda *a, **k: None
        stats, _, reporte = self._correr(True, cliente)
        self.assertEqual(stats["errores"], 1)
        self.assertEqual(reporte.loc[0, "Resultado"], "Fallo")

    def test_la_ejecucion_real_crea_migra_y_publica(self):
        cliente = ClienteFalso(respuesta_request=Respuesta(201, {"id": 202}))
        cliente.get = lambda *a, **k: {"id": 101, "name": "Curso",
                                       "workflow_state": "completed"}
        _, nombre, reporte = self._correr(False, cliente)
        self.assertEqual([(m, e.split("/")[-1]) for m, e, _ in cliente.escrituras],
                         [("POST", "courses"), ("POST", "content_migrations"), ("PUT", "202")])
        self.assertNotIn("_simulado", nombre)
        self.assertEqual(reporte.loc[0, "Curso nuevo"], 202)


class ClienteLecturas(ClienteFalso):
    """Contesta los GET de request() según qué recursos existen."""

    def __init__(self, existentes, **kwargs):
        super().__init__(**kwargs)
        self.existentes = existentes

    def request(self, metodo, endpoint, **kwargs):
        if metodo == "GET":
            return Respuesta(200 if endpoint in self.existentes else 404)
        return super().request(metodo, endpoint, **kwargs)


class TestSimulacionPlantilla(unittest.TestCase):
    def _correr(self, filas, cliente, modo):
        with tempfile.TemporaryDirectory() as tmp:
            entrada = Path(tmp) / "cursos_plantilla.xlsx"
            pd.DataFrame(filas).to_excel(entrada, index=False)
            guardado = []
            with mock.patch.object(pl, "EXCEL_FILE", entrada), \
                    mock.patch.object(pl, "CanvasClient", return_value=cliente), \
                    mock.patch.object(pl, "preguntar_modo", return_value=modo), \
                    mock.patch.object(pl, "save_excel",
                                      side_effect=lambda d, r, **k: guardado.append((d, r))), \
                    mock.patch("builtins.input", side_effect=["10", "18418", ""]), \
                    mock.patch("builtins.print"), mock.patch.object(pl.tqdm, "write"):
                pl.main()
        return guardado[0]

    def test_simular_no_escribe_y_detecta_problemas(self):
        cliente = ClienteLecturas({"accounts/10", "courses/18418",
                                   "courses/sis_course_id:OCUPADO"})
        filas = [{"NOMBRE_CURSO": "Bueno", "ID_SIS": "LIBRE"},
                 {"NOMBRE_CURSO": "Choca", "ID_SIS": "OCUPADO"},
                 {"NOMBRE_CURSO": "Repite", "ID_SIS": "LIBRE"},
                 {"NOMBRE_CURSO": None, "ID_SIS": "OTRO"}]
        datos, ruta = self._correr(filas, cliente, True)
        self.assertEqual(cliente.escrituras, [])
        self.assertEqual([d["RESULTADO"] for d in datos],
                         ["Simulado", "Fallo", "Fallo", "Omitida"])
        self.assertTrue(ruta.name.endswith("_simulado.xlsx"))

    def test_la_ejecucion_real_crea_y_acepta_periodos_con_celdas_vacias(self):
        """Con una celda vacía, pandas entrega TERM_ID como 1343.0."""
        cliente = ClienteLecturas(set(), respuesta_request=Respuesta(201, {"id": 202}))
        datos, _ = self._correr([{"NOMBRE_CURSO": "A", "TERM_ID": 1343},
                                 {"NOMBRE_CURSO": "B", "TERM_ID": None}], cliente, False)
        self.assertEqual([d["RESULTADO"] for d in datos], ["Exitoso", "Exitoso"])
        self.assertEqual(cliente.escrituras[0][2]["json"]["course"]["enrollment_term_id"], 1343)


# ══ Matrícula genérica ═══════════════════════════════════════════════════

class TestEnrollmentGenerico(unittest.TestCase):
    """00_enrollment.py concluye; nunca borra."""

    def _manager(self, cliente):
        m = en.EnrollmentManager.__new__(en.EnrollmentManager)
        m.client = cliente
        return m

    def test_matricular_manda_usuario_y_rol(self):
        cliente = ClienteFalso()
        self._manager(cliente).enroll_user(101, 555, 3)

        metodo, endpoint, data = cliente.escrituras[0]
        self.assertEqual((metodo, endpoint), ("POST", "courses/101/enrollments"))
        self.assertEqual(data["enrollment[user_id]"], 555)
        self.assertEqual(data["enrollment[role_id]"], 3)

    def test_desmatricular_concluye_y_nunca_borra(self):
        """conclude conserva calificaciones e historial y es reversible.
        delete las destruye: lo usa el script de pares, a propósito, y este
        no debe adoptarlo por copiar código de allí."""
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 9001}]})
        with mock.patch("builtins.print"):
            self._manager(cliente).unenroll_user(101, 555)

        tareas = [params.get("task") for _, _, params in cliente.escrituras]
        self.assertEqual(tareas, ["conclude"])
        self.assertNotIn("delete", tareas)

    def test_se_concluyen_todas_las_matriculas_del_usuario(self):
        """Dejar una viva mantiene su acceso al curso."""
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 9001}, {"id": 9002}]})
        with mock.patch("builtins.print"):
            self.assertTrue(self._manager(cliente).unenroll_user(101, 555))
        self.assertEqual([e for _, e, _ in cliente.escrituras],
                         ["courses/101/enrollments/9001",
                          "courses/101/enrollments/9002"])

    def test_desmatricular_a_quien_no_esta_no_escribe_nada(self):
        cliente = ClienteFalso(matriculas={})
        with mock.patch("builtins.print"):
            self.assertTrue(self._manager(cliente).unenroll_user(101, 555))
        self.assertEqual(cliente.escrituras, [])

    def test_si_una_conclusion_falla_la_operacion_no_es_exitosa(self):
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 9001}, {"id": 9002}]},
                               respuesta_delete=False)
        with mock.patch("builtins.print"):
            self.assertFalse(self._manager(cliente).unenroll_user(101, 555))


# ══ Fechas de actividades ════════════════════════════════════════════════

fa = cargar("scripts", "04_activities", "assignments", "01_fechas_actividades.py")


class TestAplicarPlanDeFechas(unittest.TestCase):
    """01_fechas_actividades.py salta lo que ya tiene la fecha correcta.

    Reescribir una fecha idéntica no cambia nada en Canvas pero cuesta un
    request: en una re-corrida del mismo periodo eso era casi todo el tráfico
    de escritura, y la cuota de la API es única para el token.
    """

    def _coincidencia(self, assignment_id=77, cambia=True):
        return {"assignment_id": assignment_id, "actividad": "Quiz 1",
                "fecha_inicio": "2026-09-01T00:00:00",
                "fecha_fin": "2026-09-08T23:59:00", "cambia": cambia}

    def _plan(self, coincidencias):
        return fa.PlanCurso(course_id=101, coincidencias=coincidencias,
                            faltantes=[], extras=[])

    def test_una_actividad_que_cambia_se_escribe(self):
        cliente = ClienteFalso()
        aplicadas = fa.aplicar_plan(cliente, self._plan([self._coincidencia()]))

        metodo, endpoint, data = cliente.escrituras[0]
        self.assertEqual((metodo, endpoint), ("PUT", "courses/101/assignments/77"))
        self.assertEqual(data["assignment[unlock_at]"], "2026-09-01T00:00:00")
        self.assertEqual(data["assignment[due_at]"], "2026-09-08T23:59:00")
        self.assertTrue(aplicadas[0]["success"])
        self.assertFalse(aplicadas[0]["omitido"])

    def test_una_actividad_ya_correcta_no_se_reescribe(self):
        cliente = ClienteFalso()
        aplicadas = fa.aplicar_plan(
            cliente, self._plan([self._coincidencia(cambia=False)]))

        self.assertEqual(cliente.escrituras, [])
        self.assertTrue(aplicadas[0]["omitido"])

    def test_una_omitida_cuenta_como_correcta_no_como_fallo(self):
        """Si contara como fallo, el curso se marcaría sin procesar y la
        siguiente corrida volvería a intentarlo."""
        aplicadas = fa.aplicar_plan(
            ClienteFalso(), self._plan([self._coincidencia(cambia=False)]))
        self.assertTrue(aplicadas[0]["success"])

    def test_el_lock_se_alinea_con_la_fecha_de_entrega(self):
        """lock_at antes de due_at cierra la actividad antes de que venza."""
        cliente = ClienteFalso()
        fa.aplicar_plan(cliente, self._plan([self._coincidencia()]))
        data = cliente.escrituras[0][2]
        self.assertEqual(data["assignment[lock_at]"], data["assignment[due_at]"])

    def test_un_put_sin_respuesta_no_se_da_por_bueno(self):
        cliente = ClienteFalso()
        cliente.put = lambda *a, **k: None
        aplicadas = fa.aplicar_plan(cliente, self._plan([self._coincidencia()]))
        self.assertFalse(aplicadas[0]["success"])

    def test_solo_se_escriben_las_que_cambian(self):
        cliente = ClienteFalso()
        aplicadas = fa.aplicar_plan(cliente, self._plan([
            self._coincidencia(77, cambia=True),
            self._coincidencia(78, cambia=False),
            self._coincidencia(79, cambia=True),
        ]))
        self.assertEqual([e[1] for e in cliente.escrituras],
                         ["courses/101/assignments/77",
                          "courses/101/assignments/79"])
        self.assertEqual([a["omitido"] for a in aplicadas], [False, True, False])

if __name__ == "__main__":
    unittest.main()

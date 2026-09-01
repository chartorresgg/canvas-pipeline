"""Pruebas de 01_enrollment_docentes.py: a quién se matricula y a quién se saca.

Este script escribe matrículas de docentes en producción a partir de un Excel
que edita otra persona a mano. Lo que se protege aquí es lo que un reporte
posterior ya no arregla:

- Que el NRC del Excel resuelva al curso correcto. El índice se construye
  partiendo el sis_course_id por el último guion, así que dos cursos de
  términos distintos pueden compartir NRC y un fallo aquí matricula al docente
  en el curso equivocado.
- Que 0 y 1 en la columna "Matricular" no se confundan: 1 matricula, 0
  CONCLUYE todas las matrículas del usuario en ese curso. Leer uno por otro
  saca a un docente de su propio curso a mitad de semestre.
- Que una fila ya procesada (con estado escrito) no se vuelva a ejecutar.
- Que los números que pandas lee como float ("202630.0", "10963.0") se
  normalicen: un NRC con ".0" pegado no empareja con nada.
- Que una fila irresoluble se salte con su motivo sin arrastrar al lote.

Nada de esto toca la red: el cliente de Canvas se sustituye por un doble que
registra lo que se le pidió.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = (RAIZ / "scripts" / "03_users" / "01_enrollments" / "00_docentes"
          / "01_enrollment_docentes.py")


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("enrollment_docentes", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


ed = cargar_script()


# ── Dobles de prueba ─────────────────────────────────────────────────────

class ClienteFalso:
    """Cliente de Canvas que no sale a la red y anota lo que le piden.

    `cursos` son los que devuelve al paginar un término; `usuarios` mapea
    sis_user_id -> id de Canvas. Todo POST/DELETE queda en `escrituras`, que
    es lo que las pruebas inspeccionan.
    """

    def __init__(self, cursos=None, usuarios=None, matriculas=None):
        self.cursos = cursos or {}
        self.usuarios = usuarios or {}
        self.matriculas = matriculas or {}
        self.escrituras = []

    def paginate(self, endpoint, params=None, operation=None):
        term = (params or {}).get("enrollment_term_id")
        return self.cursos.get(term, [])

    def get(self, endpoint, params=None, operation=None):
        if endpoint.startswith("users/sis_user_id:"):
            pidm = endpoint.split(":", 1)[1]
            uid = self.usuarios.get(pidm)
            return {"id": uid} if uid else None
        if "/enrollments" in endpoint:
            course_id = int(endpoint.split("/")[1])
            user_id = (params or {}).get("user_id")
            return self.matriculas.get((course_id, user_id), [])
        return None

    def post(self, endpoint, data=None, operation=None):
        self.escrituras.append(("POST", endpoint, dict(data or {})))
        return {"id": 999}

    def delete(self, endpoint, params=None, operation=None):
        self.escrituras.append(("DELETE", endpoint, dict(params or {})))
        return {"id": 999}


def curso(course_id, sis_course_id):
    return {"id": course_id, "sis_course_id": sis_course_id}


def fila(matricular=1, periodo="202630", parte="S2", nrc="10963", pidm="146451",
         estado=None):
    """Una fila del Excel, con los nombres de columna reales."""
    datos = {
        "Matricular": matricular,
        "PERIODO": periodo,
        "PARTE PERIODO": parte,
        "NRC": nrc,
        "PIDM": pidm,
    }
    datos[ed.ESTADO_COLUMN] = estado
    return datos


# ── Resolución de identificadores ────────────────────────────────────────

class TestResolverCurso(unittest.TestCase):
    """El NRC del Excel tiene que llevar al curso correcto."""

    def _resolver(self, cursos_del_term):
        cliente = ClienteFalso(cursos={77: cursos_del_term})
        return ed.DocenteResolver(cliente, {"202630-S2": 77})

    def test_el_nrc_resuelve_al_curso_de_ese_nrc(self):
        resolver = self._resolver([
            curso(101, "CSC-51088-202630-S2-10963"),
            curso(102, "MYE-41211-202630-S2-20001"),
        ])
        course_id, motivo = resolver.resolver_course_id(77, "10963")
        self.assertEqual(course_id, 101)
        self.assertIsNone(motivo)

    def test_un_nrc_que_no_esta_no_devuelve_otro_curso(self):
        """Es el fallo caro: devolver "algún" curso matricularía al docente en
        el aula equivocada. Debe negarse, no aproximar."""
        resolver = self._resolver([curso(101, "CSC-51088-202630-S2-10963")])
        course_id, motivo = resolver.resolver_course_id(77, "99999")
        self.assertIsNone(course_id)
        self.assertIn("99999", motivo)

    def test_un_curso_sin_sis_course_id_no_rompe_el_indice(self):
        """Las aulas creadas a mano no tienen SIS; deben ignorarse, no
        reventar la resolución de las demás filas."""
        resolver = self._resolver([
            {"id": 100, "sis_course_id": None},
            curso(101, "CSC-51088-202630-S2-10963"),
        ])
        self.assertEqual(resolver.resolver_course_id(77, "10963")[0], 101)

    def test_el_indice_se_construye_una_sola_vez_por_termino(self):
        """Sin caché, cada fila del Excel repaginaría los cursos del término:
        cientos de llamadas para el mismo resultado."""
        cliente = ClienteFalso(cursos={77: [curso(101, "CSC-1-202630-S2-10963")]})
        llamadas = []
        original = cliente.paginate
        cliente.paginate = lambda *a, **k: (llamadas.append(1), original(*a, **k))[1]

        resolver = ed.DocenteResolver(cliente, {"202630-S2": 77})
        for _ in range(5):
            resolver.resolver_course_id(77, "10963")
        self.assertEqual(len(llamadas), 1)


class TestResolverPeriodoYUsuario(unittest.TestCase):
    def test_periodo_y_parte_se_combinan_para_buscar_el_termino(self):
        resolver = ed.DocenteResolver(ClienteFalso(), {"202630-S2": 77})
        self.assertEqual(resolver.resolver_canvas_term_id("202630", "S2"), (77, None))

    def test_un_periodo_desconocido_se_rechaza_con_su_motivo(self):
        resolver = ed.DocenteResolver(ClienteFalso(), {"202630-S2": 77})
        term_id, motivo = resolver.resolver_canvas_term_id("209999", "Z9")
        self.assertIsNone(term_id)
        self.assertIn("209999-Z9", motivo)

    def test_el_pidm_resuelve_al_usuario_de_canvas(self):
        resolver = ed.DocenteResolver(ClienteFalso(usuarios={"146451": 555}), {})
        self.assertEqual(resolver.resolver_user_id("146451"), (555, None))

    def test_un_pidm_inexistente_no_devuelve_usuario(self):
        resolver = ed.DocenteResolver(ClienteFalso(usuarios={}), {})
        user_id, motivo = resolver.resolver_user_id("000000")
        self.assertIsNone(user_id)
        self.assertIn("000000", motivo)


# ── Lectura del Excel ────────────────────────────────────────────────────

class TestParseRow(unittest.TestCase):
    """El Excel lo llena una persona y pandas lo reinterpreta al leerlo."""

    def setUp(self):
        self.proc = ed.DocenteEnrollmentProcessor.__new__(ed.DocenteEnrollmentProcessor)

    def test_uno_es_matricular_y_cero_es_desmatricular(self):
        self.assertEqual(self.proc._parse_row(fila(matricular=1))[0], 1)
        self.assertEqual(self.proc._parse_row(fila(matricular=0))[0], 0)

    def test_un_valor_distinto_de_0_o_1_invalida_la_fila(self):
        """Un 2 o un texto no puede interpretarse como una de las dos
        acciones: ante la duda, la fila se omite en vez de adivinar."""
        for valor in (2, -1, "sí", "", None):
            self.assertIsNone(self.proc._parse_row(fila(matricular=valor))[0],
                              f"'{valor}' no debería producir una acción")

    def test_los_numeros_leidos_como_float_pierden_el_punto_cero(self):
        """pandas lee 202630 como 202630.0; con el ".0" pegado el NRC no
        empareja con ningún curso y el PIDM con ningún usuario."""
        _, periodo, _, nrc, pidm, _ = self.proc._parse_row(
            fila(periodo="202630.0", nrc="10963.0", pidm="146451.0"))
        self.assertEqual((periodo, nrc, pidm), ("202630", "10963", "146451"))

    def test_una_fila_con_estado_escrito_ya_se_proceso(self):
        _, _, _, _, _, estado = self.proc._parse_row(fila(estado="OK"))
        self.assertEqual(estado, "OK")

    def test_una_fila_sin_estado_esta_pendiente(self):
        for vacio in (None, "", "   "):
            _, _, _, _, _, estado = self.proc._parse_row(fila(estado=vacio))
            self.assertEqual(estado, "")


# ── Escrituras contra Canvas ─────────────────────────────────────────────

class TestEscrituras(unittest.TestCase):
    """Qué se le pide exactamente a la API."""

    def test_matricular_usa_el_rol_de_docente(self):
        cliente = ClienteFalso()
        ed.EnrollmentManager(cliente).enroll_user(101, 555, ed.TEACHER_ROLE_ID)

        metodo, endpoint, data = cliente.escrituras[0]
        self.assertEqual(metodo, "POST")
        self.assertEqual(endpoint, "courses/101/enrollments")
        self.assertEqual(data["enrollment[user_id]"], 555)
        self.assertEqual(data["enrollment[role_id]"], ed.TEACHER_ROLE_ID)

    def test_desmatricular_concluye_y_nunca_borra(self):
        """task=conclude conserva calificaciones e historial y es reversible;
        task=delete las destruye. El script no debe usar delete jamás."""
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 9001}]})
        ed.EnrollmentManager(cliente).unenroll_user(101, 555)

        tareas = [params.get("task") for _, _, params in cliente.escrituras]
        self.assertEqual(tareas, ["conclude"])
        self.assertNotIn("delete", tareas)

    def test_desmatricular_a_quien_no_esta_matriculado_no_escribe_nada(self):
        cliente = ClienteFalso(matriculas={})
        self.assertTrue(ed.EnrollmentManager(cliente).unenroll_user(101, 555))
        self.assertEqual(cliente.escrituras, [])

    def test_se_concluyen_todas_las_matriculas_del_usuario_en_el_curso(self):
        """Un docente puede tener varias matrículas en el mismo curso (rol
        distinto, sección distinta). Dejar una viva mantiene su acceso."""
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 9001}, {"id": 9002}]})
        ed.EnrollmentManager(cliente).unenroll_user(101, 555)

        endpoints = [e for _, e, _ in cliente.escrituras]
        self.assertEqual(endpoints,
                         ["courses/101/enrollments/9001",
                          "courses/101/enrollments/9002"])


# ── Simulación ───────────────────────────────────────────────────────────

class TestSimulacion(unittest.TestCase):
    def _procesador(self, cliente, dry_run):
        proc = ed.DocenteEnrollmentProcessor.__new__(ed.DocenteEnrollmentProcessor)
        proc.dry_run = dry_run
        proc.max_retries = 1
        proc.resolver = ed.DocenteResolver(cliente, {"202630-S2": 77})
        proc.manager = ed.EnrollmentManager(cliente)
        return proc

    def _cliente(self):
        return ClienteFalso(cursos={77: [curso(101, "CSC-51088-202630-S2-10963")]},
                            usuarios={"146451": 555})

    def test_en_simulacion_no_se_escribe_nada_en_canvas(self):
        cliente = self._cliente()
        proc = self._procesador(cliente, dry_run=True)
        resultados = ed.DocenteEnrollmentProcessor._empty_results()

        with mock.patch.object(ed.tqdm, "write"):
            proc._procesar_fila(2, fila(), resultados)

        self.assertEqual(cliente.escrituras, [])
        self.assertEqual(resultados["successful_enrollments"], 1)
        self.assertTrue(resultados["processed_operations"][0]["simulado"])

    def test_en_ejecucion_real_si_se_escribe(self):
        cliente = self._cliente()
        proc = self._procesador(cliente, dry_run=False)
        resultados = ed.DocenteEnrollmentProcessor._empty_results()

        with mock.patch.object(ed.tqdm, "write"):
            proc._procesar_fila(2, fila(), resultados)

        self.assertEqual(len(cliente.escrituras), 1)
        self.assertEqual(cliente.escrituras[0][1], "courses/101/enrollments")

    def test_una_fila_ya_procesada_no_se_repite(self):
        cliente = self._cliente()
        proc = self._procesador(cliente, dry_run=False)
        resultados = ed.DocenteEnrollmentProcessor._empty_results()

        with mock.patch.object(ed.tqdm, "write"):
            proc._procesar_fila(2, fila(estado="OK"), resultados)

        self.assertEqual(cliente.escrituras, [])
        self.assertEqual(resultados["already_processed"], 1)

    def test_una_fila_irresoluble_se_salta_sin_tumbar_el_lote(self):
        cliente = self._cliente()
        proc = self._procesador(cliente, dry_run=False)
        resultados = ed.DocenteEnrollmentProcessor._empty_results()

        with mock.patch.object(ed.tqdm, "write"):
            proc._procesar_fila(2, fila(nrc="99999"), resultados)   # NRC inexistente
            proc._procesar_fila(3, fila(), resultados)              # esta sí resuelve

        self.assertEqual(resultados["skipped_rows"], 1)
        self.assertEqual(resultados["successful_enrollments"], 1)
        self.assertEqual(len(cliente.escrituras), 1)

    def test_un_error_de_la_api_al_resolver_no_tumba_el_lote(self):
        cliente = self._cliente()
        proc = self._procesador(cliente, dry_run=False)
        resultados = ed.DocenteEnrollmentProcessor._empty_results()

        def revienta(*a, **k):
            raise ed.CanvasAPIError("500 del servidor")
        cliente.paginate = revienta

        with mock.patch.object(ed.tqdm, "write"):
            proc._procesar_fila(2, fila(), resultados)

        self.assertEqual(resultados["skipped_rows"], 1)
        self.assertEqual(cliente.escrituras, [])


if __name__ == "__main__":
    unittest.main()

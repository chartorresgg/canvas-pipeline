"""Pruebas de 02_enrollment_paresmen.py: vaciar a un par y reasignarle cursos.

Es el script más destructivo del repositorio: retira TODAS las matrículas del
par —sin importar el rol— con task=delete, que borra en vez de concluir y no
tiene vuelta atrás. Lo que se protege aquí:

- Que la simulación no borre ni matricule. Es la única forma de ver qué se va
  a vaciar antes de vaciarlo.
- Que el retiro use delete y el alta el rol Observer, activo y sin notificar:
  un alta 'invited' deja al par sin acceso real hasta que acepte un correo.
- Que un curso que no resuelve NO se matricule, y que no arrastre a los demás.
- Que una fila con los dos identificadores se contraste: se resuelve por
  course_id, así que un sis_course_id pegado de otra fila pasaría inadvertido
  y el par acabaría en un curso que nadie pidió.
- Que una matrícula que no se pudo borrar se cuente como fallida y no como
  retirada, porque el resumen es lo que decide si se sigue matriculando.

Nada de esto toca la red.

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
SCRIPT = (RAIZ / "scripts" / "03_users" / "01_enrollments" / "01_paresmen"
          / "02_enrollment_paresmen.py")


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("enrollment_paresmen", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


pm = cargar_script()


# ── Dobles de prueba ─────────────────────────────────────────────────────

class ClienteFalso:
    """Cliente que no sale a la red y anota lo que se le pide.

    `cursos` mapea el identificador consultado -> datos del curso; lo que no
    esté devuelve None, que es como Canvas señala "no existe o sin permisos".
    """

    def __init__(self, cursos=None, borrado_ok=True):
        self.cursos = cursos or {}
        self.borrado_ok = borrado_ok
        self.escrituras = []

    def get(self, endpoint, params=None, operation=None):
        if endpoint.startswith("courses/"):
            return self.cursos.get(endpoint.split("/", 1)[1])
        return None

    def get_by_sis_course_id(self, sis):
        return self.cursos.get(sis)

    def post(self, endpoint, data=None, operation=None):
        self.escrituras.append(("POST", endpoint, dict(data or {})))
        return {"id": 9001}

    def delete(self, endpoint, params=None, operation=None):
        self.escrituras.append(("DELETE", endpoint, dict(params or {})))
        return {"success": True} if self.borrado_ok else None


def par():
    return pm.Par(canvas_user_id=555, user_id="P001", login_id="par@poligran.edu.co")


def curso_solicitado(fila=2, course_id="101", sis="", nombre="Curso"):
    return pm.CursoSolicitado(fila=fila, course_id=course_id,
                              sis_course_id=sis, nombre=nombre)


def matricula(enrollment_id=9001, course_id=101, rol="TeacherEnrollment", nombre=None):
    datos = {"id": enrollment_id, "course_id": course_id, "role": rol}
    if nombre:
        datos["course"] = {"name": nombre}
    return datos


def procesador(cliente, dry_run=False):
    """Un ParesProcessor sin pasar por __init__ (que crea cliente y lee Excel)."""
    p = pm.ParesProcessor.__new__(pm.ParesProcessor)
    p.dry_run = dry_run
    p.client = cliente
    p.manager = pm.ParesEnrollmentManager(cliente)
    p.resultados = []
    return p


# ── La simulación no toca nada ───────────────────────────────────────────

class TestSimulacion(unittest.TestCase):
    """Vaciar a un par es irreversible: la simulación es la última salida."""

    def test_en_simulacion_no_se_borra_ninguna_matricula(self):
        cliente = ClienteFalso()
        proc = procesador(cliente, dry_run=True)
        with mock.patch.object(pm.tqdm, "write"), mock.patch("builtins.print"):
            exitosas, fallidas = proc.limpiar_matriculas(
                par(), [matricula(9001, 101), matricula(9002, 102)])

        self.assertEqual((exitosas, fallidas), (2, 0),
                         "debe reportar lo que haría, para el resumen")
        self.assertEqual(cliente.escrituras, [],
                         "pero sin escribir nada en Canvas")

    def test_en_ejecucion_real_si_se_borra(self):
        cliente = ClienteFalso()
        proc = procesador(cliente, dry_run=False)
        with mock.patch.object(pm.tqdm, "write"), mock.patch("builtins.print"):
            proc.limpiar_matriculas(par(), [matricula(9001, 101)])

        metodo, endpoint, params = cliente.escrituras[0]
        self.assertEqual(metodo, "DELETE")
        self.assertEqual(endpoint, "courses/101/enrollments/9001")
        self.assertEqual(params["task"], "delete")


# ── Retiro de matrículas ─────────────────────────────────────────────────

class TestLimpiarMatriculas(unittest.TestCase):
    def test_se_retiran_todas_sin_importar_el_rol(self):
        """El proceso vacía al par por completo: dejar viva una matrícula de
        otro rol le mantendría acceso a un curso que ya no le toca."""
        cliente = ClienteFalso()
        proc = procesador(cliente)
        with mock.patch.object(pm.tqdm, "write"), mock.patch("builtins.print"):
            exitosas, _ = proc.limpiar_matriculas(par(), [
                matricula(9001, 101, "TeacherEnrollment"),
                matricula(9002, 102, "ObserverEnrollment"),
                matricula(9003, 103, "TaEnrollment"),
            ])
        self.assertEqual(exitosas, 3)
        self.assertEqual(len(cliente.escrituras), 3)

    def test_un_borrado_fallido_cuenta_como_fallido(self):
        """Si se contara como retirada, el resumen daría al par por vacío y se
        matricularía encima de cursos viejos."""
        cliente = ClienteFalso(borrado_ok=False)
        proc = procesador(cliente)
        with mock.patch.object(pm.tqdm, "write"), mock.patch("builtins.print"):
            exitosas, fallidas = proc.limpiar_matriculas(par(), [matricula()])
        self.assertEqual((exitosas, fallidas), (0, 1))

    def test_sin_matriculas_no_se_llama_a_canvas(self):
        cliente = ClienteFalso()
        proc = procesador(cliente)
        with mock.patch("builtins.print"):
            self.assertEqual(proc.limpiar_matriculas(par(), []), (0, 0))
        self.assertEqual(cliente.escrituras, [])

    def test_el_nombre_del_curso_cae_al_id_cuando_no_viene(self):
        """Canvas solo anida el curso si se pidió con include; el reporte no
        puede quedarse sin referencia."""
        self.assertEqual(
            pm.ParesProcessor._nombre_curso_de_matricula(matricula(course_id=101)),
            "(curso 101)")
        self.assertEqual(
            pm.ParesProcessor._nombre_curso_de_matricula(
                matricula(course_id=101, nombre="Cálculo I")),
            "Cálculo I")


# ── Alta como Observer ───────────────────────────────────────────────────

class TestMatricularObserver(unittest.TestCase):
    def test_se_matricula_con_el_rol_observer(self):
        cliente = ClienteFalso()
        pm.ParesEnrollmentManager(cliente).matricular_observer(101, 555)

        metodo, endpoint, data = cliente.escrituras[0]
        self.assertEqual((metodo, endpoint), ("POST", "courses/101/enrollments"))
        self.assertEqual(data["enrollment[role_id]"], pm.OBSERVER_ROLE_ID)
        self.assertEqual(data["enrollment[user_id]"], 555)

    def test_el_alta_es_activa_y_sin_notificar(self):
        """Un alta 'invited' deja al par sin acceso hasta que acepte un correo,
        y notify=true le manda un mensaje por cada curso del lote."""
        cliente = ClienteFalso()
        pm.ParesEnrollmentManager(cliente).matricular_observer(101, 555)

        data = cliente.escrituras[0][2]
        self.assertEqual(data["enrollment[enrollment_state]"], "active")
        self.assertEqual(data["enrollment[notify]"], "false")


# ── Resolución de cursos ─────────────────────────────────────────────────

class TestResolverCursos(unittest.TestCase):
    def test_un_curso_existente_se_resuelve(self):
        cliente = ClienteFalso(cursos={"101": {"id": 101, "name": "Cálculo I"}})
        curso = curso_solicitado(course_id="101")
        with mock.patch.object(pm, "tqdm", lambda x, **k: x):
            procesador(cliente).resolver_cursos([curso])

        self.assertEqual(curso.canvas_course_id, 101)
        self.assertEqual(curso.nombre_canvas, "Cálculo I")
        self.assertIsNone(curso.error)

    def test_un_curso_inexistente_queda_marcado_y_no_se_matricula(self):
        cliente = ClienteFalso(cursos={})
        curso = curso_solicitado(course_id="999")
        with mock.patch.object(pm, "tqdm", lambda x, **k: x):
            procesador(cliente).resolver_cursos([curso])

        self.assertIsNone(curso.canvas_course_id)
        self.assertIsNotNone(curso.error)

    def test_una_fila_mala_no_arrastra_a_las_buenas(self):
        cliente = ClienteFalso(cursos={"101": {"id": 101, "name": "Cálculo I"}})
        bueno, malo = curso_solicitado(course_id="101"), curso_solicitado(course_id="999")
        with mock.patch.object(pm, "tqdm", lambda x, **k: x):
            procesador(cliente).resolver_cursos([malo, bueno])

        self.assertIsNotNone(malo.error)
        self.assertEqual(bueno.canvas_course_id, 101)

    def test_se_resuelve_por_sis_cuando_no_hay_course_id(self):
        cliente = ClienteFalso(
            cursos={"MYE-41211-202680-K1-10639": {"id": 202, "name": "Estadística"}})
        curso = curso_solicitado(course_id="", sis="MYE-41211-202680-K1-10639")
        with mock.patch.object(pm, "tqdm", lambda x, **k: x):
            procesador(cliente).resolver_cursos([curso])
        self.assertEqual(curso.canvas_course_id, 202)

    def test_un_error_de_la_api_no_tumba_el_lote(self):
        cliente = ClienteFalso()
        cliente.get = mock.Mock(side_effect=pm.CanvasAPIError("500"))
        curso = curso_solicitado(course_id="101")
        with mock.patch.object(pm, "tqdm", lambda x, **k: x):
            procesador(cliente).resolver_cursos([curso])
        self.assertIn("500", curso.error)


class TestCoherenciaDeIdentificadores(unittest.TestCase):
    """Cuando la fila trae course_id Y sis_course_id, deben apuntar al mismo
    curso: se resuelve por course_id, así que un SIS pegado de otra fila
    llevaría al par a un curso que nadie pidió."""

    def _verificar(self, course_id, sis_fila, sis_real):
        curso = curso_solicitado(course_id=course_id, sis=sis_fila)
        curso.canvas_course_id = 101
        pm.ParesProcessor._verificar_coherencia(curso, {"sis_course_id": sis_real})
        return curso.discrepancia

    def test_identificadores_coherentes_no_generan_aviso(self):
        self.assertIsNone(self._verificar("101", "MYE-1-202680-K1-10639",
                                          "MYE-1-202680-K1-10639"))

    def test_un_sis_de_otro_curso_se_detecta(self):
        aviso = self._verificar("101", "OTRO-9-202680-K1-99999",
                                "MYE-1-202680-K1-10639")
        self.assertIsNotNone(aviso)
        self.assertIn("OTRO-9-202680-K1-99999", aviso)

    def test_la_comparacion_ignora_mayusculas(self):
        """Los IDs SIS no son consistentes entre integraciones; comparar en
        crudo daría falsos positivos en cada fila."""
        self.assertIsNone(self._verificar("101", "mye-1-202680-k1-10639",
                                          "MYE-1-202680-K1-10639"))

    def test_un_curso_sin_sis_en_canvas_se_reporta_como_no_contrastable(self):
        aviso = self._verificar("101", "MYE-1-202680-K1-10639", None)
        self.assertIsNotNone(aviso)
        self.assertIn("no tiene sis_course_id", aviso)

    def test_sin_los_dos_identificadores_no_hay_nada_que_contrastar(self):
        self.assertIsNone(self._verificar("101", "", "MYE-1-202680-K1-10639"))
        self.assertIsNone(self._verificar("", "MYE-1-202680-K1-10639",
                                          "MYE-1-202680-K1-10639"))


if __name__ == "__main__":
    unittest.main()

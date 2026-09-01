"""Pruebas de 01_forums.py: qué se detecta y qué se escribe en los foros.

El script recorre los foros de decenas de cursos y les cambia ajustes en lote.
Lo que se protege aquí es lo que un informe posterior ya no arregla:

- Que la simulación NO escriba. Es la única oportunidad de ver el cambio antes
  de aplicarlo sobre cientos de foros, y un guardia mal puesto la convierte en
  una ejecución real disfrazada.
- Que el ID de la rúbrica no se confunda con el de su asociación. Son cosas
  distintas: rubric_settings.id es la Rubric, y el PUT necesita la
  RubricAssociation. Usar uno por otro da 404, y en el peor caso tocaría la
  asociación de otro assignment.
- Que un 403 leyendo rúbricas se avise UNA vez. Seis hilos leen en paralelo y
  sin el candado el aviso sale repetido encima de la barra de progreso.
- Que la detección de PDF mire el adjunto Y el HTML del mensaje: los foros
  llevan el enunciado de las dos formas según quién los montó.
- Que un fallo de red en un curso no dé el cambio por bueno.

Nada de esto toca la red: el cliente de Canvas se sustituye por un doble que
registra lo que se le pide.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "04_activities" / "discussions" / "01_forums.py"


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("forums", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


fo = cargar_script()


# ── Dobles de prueba ─────────────────────────────────────────────────────

class Respuesta:
    """Una respuesta HTTP mínima: status_code y json()."""

    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


class ClienteFalso:
    """Cliente que no sale a la red y anota cada petición.

    `respuestas` mapea (metodo, endpoint) -> Respuesta; lo que no esté ahí
    devuelve un 200 vacío.
    """

    def __init__(self, respuestas=None):
        self.respuestas = respuestas or {}
        self.peticiones = []

    def request(self, metodo, endpoint, **kwargs):
        self.peticiones.append((metodo, endpoint, kwargs))
        return self.respuestas.get((metodo, endpoint), Respuesta(200))

    @property
    def escrituras(self):
        """Solo lo que modifica: es lo que la simulación no debe producir."""
        return [p for p in self.peticiones if p[0] in ("POST", "PUT", "DELETE")]


def manager(dry_run=True, cliente=None):
    """Un CanvasForumManager sin pasar por __init__ (que pide datos y red)."""
    m = fo.CanvasForumManager.__new__(fo.CanvasForumManager)
    m.dry_run = dry_run
    m.client = cliente or ClienteFalso()
    m._rubric_read_forbidden = False
    m._rubric_lock = threading.Lock()
    return m


def foro(mensaje="", adjuntos=None):
    return {"id": 1, "title": "Foro colaborativo", "message": mensaje,
            "attachments": adjuntos or []}


# ── La simulación no escribe ─────────────────────────────────────────────

class TestSimulacionNoEscribe(unittest.TestCase):
    """El guardia dry_run de cada método que escribe.

    Es la salvaguarda principal del script: sin ella, previsualizar un cambio
    sobre cientos de foros lo aplicaría.
    """

    def test_actualizar_un_foro_en_simulacion_no_llama_a_canvas(self):
        cliente = ClienteFalso()
        m = manager(dry_run=True, cliente=cliente)
        with mock.patch("builtins.print"):
            ok = m.update_discussion_settings(101, 55, {"pinned": True})
        self.assertTrue(ok, "la simulación debe reportar éxito para el resumen")
        self.assertEqual(cliente.peticiones, [])

    def test_actualizar_una_tarea_en_simulacion_no_llama_a_canvas(self):
        cliente = ClienteFalso()
        m = manager(dry_run=True, cliente=cliente)
        with mock.patch("builtins.print"):
            ok = m.update_assignment_settings(101, 77, {"published": True})
        self.assertTrue(ok)
        self.assertEqual(cliente.peticiones, [])

    def test_en_ejecucion_real_si_se_escribe(self):
        cliente = ClienteFalso()
        m = manager(dry_run=False, cliente=cliente)
        with mock.patch("builtins.print"):
            m.update_discussion_settings(101, 55, {"pinned": True})

        metodo, endpoint, kwargs = cliente.escrituras[0]
        self.assertEqual(metodo, "PUT")
        self.assertEqual(endpoint, "courses/101/discussion_topics/55")
        self.assertEqual(kwargs["json"], {"pinned": True})

    def test_la_tarea_se_envuelve_en_assignment(self):
        """Canvas espera {"assignment": {...}}; sin el envoltorio ignora los
        campos en silencio y devuelve 200 igual."""
        cliente = ClienteFalso()
        m = manager(dry_run=False, cliente=cliente)
        with mock.patch("builtins.print"):
            m.update_assignment_settings(101, 77, {"published": True})
        self.assertEqual(cliente.escrituras[0][2]["json"],
                         {"assignment": {"published": True}})


class TestErroresDeEscritura(unittest.TestCase):
    """Un fallo no puede contarse como cambio aplicado."""

    def test_un_http_de_error_no_se_da_por_bueno(self):
        cliente = ClienteFalso({("PUT", "courses/101/discussion_topics/55"): Respuesta(422)})
        m = manager(dry_run=False, cliente=cliente)
        with mock.patch("builtins.print"):
            self.assertFalse(m.update_discussion_settings(101, 55, {"pinned": True}))

    def test_un_fallo_de_red_no_se_da_por_bueno(self):
        cliente = ClienteFalso()
        cliente.request = mock.Mock(
            side_effect=fo.requests.exceptions.ConnectionError("sin red"))
        m = manager(dry_run=False, cliente=cliente)
        with mock.patch("builtins.print"):
            self.assertFalse(m.update_discussion_settings(101, 55, {"pinned": True}))

    def test_un_fallo_de_red_en_una_tarea_tampoco(self):
        cliente = ClienteFalso()
        cliente.request = mock.Mock(
            side_effect=fo.requests.exceptions.Timeout("tardó demasiado"))
        m = manager(dry_run=False, cliente=cliente)
        with mock.patch("builtins.print"):
            self.assertFalse(m.update_assignment_settings(101, 77, {"published": True}))


# ── Rúbricas: la Rubric no es la RubricAssociation ───────────────────────

class TestResolverAsociacionDeRubrica(unittest.TestCase):
    """rubric_settings.id es la Rubric; el PUT necesita la RubricAssociation."""

    def _cliente(self, asociaciones, status=200):
        return ClienteFalso({
            ("GET", "courses/101/rubrics/900"): Respuesta(
                status, {"associations": asociaciones})})

    def test_devuelve_el_id_de_la_asociacion_no_el_de_la_rubrica(self):
        cliente = self._cliente([
            {"id": 5001, "rubric_id": 900, "association_type": "Assignment",
             "association_id": 77}])
        assoc = manager(cliente=cliente).resolve_rubric_association_id(101, 900, 77)
        self.assertEqual(assoc, 5001)
        self.assertNotEqual(assoc, 900, "no debe devolver el id de la rúbrica")

    def test_no_devuelve_la_asociacion_de_otro_assignment(self):
        """Varias tareas pueden compartir rúbrica. Coger la asociación
        equivocada cambiaría la calificación de otra actividad."""
        cliente = self._cliente([
            {"id": 5001, "rubric_id": 900, "association_type": "Assignment",
             "association_id": 88},
            {"id": 5002, "rubric_id": 900, "association_type": "Assignment",
             "association_id": 77},
        ])
        self.assertEqual(
            manager(cliente=cliente).resolve_rubric_association_id(101, 900, 77), 5002)

    def test_ignora_asociaciones_que_no_son_de_assignment(self):
        """Una rúbrica puede estar asociada al curso entero; esa no sirve."""
        cliente = self._cliente([
            {"id": 5001, "rubric_id": 900, "association_type": "Course",
             "association_id": 101}])
        self.assertIsNone(
            manager(cliente=cliente).resolve_rubric_association_id(101, 900, 77))

    def test_sin_rubric_id_no_se_consulta_nada(self):
        cliente = ClienteFalso()
        self.assertIsNone(
            manager(cliente=cliente).resolve_rubric_association_id(101, None, 77))
        self.assertEqual(cliente.peticiones, [])

    def test_un_403_avisa_una_sola_vez(self):
        """Seis hilos leen a la vez: sin el candado, el aviso se repite encima
        de la barra de progreso."""
        cliente = self._cliente([], status=403)
        m = manager(cliente=cliente)
        with mock.patch("builtins.print") as escribir:
            for _ in range(5):
                m.resolve_rubric_association_id(101, 900, 77)
        avisos = [c for c in escribir.call_args_list if "403" in str(c)]
        self.assertEqual(len(avisos), 1)

    def test_tras_un_403_se_deja_de_consultar(self):
        cliente = self._cliente([], status=403)
        m = manager(cliente=cliente)
        with mock.patch("builtins.print"):
            for _ in range(4):
                m.resolve_rubric_association_id(101, 900, 77)
        self.assertEqual(len(cliente.peticiones), 1,
                         "tras el 403 no debe volver a preguntar")


class TestCheckRubricAssociation(unittest.TestCase):
    def test_una_tarea_sin_rubrica_se_reporta_sin_rubrica(self):
        info = manager().check_rubric_association({})
        self.assertFalse(info["has_rubric"])
        self.assertIsNone(info["rubric_id"])

    def test_se_extrae_el_id_y_el_titulo_de_rubric_settings(self):
        info = manager().check_rubric_association(
            {"rubric_settings": {"id": 900, "title": "Rúbrica del foro"},
             "use_rubric_for_grading": True})
        self.assertTrue(info["has_rubric"])
        self.assertEqual(info["rubric_id"], 900)
        self.assertEqual(info["rubric_title"], "Rúbrica del foro")
        self.assertTrue(info["use_rubric_for_grading"])

    def test_sin_course_id_no_se_resuelve_la_asociacion(self):
        """La resolución cuesta una llamada por foro; solo se hace cuando hay
        curso al que preguntar."""
        cliente = ClienteFalso()
        info = manager(cliente=cliente).check_rubric_association(
            {"rubric_settings": {"id": 900, "title": "R"}})
        self.assertIsNone(info["rubric_association_id"])
        self.assertEqual(cliente.peticiones, [])


# ── Detección de contenido en el foro ────────────────────────────────────

class TestDeteccionDePdf(unittest.TestCase):
    """El enunciado llega como adjunto o como enlace en el HTML, según quién
    montó el foro. Mirar solo uno deja fuera la mitad de los casos."""

    def test_detecta_un_pdf_adjunto(self):
        info = manager().check_pdf_in_discussion(
            foro(adjuntos=[{"filename": "enunciado.pdf", "url": "http://x/y"}]))
        self.assertTrue(info["has_pdf"])
        self.assertEqual(info["pdf_source"], "adjunto")

    def test_detecta_un_pdf_enlazado_en_el_html(self):
        info = manager().check_pdf_in_discussion(
            foro(mensaje='<a href="http://x/guia.pdf">Guía</a>'))
        self.assertTrue(info["has_pdf"])
        self.assertEqual(info["pdf_source"], "enlace_html")

    def test_distingue_cuando_hay_de_los_dos(self):
        info = manager().check_pdf_in_discussion(
            foro(mensaje='<a href="http://x/guia.pdf">G</a>',
                 adjuntos=[{"filename": "enunciado.pdf"}]))
        self.assertEqual(info["pdf_source"], "ambos")

    def test_un_foro_sin_pdf_no_lo_inventa(self):
        info = manager().check_pdf_in_discussion(
            foro(mensaje="<p>Texto sin adjuntos</p>"))
        self.assertFalse(info["has_pdf"])
        self.assertEqual(info["pdf_source"], "")

    def test_la_extension_se_reconoce_en_mayusculas(self):
        info = manager().check_pdf_in_discussion(
            foro(adjuntos=[{"filename": "ENUNCIADO.PDF"}]))
        self.assertTrue(info["has_pdf"])

    def test_un_mensaje_vacio_no_rompe(self):
        """Canvas devuelve message=None en foros sin cuerpo."""
        info = manager().check_pdf_in_discussion({"attachments": [], "message": None})
        self.assertFalse(info["has_pdf"])


class TestDeteccionDeImagen(unittest.TestCase):
    def test_reconoce_la_imagen_institucional(self):
        self.assertTrue(manager().check_image_in_discussion(
            foro(mensaje=f'<img src="{fo.IMAGE_URL_TO_CHECK}">')))

    def test_otra_imagen_no_cuenta(self):
        self.assertFalse(manager().check_image_in_discussion(
            foro(mensaje='<img src="http://otro/imagen.jpg">')))

    def test_un_mensaje_vacio_no_rompe(self):
        self.assertFalse(manager().check_image_in_discussion(
            {"message": None}))


if __name__ == "__main__":
    unittest.main()

"""Pruebas de 01_questions.py: del documento Word al banco de preguntas.

El script lee cuestionarios de un .docx y los crea en Canvas. Lo que se
protege aquí es lo que nadie revisa después: una vez creado el banco, las
preguntas se ven bien aunque la respuesta correcta esté en la opción
equivocada, y el error solo aparece cuando el quiz ya calificó a un curso
entero.

- Que el peso 100 caiga en la respuesta marcada, y solo en ella.
- Que una pregunta sin respuesta marcada no reparta el peso al azar: en
  verdadero/falso, la ausencia de marca significa "Falso", no "la primera".
- Que el tipo de pregunta se reconozca escrito como lo escriben las personas
  (mayúsculas, tildes, "opción múltiple" o "selección múltiple").
- Que el ID del curso se extraiga de la URL que se pega del navegador.

Nada de esto toca la red.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import unittest
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = (RAIZ / "scripts" / "04_activities" / "quizzes_question_banks"
          / "01_questions.py")


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("questions", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


qu = cargar_script()


def automatizacion():
    """La clase sin pasar por __init__, que construye el cliente."""
    return qu.CanvasQuizAutomation.__new__(qu.CanvasQuizAutomation)


# ── Dobles del documento Word ────────────────────────────────────────────

class Run:
    """Un fragmento de texto de python-docx, con o sin resaltado."""

    def __init__(self, text, highlight_color=None):
        self.text = text
        self.highlight_color = highlight_color


class Parrafo:
    def __init__(self, runs):
        self.runs = runs

    @property
    def text(self):
        return "".join(r.text for r in self.runs)


class Celda:
    """Una celda de tabla: párrafos con formato, más su texto plano."""

    def __init__(self, parrafos=None, texto=None):
        self.paragraphs = parrafos or []
        self._texto = texto

    @property
    def text(self):
        if self._texto is not None:
            return self._texto
        return "\n".join(p.text for p in self.paragraphs)


def celda_con(opciones):
    """Celda donde `opciones` es [(texto, resaltada), ...]."""
    return Celda([Parrafo([Run(t, "yellow" if marcada else None)])
                  for t, marcada in opciones])


# ── Tipo de pregunta ─────────────────────────────────────────────────────

class TestNormalizarTipo(unittest.TestCase):
    """El tipo lo escribe una persona en el Word, sin formato fijo."""

    def test_verdadero_falso(self):
        for texto in ("Verdadero/Falso", "VERDADERO O FALSO", "verdadero falso"):
            self.assertEqual(qu.CanvasQuizAutomation.normalize_question_type(
                automatizacion(), texto), "true_false_question", texto)

    def test_opcion_multiple(self):
        for texto in ("Opción múltiple", "OPCION MULTIPLE", "Selección multiple"):
            self.assertEqual(qu.CanvasQuizAutomation.normalize_question_type(
                automatizacion(), texto), "multiple_choice_question", texto)

    def test_respuesta_corta(self):
        self.assertEqual(automatizacion().normalize_question_type("Respuesta corta"),
                         "short_answer_question")

    def test_ensayo(self):
        self.assertEqual(automatizacion().normalize_question_type("Ensayo"),
                         "essay_question")

    def test_un_tipo_desconocido_cae_en_opcion_multiple(self):
        """Es el tipo más común: ante un tipo raro, el banco se crea y la
        persona lo corrige en Canvas, en vez de perder la pregunta."""
        self.assertEqual(automatizacion().normalize_question_type("Cualquier cosa"),
                         "multiple_choice_question")


# ── Lectura de respuestas ────────────────────────────────────────────────

class TestParseAnswers(unittest.TestCase):
    """La respuesta correcta se marca resaltando el texto en el Word."""

    def test_la_opcion_resaltada_es_la_correcta(self):
        respuestas, correcta = automatizacion().parse_answers(celda_con([
            ("Madrid", False), ("París", True), ("Roma", False)]))
        self.assertEqual(respuestas, ["Madrid", "París", "Roma"])
        self.assertEqual(correcta, "París")

    def test_sin_resaltado_no_se_inventa_una_correcta(self):
        """Es preferible una pregunta sin respuesta correcta —visible en
        Canvas— que una con la correcta puesta al azar."""
        _, correcta = automatizacion().parse_answers(celda_con([
            ("Madrid", False), ("París", False)]))
        self.assertIsNone(correcta)

    def test_un_resaltado_sobre_espacios_no_cuenta(self):
        """Word deja resaltos residuales en los espacios al editar; sin el
        filtro, marcarían como correcta la opción de al lado."""
        celda = Celda([
            Parrafo([Run("Madrid", None)]),
            Parrafo([Run("   ", "yellow"), Run("París", None)]),
        ])
        _, correcta = automatizacion().parse_answers(celda)
        self.assertIsNone(correcta)

    def test_las_lineas_vacias_no_entran_como_respuesta(self):
        celda = Celda([
            Parrafo([Run("Madrid", None)]),
            Parrafo([Run("   ", None)]),
            Parrafo([Run("París", True)]),
        ])
        respuestas, correcta = automatizacion().parse_answers(celda)
        self.assertEqual(respuestas, ["Madrid", "París"])
        self.assertEqual(correcta, "París")

    def test_una_celda_sin_parrafos_se_lee_del_texto_plano(self):
        """Algunas tablas traen la celda sin formato de párrafo."""
        respuestas, _ = automatizacion().parse_answers(
            Celda(texto="Madrid\nParís\nRoma"))
        self.assertEqual(respuestas, ["Madrid", "París", "Roma"])


# ── Conversión al formato de Canvas ──────────────────────────────────────

class TestConvertirAFormatoCanvas(unittest.TestCase):
    """El peso 100 marca la correcta: aquí es donde un error califica mal."""

    def _pregunta(self, tipo, respuestas, correcta):
        return {"nombre": "P1", "enunciado": "¿Capital de Francia?",
                "tipo": tipo, "respuestas": respuestas,
                "respuesta_correcta": correcta}

    def _pesos(self, canvas):
        return {a["answer_text"]: a["answer_weight"] for a in canvas["answers"]}

    def test_opcion_multiple_da_el_peso_solo_a_la_correcta(self):
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "multiple_choice_question", ["Madrid", "París", "Roma"], "París"))
        self.assertEqual(self._pesos(canvas), {"Madrid": 0, "París": 100, "Roma": 0})

    def test_sin_correcta_ninguna_opcion_recibe_peso(self):
        """Una pregunta así se ve rota en Canvas, que es justo lo que se
        quiere: repartir el peso al azar la dejaría calificando mal en
        silencio."""
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "multiple_choice_question", ["Madrid", "París"], None))
        self.assertEqual(set(self._pesos(canvas).values()), {0})

    def test_verdadero_falso_marcado_verdadero(self):
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "true_false_question", [], "Verdadero"))
        self.assertEqual(self._pesos(canvas), {"Verdadero": 100, "Falso": 0})

    def test_verdadero_falso_marcado_falso(self):
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "true_false_question", [], "Falso"))
        self.assertEqual(self._pesos(canvas), {"Verdadero": 0, "Falso": 100})

    def test_verdadero_falso_sin_marca_es_falso(self):
        """Sin marca no hay respuesta correcta declarada; el script asume
        Falso. Queda fijado aquí para que el criterio no cambie sin querer."""
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "true_false_question", [], None))
        self.assertEqual(self._pesos(canvas), {"Verdadero": 0, "Falso": 100})

    def test_se_conservan_nombre_enunciado_y_tipo(self):
        canvas = automatizacion().convert_to_canvas_format(self._pregunta(
            "multiple_choice_question", ["A"], "A"))
        self.assertEqual(canvas["question_name"], "P1")
        self.assertEqual(canvas["question_text"], "¿Capital de Francia?")
        self.assertEqual(canvas["question_type"], "multiple_choice_question")


# ── URL del curso ────────────────────────────────────────────────────────

class TestExtraerCourseId(unittest.TestCase):
    """La URL se pega del navegador, con o sin lo que venga detrás."""

    def test_url_de_curso(self):
        self.assertEqual(automatizacion().extract_course_id_from_url(
            "https://poli.instructure.com/courses/18418"), "18418")

    def test_url_con_ruta_adicional(self):
        self.assertEqual(automatizacion().extract_course_id_from_url(
            "https://poli.instructure.com/courses/18418/quizzes/99"), "18418")

    def test_un_id_suelto_tambien_vale(self):
        self.assertEqual(automatizacion().extract_course_id_from_url("18418"), "18418")

    def test_una_url_sin_curso_no_devuelve_id(self):
        self.assertIsNone(automatizacion().extract_course_id_from_url(
            "https://poli.instructure.com/accounts/1"))


if __name__ == "__main__":
    unittest.main()

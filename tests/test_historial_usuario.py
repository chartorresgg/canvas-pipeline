"""Pruebas de 00_historial_usuario.py: las costuras entre los dos ejes del
informe — el ALCANCE de la matrícula y el PERIODO.

El script no muta nada en Canvas, así que aquí no se protege una escritura:
se protege que el informe no AFIRME algo falso sobre un estudiante. Dos
lecturas equivocadas serían indistinguibles de la verdad en el .xlsx:

- Que "Canvas no expone las entregas" se lea como "el estudiante no entregó".
  Con la matrícula eliminada, los endpoints de submissions responden 403/404.
  Reportar 0/0 ahí es acusar a alguien de no haber entregado nada.
- Que ese hueco contamine los acumulados por periodo. Un curso sin datos
  sumado como 0 hunde el % del periodo entero, y esa cifra es la que se mira.

Y dos que harían perder cursos del informe:

- Que un curso con matrícula no activa no aparezca. users/:id/courses SOLO
  devuelve las matrículas activas: las eliminadas hay que resolverlas una a
  una desde el enrollment.
- Que una rematrícula haga ver como "Eliminada" una matrícula que hoy está
  activa (o al revés).

Nada de esto toca la red.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "03_users" / "00_history_user" / "00_historial_usuario.py"


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("historial_usuario", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


hu = cargar_script()


# ── Dobles de prueba ─────────────────────────────────────────────────────

class ClienteFalso:
    """Cliente que no sale a la red. `paginas` responde a paginate() y
    `cursos` a get() de courses/:id."""

    def __init__(self, paginas=None, cursos=None):
        self.paginas = paginas or {}
        self.cursos = cursos or {}
        self.consultas = []

    def paginate(self, endpoint, params=None, operation=None, strict=True):
        self.consultas.append((endpoint, dict(params or {})))
        for clave, filas in self.paginas.items():
            if clave in endpoint:
                return iter(filas)
        return iter([])

    def get(self, endpoint, params=None, operation=None):
        self.consultas.append((endpoint, dict(params or {})))
        if endpoint.startswith("courses/"):
            return self.cursos.get(int(endpoint.split("/")[1]))
        return None


def manager_sin_red(cliente):
    """HistorialUsuarioManager sin __init__: no valida config ni abre red.
    El catálogo de periodos se marca como ya cargado y ausente (es opcional:
    solo aporta el rango de fechas sugerido)."""
    manager = object.__new__(hu.HistorialUsuarioManager)
    manager.client = cliente
    manager._df_terms = None
    manager._terms_cargado = True
    return manager


def matricula(course_id, estado, creado="2026-01-10T12:00:00Z",
              actualizado="2026-06-30T12:00:00Z", sis="SIS-X"):
    return {
        "course_id": course_id,
        "enrollment_state": estado,
        "created_at": creado,
        "updated_at": actualizado,
        "sis_course_id": sis,
    }


def curso(id, nombre="Bloque/Cálculo I-[G1]", periodo="202610", sis="SIS-1"):
    return {
        "id": id,
        "name": nombre,
        "sis_course_id": sis,
        "term": {"id": 100, "name": periodo},
    }


def fila_resumen(course_id=1, periodo="202610", sin_entregar=0,
                 calificacion="10/20", actividades=4, conexion=None):
    return {
        "periodo": periodo,
        "curso_id": course_id,
        "total_actividades": actividades,
        "actividades_sin_entregar": sin_entregar,
        "calificacion_total": calificacion,
        "ultima_conexion": conexion,
    }


# ── Primera pregunta: el alcance de la matrícula ─────────────────────────

class TestPreguntarAlcance(unittest.TestCase):

    def test_cada_opcion_devuelve_su_alcance(self):
        esperado = {
            "1": hu.ALCANCE_ACTIVOS,
            "2": hu.ALCANCE_HISTORICO,
            "3": hu.ALCANCE_COMPLETO,
        }
        for tecla, alcance in esperado.items():
            with self.subTest(opcion=tecla):
                with mock.patch("builtins.input", return_value=tecla):
                    self.assertEqual(hu.preguntar_alcance_cursos(), alcance)

    def test_una_opcion_invalida_vuelve_a_preguntar(self):
        with mock.patch("builtins.input", side_effect=["9", "", "2"]):
            self.assertEqual(hu.preguntar_alcance_cursos(), hu.ALCANCE_HISTORICO)

    def test_cada_alcance_pide_sus_estados_a_canvas(self):
        # El alcance no es cosmético: decide qué estados se piden en
        # /enrollments. Si "completo" no pidiera deleted, el panorama
        # completo no traería nada distinto del histórico.
        self.assertNotIn("deleted", hu.ESTADOS_POR_ALCANCE[hu.ALCANCE_HISTORICO])
        self.assertIn("deleted", hu.ESTADOS_POR_ALCANCE[hu.ALCANCE_COMPLETO])
        self.assertEqual(hu.ESTADOS_POR_ALCANCE[hu.ALCANCE_ACTIVOS], ["active"])


# ── Estado de la matrícula ───────────────────────────────────────────────

class TestObtenerMatriculas(unittest.TestCase):

    def test_la_rematricula_manda_sobre_la_eliminada(self):
        # Al estudiante le eliminaron la matrícula y luego lo rematricularon:
        # hoy está activo. Reportar "Eliminada" sería falso.
        cliente = ClienteFalso(paginas={"/enrollments": [
            matricula(1, "deleted", creado="2026-01-05T12:00:00Z"),
            matricula(1, "active", creado="2026-02-01T12:00:00Z"),
        ]})
        matriculas = manager_sin_red(cliente)._obtener_matriculas(7, hu.ALCANCE_COMPLETO)

        self.assertEqual(matriculas[1]["estado"], "active")

    def test_dentro_del_mismo_estado_gana_la_matricula_mas_antigua(self):
        cliente = ClienteFalso(paginas={"/enrollments": [
            matricula(1, "active", creado="2026-03-01T12:00:00Z"),
            matricula(1, "active", creado="2026-01-15T12:00:00Z"),
        ]})
        matriculas = manager_sin_red(cliente)._obtener_matriculas(7, hu.ALCANCE_ACTIVOS)

        self.assertEqual(matriculas[1]["fecha_matricula"], datetime(2026, 1, 15, 7, 0))

    def test_la_fecha_de_cambio_solo_aplica_a_los_estados_que_cambiaron(self):
        # updated_at de una matrícula activa no significa nada para el
        # informe: se deja vacío en vez de insinuar un cambio de estado.
        cliente = ClienteFalso(paginas={"/enrollments": [
            matricula(1, "active"),
            matricula(2, "deleted"),
        ]})
        matriculas = manager_sin_red(cliente)._obtener_matriculas(7, hu.ALCANCE_COMPLETO)

        self.assertIsNone(matriculas[1]["fecha_estado"])
        self.assertIsNotNone(matriculas[2]["fecha_estado"])

    def test_se_ignora_una_matricula_con_estado_desconocido(self):
        cliente = ClienteFalso(paginas={"/enrollments": [
            matricula(1, "creation_pending"),
        ]})
        matriculas = manager_sin_red(cliente)._obtener_matriculas(7, hu.ALCANCE_COMPLETO)

        self.assertEqual(matriculas, {})


class TestObtenerCursos(unittest.TestCase):

    def test_el_panorama_completo_rescata_el_curso_con_matricula_eliminada(self):
        # users/:id/courses solo devuelve el curso 1: si no se resolviera el 2
        # desde el enrollment, el curso desaparecería del informe.
        cliente = ClienteFalso(
            paginas={
                "/courses": [curso(1)],
                "/enrollments": [matricula(1, "active"), matricula(2, "deleted")],
            },
            cursos={2: curso(2, nombre="Bloque/Álgebra-[G2]", sis="SIS-2")},
        )
        cursos = manager_sin_red(cliente).obtener_cursos(7, alcance=hu.ALCANCE_COMPLETO)

        por_id = {c["id"]: c for c in cursos}
        self.assertEqual(sorted(por_id), [1, 2])
        self.assertEqual(por_id[2]["estado_matricula"], "Eliminada")
        self.assertEqual(por_id[2]["name"], "Álgebra-[G2]")

    def test_el_historico_no_inventa_cursos_fuera_de_users_courses(self):
        # Solo el alcance completo hidrata: en los otros, el listado debe ser
        # exactamente el que devolvió Canvas.
        cliente = ClienteFalso(
            paginas={
                "/courses": [curso(1)],
                "/enrollments": [matricula(1, "active"), matricula(2, "completed")],
            },
            cursos={2: curso(2)},
        )
        cursos = manager_sin_red(cliente).obtener_cursos(7, alcance=hu.ALCANCE_HISTORICO)

        self.assertEqual([c["id"] for c in cursos], [1])

    def test_un_curso_borrado_de_canvas_conserva_su_fila(self):
        # El curso ya no existe (get devuelve None), pero el enrollment sí
        # trae el SIS_ID: perder la fila sería perder la evidencia.
        cliente = ClienteFalso(
            paginas={
                "/courses": [],
                "/enrollments": [matricula(9, "deleted", sis="SIS-9")],
            },
            cursos={},
        )
        cursos = manager_sin_red(cliente).obtener_cursos(7, alcance=hu.ALCANCE_COMPLETO)

        self.assertEqual(len(cursos), 1)
        self.assertEqual(cursos[0]["sis_course_id"], "SIS-9")
        self.assertEqual(cursos[0]["estado_matricula"], "Eliminada")


# ── "Sin datos" no es "no entregó" ───────────────────────────────────────

class TestConstruirResumen(unittest.TestCase):

    def setUp(self):
        self.cursos = [
            {"id": 1, "name": "Cálculo I", "sis_course_id": "SIS-1",
             "term_name": "202610", "estado_matricula": "Eliminada",
             "fecha_matricula": datetime(2026, 1, 10), "fecha_estado": datetime(2026, 6, 30)},
        ]
        self.actividades = [
            {"curso_id": 1, "estado": hu.ESTADO_SIN_ACCESO,
             "puntaje_obtenido": None, "puntaje_maximo": 10},
            {"curso_id": 1, "estado": hu.ESTADO_SIN_ACCESO,
             "puntaje_obtenido": None, "puntaje_maximo": 10},
        ]

    def test_sin_acceso_a_las_entregas_no_se_reporta_un_cero(self):
        resumen = hu.construir_resumen(self.cursos, [], self.actividades,
                                       cursos_sin_datos={1})

        self.assertEqual(resumen[0]["calificacion_total"], hu.SIN_DATOS)
        self.assertEqual(resumen[0]["actividades_sin_entregar"], hu.SIN_DATOS)
        # Lo que sí se sabe se sigue reportando.
        self.assertEqual(resumen[0]["total_actividades"], 2)
        self.assertEqual(resumen[0]["estado_matricula"], "Eliminada")
        self.assertEqual(resumen[0]["fecha_estado"], datetime(2026, 6, 30))

    def test_con_acceso_se_calcula_la_nota_normalmente(self):
        actividades = [
            {"curso_id": 1, "estado": hu.ESTADO_LABELS["graded"],
             "puntaje_obtenido": 8, "puntaje_maximo": 10},
            {"curso_id": 1, "estado": hu.ESTADO_LABELS["unsubmitted"],
             "puntaje_obtenido": None, "puntaje_maximo": 10},
        ]
        resumen = hu.construir_resumen(self.cursos, [], actividades)

        self.assertEqual(resumen[0]["calificacion_total"], "8/20")
        self.assertEqual(resumen[0]["actividades_sin_entregar"], 1)

    def test_el_resumen_sale_del_periodo_mas_reciente_al_mas_antiguo(self):
        cursos = [
            {"id": 1, "name": "Vieja", "term_name": "202410", "term_inicio": None},
            {"id": 2, "name": "Nueva", "term_name": "202610", "term_inicio": None},
        ]
        resumen = hu.construir_resumen(cursos, [], [])

        self.assertEqual([f["periodo"] for f in resumen], ["202610", "202410"])


class TestConstruirComparativo(unittest.TestCase):

    def test_un_curso_sin_datos_no_hunde_el_porcentaje_del_periodo(self):
        # El estudiante sacó 10/20 en el curso legible. El curso ilegible no
        # debe arrastrar el periodo a 10/40 (25%): eso sería inventar un cero.
        filas = [
            fila_resumen(1, calificacion="10/20", sin_entregar=1),
            fila_resumen(2, calificacion=hu.SIN_DATOS, sin_entregar=hu.SIN_DATOS),
        ]
        comparativo = hu.construir_comparativo(filas)

        self.assertEqual(len(comparativo), 1)
        self.assertEqual(comparativo[0]["calificacion_total"], "10/20")
        self.assertEqual(comparativo[0]["porcentaje_periodo"], 50.0)
        self.assertEqual(comparativo[0]["actividades_sin_entregar"], 1)

    def test_los_cursos_sin_datos_se_cuentan_en_su_propia_columna(self):
        # Excluirlos del acumulado sin decirlo dejaría un informe que parece
        # completo y no lo está.
        filas = [
            fila_resumen(1, calificacion="10/20"),
            fila_resumen(2, calificacion=hu.SIN_DATOS, sin_entregar=hu.SIN_DATOS),
        ]
        comparativo = hu.construir_comparativo(filas)

        self.assertEqual(comparativo[0]["total_cursos"], 2)
        self.assertEqual(comparativo[0]["cursos_sin_datos"], 1)

    def test_un_periodo_entero_sin_datos_no_revienta(self):
        filas = [fila_resumen(1, calificacion=hu.SIN_DATOS, sin_entregar=hu.SIN_DATOS)]
        comparativo = hu.construir_comparativo(filas)

        self.assertEqual(comparativo[0]["calificacion_total"], "0/0")
        self.assertIsNone(comparativo[0]["porcentaje_periodo"])
        self.assertEqual(comparativo[0]["cursos_sin_datos"], 1)

    def test_cada_periodo_es_una_fila(self):
        filas = [
            fila_resumen(1, periodo="202610", calificacion="10/20"),
            fila_resumen(2, periodo="202410", calificacion="5/10"),
        ]
        comparativo = hu.construir_comparativo(filas)

        self.assertEqual({f["periodo"] for f in comparativo}, {"202610", "202410"})


# ── Segunda pregunta: los periodos ───────────────────────────────────────

class TestSeleccionInteractiva(unittest.TestCase):

    def cursos_de_dos_periodos(self):
        return [
            {"id": 1, "name": "Cálculo I", "term_name": "202610",
             "term_inicio": datetime(2026, 2, 1), "estado_matricula": "Activa"},
            {"id": 2, "name": "Álgebra", "term_name": "202410",
             "term_inicio": datetime(2024, 2, 1), "estado_matricula": "Eliminada"},
        ]

    def test_elegir_un_periodo_descarta_los_cursos_de_los_demas(self):
        with mock.patch("builtins.input", return_value="1"):
            elegidos = hu.seleccionar_periodos(self.cursos_de_dos_periodos())

        self.assertEqual([c["id"] for c in elegidos], [1])

    def test_con_un_solo_periodo_no_se_pregunta_nada(self):
        cursos = [{"id": 1, "name": "Cálculo I", "term_name": "202610",
                   "term_inicio": datetime(2026, 2, 1)}]
        with mock.patch("builtins.input", side_effect=AssertionError("no debe preguntar")):
            self.assertEqual(hu.seleccionar_periodos(cursos), cursos)

    def test_el_listado_marca_la_matricula_que_no_esta_activa(self):
        with mock.patch("builtins.input", return_value="todas"), \
                mock.patch("builtins.print") as imprimir:
            hu.seleccionar_cursos(self.cursos_de_dos_periodos(),
                                  alcance=hu.ALCANCE_COMPLETO)

        salida = "\n".join(str(llamada.args[0]) for llamada in imprimir.call_args_list
                           if llamada.args)
        self.assertIn("[Eliminada]", salida)
        # La matrícula activa es el caso normal: marcarla sería ruido.
        self.assertNotIn("[Activa]", salida)


if __name__ == "__main__":
    unittest.main()

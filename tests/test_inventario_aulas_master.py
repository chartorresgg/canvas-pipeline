"""Pruebas del inventario de Aulas Máster.

Lo que se prueba es la clasificación por ID SIS y el armado de los informes,
que es donde se decide qué entra y qué queda fuera. La descarga no se prueba
contra Canvas: se le pasan cursos ya en forma de diccionario, igual que los
devuelve la API.
"""

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "02_courses" / "03_aulas_master" / "inventario_aulas_master.py"
_spec = importlib.util.spec_from_file_location("inventario_aulas_master", SCRIPT)
inv = importlib.util.module_from_spec(_spec)
# El módulo se registra ANTES de ejecutarlo. El script usa anotaciones
# diferidas (from __future__ import annotations), y @dataclass las resuelve
# mirando sys.modules[cls.__module__].__dict__: si el módulo no está ahí,
# eso es None y la clase revienta al construirse.
sys.modules["inventario_aulas_master"] = inv
_spec.loader.exec_module(inv)


def curso(sis_id, curso_id=1, **extra):
    base = {"id": curso_id, "sis_course_id": sis_id, "name": f"Curso {curso_id}",
            "workflow_state": "available"}
    base.update(extra)
    return base


class TestClasificar(unittest.TestCase):
    def test_aula_master_activa(self):
        self.assertEqual(inv.clasificar("TIC-52650-000000"),
                         (inv.CLASIF_ACTIVA, "TIC-52650"))

    def test_codigo_en_minusculas_se_normaliza(self):
        # Canvas devuelve el ID SIS tal como lo cargó el SIS; el código se usa
        # después para emparejar con otras fuentes, así que va en mayúsculas.
        self.assertEqual(inv.clasificar("tic-52650-000000"),
                         (inv.CLASIF_ACTIVA, "TIC-52650"))

    def test_prefijo_de_cualquier_longitud(self):
        # No se exige un total de 16 caracteres: el prefijo de programa cambia
        # de longitud entre facultades y atarse al total dejaría fuera aulas
        # correctas.
        self.assertEqual(inv.clasificar("MYE-42734-000000")[0], inv.CLASIF_ACTIVA)
        self.assertEqual(inv.clasificar("A-1-000000")[0], inv.CLASIF_ACTIVA)

    def test_curso_con_nrc_no_es_aula_master(self):
        clasificacion, codigo = inv.clasificar("TIC-52650-202680-E1-10639")
        self.assertEqual(clasificacion, inv.CLASIF_CURSO_NRC)
        self.assertEqual(codigo, "TIC-52650")

    def test_sufijo_correcto_con_codigo_irregular(self):
        # Un dedazo en el código deja el aula invisible para todo proceso que
        # la busque por código: se reporta aparte, no como "otro formato".
        clasificacion, codigo = inv.clasificar("TIC52650-000000")
        self.assertEqual(clasificacion, inv.CLASIF_SUFIJO_IRREGULAR)
        self.assertEqual(codigo, "")

    def test_sin_id_sis(self):
        self.assertEqual(inv.clasificar(None), (inv.CLASIF_SIN_SIS, ""))
        self.assertEqual(inv.clasificar("   "), (inv.CLASIF_SIN_SIS, ""))

    def test_otro_formato(self):
        self.assertEqual(inv.clasificar("SANDBOX_PRUEBAS"), (inv.CLASIF_OTRO, ""))

    def test_sufijo_parecido_no_cuenta(self):
        # -00000 (cinco ceros) y -0000000 (siete) no son el sufijo.
        self.assertNotEqual(inv.clasificar("TIC-52650-00000")[0], inv.CLASIF_ACTIVA)
        self.assertNotEqual(inv.clasificar("TIC-52650-0000000")[0], inv.CLASIF_ACTIVA)


class TestNivel(unittest.TestCase):
    """El dígito que sigue al guion: 4 Pregrado, 5 Posgrado."""

    def test_pregrado_y_posgrado(self):
        self.assertEqual(inv.nivel_de("CSC-42239"), "Pregrado")
        self.assertEqual(inv.nivel_de("TIC-52650"), "Posgrado")

    def test_digito_desconocido_no_se_adivina(self):
        # 'MV-2324-000000' existe en los datos reales y no es ni lo uno ni lo
        # otro. Un nivel adivinado haría que la coherencia lo diera por bueno.
        self.assertEqual(inv.nivel_de("MV-2324"), "")
        self.assertEqual(inv.nivel_de(""), "")
        self.assertEqual(inv.nivel_de(None), "")

    def test_coherencia_con_el_periodo(self):
        self.assertEqual(inv.coherencia_nivel("Pregrado", "105"), "Sí")
        self.assertEqual(inv.coherencia_nivel("Posgrado", "106"), "Sí")
        self.assertEqual(inv.coherencia_nivel("Posgrado", "105"), "No")
        self.assertEqual(inv.coherencia_nivel("Pregrado", "106"), "No")

    def test_lo_que_no_se_puede_evaluar_no_se_marca_como_incumplimiento(self):
        # Ni un código sin nivel legible, ni un periodo ajeno al mapa (llega
        # cuando se pasa otro término por AULAS_MASTER_TERM_IDS).
        self.assertEqual(inv.coherencia_nivel("", "105"), "")
        self.assertEqual(inv.coherencia_nivel("Pregrado", "210"), "")


class TestFilaDeCurso(unittest.TestCase):
    def test_columnas_completas_y_marcaje(self):
        fila = inv.fila_de_curso(
            curso("TIC-52650-000000", 501, blueprint=True, total_students=0,
                  teachers=[{"display_name": "Ada Lovelace"}],
                  account_name="Virtual", course_code="TIC-52650"),
            "105", "AULAS MASTER")
        self.assertEqual(set(fila), set(inv.COLUMNAS))
        self.assertEqual(fila["es_aula_master"], "Sí")
        self.assertEqual(fila["codigo_materia"], "TIC-52650")
        self.assertEqual(fila["blueprint"], "Sí")
        self.assertEqual(fila["docentes"], "Ada Lovelace")
        self.assertEqual(fila["estado"], "Publicado")
        self.assertTrue(fila["url"].endswith("/courses/501"))

    def test_blueprint_ausente_queda_vacio_y_no_dice_no(self):
        # Canvas no siempre devuelve el campo; mostrar "No" convertiría un
        # dato ausente en una afirmación falsa.
        fila = inv.fila_de_curso(curso("TIC-52650-000000", 502), "105", "AULAS MASTER")
        self.assertEqual(fila["blueprint"], "")

    def test_estado_sin_publicar_sigue_siendo_aula_master(self):
        # "Activa" lo define el ID SIS, no el workflow_state.
        fila = inv.fila_de_curso(
            curso("TIC-52650-000000", 503, workflow_state="unpublished"),
            "105", "AULAS MASTER")
        self.assertEqual(fila["es_aula_master"], "Sí")
        self.assertEqual(fila["estado"], "Sin publicar")


def inventario_de_prueba():
    inventario = inv.Inventario(periodos={"105": "AULAS MASTER 105",
                                          "106": "AULAS MASTER 106"})
    cursos = [
        ("105", curso("TIC-52650-000000", 1)),          # posgrado en periodo de pregrado
        ("105", curso("CSC-42239-000000", 2, workflow_state="unpublished")),
        ("105", curso("TIC-52650-202680-E1-10639", 3)),
        ("105", curso(None, 4)),
        ("106", curso("TIC-52650-000000", 5)),          # duplicado del 1
        ("106", curso("TIC52650-000000", 6)),
    ]
    for term_id, c in cursos:
        inventario.filas.append(
            inv.fila_de_curso(c, term_id, inventario.periodos[term_id]))
    return inventario


class TestInventario(unittest.TestCase):
    def test_activas_solo_las_codificadas(self):
        activas = inventario_de_prueba().activas
        self.assertEqual([f["curso_id"] for f in activas], [1, 2, 5])

    def test_conteo_por_clasificacion(self):
        conteo = inventario_de_prueba().por_clasificacion()
        self.assertEqual(conteo[inv.CLASIF_ACTIVA], 3)
        self.assertEqual(conteo[inv.CLASIF_CURSO_NRC], 1)
        self.assertEqual(conteo[inv.CLASIF_SIN_SIS], 1)
        self.assertEqual(conteo[inv.CLASIF_SUFIJO_IRREGULAR], 1)

    def test_duplicados_por_codigo(self):
        duplicados = inv.duplicados_por_codigo(inventario_de_prueba().activas)
        self.assertEqual(len(duplicados), 1)
        self.assertEqual(duplicados[0]["codigo_materia"], "TIC-52650")
        self.assertEqual(duplicados[0]["cursos"], 2)
        self.assertEqual(duplicados[0]["periodos"], "105; 106")

    def test_resumen_cierra_con_el_total(self):
        resumen = inv._resumen_inventario(inventario_de_prueba())
        self.assertEqual(resumen[-1]["periodo_id"], "TOTAL")
        self.assertEqual(resumen[-1]["total_cursos"], 6)
        self.assertEqual(sum(f["total_cursos"] for f in resumen[:-1]), 6)
        self.assertEqual(resumen[0]["nivel_esperado"], "Pregrado")
        self.assertEqual(resumen[1]["nivel_esperado"], "Posgrado")

    def test_aula_en_el_periodo_equivocado(self):
        # El curso 1 es TIC-5xxxx (posgrado) alojado en el periodo 105.
        mal = inventario_de_prueba().en_periodo_equivocado
        self.assertEqual([f["curso_id"] for f in mal], [1])

    def test_el_nivel_ilegible_no_cuenta_como_incumplimiento(self):
        inventario = inv.Inventario(periodos={"105": "AULAS MASTER 105"})
        inventario.filas.append(
            inv.fila_de_curso(curso("MV-2324-000000", 9), "105", "AULAS MASTER 105"))
        self.assertEqual(inventario.filas[0]["nivel"], "")
        self.assertEqual(inventario.filas[0]["nivel_coherente"], "")
        self.assertEqual(inventario.en_periodo_equivocado, [])


class TestInformes(unittest.TestCase):
    """Los dos informes deben escribir SIEMPRE todas sus hojas."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._output_original = inv.OUTPUT_DIR
        inv.OUTPUT_DIR = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(setattr, inv, "OUTPUT_DIR", self._output_original)

    def test_inventario_completo(self):
        path = inv.generar_inventario_completo(inventario_de_prueba())
        hojas = pd.read_excel(path, sheet_name=None)
        self.assertEqual(set(hojas), {"Resumen", "Todos_los_cursos",
                                      "Aulas_Master_Activas", "No_Son_Aulas_Master",
                                      "Codigos_Duplicados", "Periodo_Equivocado"})
        self.assertEqual(len(hojas["Todos_los_cursos"]), 6)
        self.assertEqual(len(hojas["Aulas_Master_Activas"]), 3)
        self.assertEqual(len(hojas["No_Son_Aulas_Master"]), 3)
        self.assertEqual(len(hojas["Periodo_Equivocado"]), 1)
        self.assertEqual(list(hojas["Todos_los_cursos"].columns), inv.COLUMNAS)
        # El número del resumen tiene que cuadrar con las filas de la hoja: se
        # contaban sobre conjuntos distintos (todas las filas contra solo las
        # activas) y el resumen decía 2 donde la hoja listaba 1.
        self.assertEqual(hojas["Resumen"].iloc[-1]["en_periodo_equivocado"],
                         len(hojas["Periodo_Equivocado"]))

    def test_informe_activas_ordenado_por_codigo(self):
        path = inv.generar_informe_activas(inventario_de_prueba())
        hojas = pd.read_excel(path, sheet_name=None)
        self.assertEqual(set(hojas), {"Resumen", "Aulas_Master_Activas",
                                      "Codigos_Duplicados", "Periodo_Equivocado"})
        codigos = list(hojas["Aulas_Master_Activas"]["codigo_materia"])
        self.assertEqual(codigos, sorted(codigos))
        total = hojas["Resumen"].iloc[-1]
        self.assertEqual(total["aulas_master_activas"], 3)
        self.assertEqual(total["publicadas"], 2)
        self.assertEqual(total["sin_publicar"], 1)

    def test_hojas_vacias_conservan_encabezados(self):
        # Un periodo sin aulas no debe producir un Excel al que le falten
        # hojas: la hoja vacía es justamente la que informa del hallazgo.
        vacio = inv.Inventario(periodos={"105": "AULAS MASTER 105"})
        path = inv.generar_informe_activas(vacio)
        hojas = pd.read_excel(path, sheet_name=None)
        self.assertEqual(list(hojas["Aulas_Master_Activas"].columns), inv.COLUMNAS)
        self.assertTrue(hojas["Aulas_Master_Activas"].empty)


class TestOrigen(unittest.TestCase):
    """De dónde salen los cursos de una corrida (aulas máster o periodos)."""

    def test_aulas_master_usa_los_terminos_configurados(self):
        origen = inv.Origen.aulas_master()
        self.assertTrue(origen.solo_master)
        self.assertEqual(list(origen.term_ids), inv.terms_configurados())

    def test_periodos_academicos_no_filtran_por_aula_master(self):
        # Es la decisión central: un periodo académico no tiene ni una aula
        # activa (sus cursos llevan NRC), así que mantener el filtro dejaría
        # el kit sin nada sobre lo que actuar.
        seleccionados = [
            inv_periodo_falso("1163", "202680-K1"),
            inv_periodo_falso("1164", "202680-K2"),
        ]
        origen = inv.Origen.periodos(seleccionados)
        self.assertFalse(origen.solo_master)
        self.assertEqual(list(origen.term_ids), ["1163", "1164"])
        self.assertIn("202680-K1", origen.etiqueta)

    def test_la_etiqueta_se_recorta_en_lotes_grandes(self):
        # Doce periodos no caben en el encabezado del menú.
        seleccionados = [inv_periodo_falso(str(1000 + i), f"20268{i}-K1")
                         for i in range(6)]
        etiqueta = inv.Origen.periodos(seleccionados).etiqueta
        self.assertIn("+3 más", etiqueta)


class _PeriodoFalso:
    """Lo mínimo que Origen.periodos usa de un PeriodoSeleccionado."""

    def __init__(self, term_id, etiqueta):
        self.term_id = term_id
        self.etiqueta = etiqueta


def inv_periodo_falso(term_id, etiqueta):
    return _PeriodoFalso(term_id, etiqueta)


class TestObjetivoDelInventario(unittest.TestCase):
    """Qué cursos ve una acción según el universo del que salieron."""

    def test_en_aulas_master_solo_las_activas(self):
        inventario = inventario_de_prueba()          # solo_master por defecto
        self.assertTrue(inventario.solo_master)
        self.assertEqual([f["curso_id"] for f in inventario.objetivo], [1, 2, 5])

    def test_en_un_periodo_academico_entran_todos_los_cursos(self):
        inventario = inventario_de_prueba()
        inventario.solo_master = False
        self.assertEqual(len(inventario.objetivo), 6)
        # Y el objetivo es justamente lo que 'activas' dejaba fuera.
        self.assertEqual(len(inventario.activas), 3)

    def test_la_etiqueta_acompana_al_universo(self):
        inventario = inventario_de_prueba()
        self.assertEqual(inventario.etiqueta_objetivo[1], "aulas máster activas")
        inventario.solo_master = False
        self.assertEqual(inventario.etiqueta_objetivo, ("curso", "cursos"))

    def test_descargar_estampa_el_universo_en_el_inventario(self):
        # El flag viaja con los datos: una acción que recibe el inventario no
        # necesita que se lo pasen aparte.
        class ClienteVacio:
            def paginate(self, *a, **k):
                return []

            def get(self, *a, **k):
                return {"name": "PERIODO 202680"}

        original = inv.listar_cursos_por_termino
        inv.listar_cursos_por_termino = lambda *a, **k: []
        self.addCleanup(setattr, inv, "listar_cursos_por_termino", original)

        self.assertFalse(
            inv.descargar(ClienteVacio(), ["1163"], solo_master=False).solo_master)
        self.assertTrue(
            inv.descargar(ClienteVacio(), ["105"]).solo_master)


class TestElegirAlcance(unittest.TestCase):
    """El menú de alcance, que es el único sitio que estaba atado a 105/106."""

    def setUp(self):
        self.respuestas = []
        original = inv.elegir_opcion
        inv.elegir_opcion = self._responder
        self.addCleanup(setattr, inv, "elegir_opcion", original)
        self.ultimas_etiquetas = []

    def _responder(self, encabezado, etiquetas):
        self.ultimas_etiquetas = etiquetas
        return str(self.respuestas.pop(0))

    def test_en_aulas_master_el_menu_no_ofrece_clasificaciones(self):
        inventario = inventario_de_prueba()
        self.respuestas = [1]
        elegidas = inv._elegir_alcance(inventario, inventario.activas,
                                       None, solo_master=True)
        self.assertEqual(len(elegidas), 3)
        self.assertFalse(any("Solo «" in e for e in self.ultimas_etiquetas))

    def test_en_un_periodo_se_puede_acotar_por_clasificacion(self):
        # Con varias clasificaciones presentes, separar los cursos con NRC de
        # lo que comparte periodo sin serlo es el filtro que hace falta.
        inventario = inventario_de_prueba()
        inventario.solo_master = False
        etiqueta_nrc = f"Solo «{inv.CLASIF_CURSO_NRC}»"

        self.respuestas = [1]
        inv._elegir_alcance(inventario, inventario.filas, None, solo_master=False)
        opciones = self.ultimas_etiquetas
        indice = next(i for i, e in enumerate(opciones, start=1)
                      if e.startswith(etiqueta_nrc))

        self.respuestas = [indice]
        elegidas = inv._elegir_alcance(inventario, inventario.filas,
                                       None, solo_master=False)
        self.assertEqual([f["curso_id"] for f in elegidas], [3])

    def test_acotar_por_periodo_sigue_funcionando(self):
        inventario = inventario_de_prueba()
        self.respuestas = [2]   # 1 = todas, 2 = primer periodo (105)
        elegidas = inv._elegir_alcance(inventario, inventario.activas,
                                       None, solo_master=True)
        self.assertEqual({f["periodo_id"] for f in elegidas}, {"105"})

    def test_cancelar_devuelve_none(self):
        inventario = inventario_de_prueba()
        self.respuestas = [len(inventario.periodos) + 2]  # la última: Cancelar
        self.assertIsNone(inv._elegir_alcance(inventario, inventario.activas,
                                              None, solo_master=True))


class TestMovimientoSoloEnAulasMaster(unittest.TestCase):
    def test_se_rechaza_en_un_periodo_academico(self):
        # Sus destinos se deducen del código SIS y del diseño instruccional,
        # que solo existen para las semillas.
        inventario = inventario_de_prueba()
        inventario.solo_master = False
        self.assertIsNone(
            inv.ejecutar_movimiento(None, inventario, inv.MOVIMIENTO_PERIODO))


class TestDeteccionPlexin(unittest.TestCase):
    def test_reconoce_por_nombre_y_por_dominio(self):
        self.assertTrue(inv.es_plexin("PLEXIN"))
        self.assertTrue(inv.es_plexin("plexin"))
        self.assertTrue(inv.es_plexin("Simulador",
                                      "https://apiplexin.poligran.edu.co/ApiPlexin/Auth/x"))

    def test_basta_con_que_uno_acierte(self):
        # El nombre visible puede ser cualquiera; la URL lo delata igual.
        self.assertTrue(inv.es_plexin("Laboratorio virtual", None,
                                      "apiplexin.poligran.edu.co"))

    def test_no_marca_lo_que_no_es(self):
        self.assertFalse(inv.es_plexin("Turnitin", "https://turnitin.com"))
        self.assertFalse(inv.es_plexin(None, "", "   "))


class RegistroFalso:
    """Cliente de Canvas de mentira: devuelve lo que se le ponga por endpoint.

    Los endpoints se comparan por subcadena para no tener que reproducir la
    URL exacta que arma cada sonda.
    """

    def __init__(self, respuestas, fallan=()):
        self.respuestas = respuestas
        self.fallan = fallan
        # Se anota lo que se pidió: parte de lo que hay que probar es que el
        # barrido NO baje el cuerpo de páginas que no toca.
        self.pedidos = []

    def _buscar(self, endpoint):
        self.pedidos.append(endpoint)
        for fragmento in self.fallan:
            if fragmento in endpoint:
                raise inv.CanvasAPIError(endpoint, status_code=403, operation="prueba")
        # El más específico gana: "modules" y "modules/9/items" casan los dos
        # con el endpoint de ítems, y por orden de declaración respondería el
        # primero — devolviendo la lista de módulos donde se pedían ítems.
        for fragmento in sorted(self.respuestas, key=len, reverse=True):
            if fragmento in endpoint:
                return self.respuestas[fragmento]
        return []

    def paginate(self, endpoint, params=None, operation="", strict=True):
        return list(self._buscar(endpoint))

    def get(self, endpoint, params=None, operation=""):
        return self._buscar(endpoint)


AULA = {"periodo_id": "106", "periodo": "MVE", "curso_id": 777,
        "sis_id": "TIC-52650-000000", "codigo_materia": "TIC-52650",
        "nivel": "Posgrado", "nombre_curso": "Minería de Datos",
        "estado": "Publicado", "url": "https://poli.instructure.com/courses/777"}

URL_LTI = "https://apiplexin.poligran.edu.co/ApiPlexin/Auth/AuthorizationCanvas"


class TestRevisarSimulador(unittest.TestCase):
    def test_encuentra_en_los_cuatro_sitios(self):
        client = RegistroFalso({
            "external_tools": [{"name": "PLEXIN", "url": URL_LTI}],
            "modules": [{"id": 1, "name": "Unidad 1", "items": [
                {"type": "ExternalTool", "title": "Simulador",
                 "external_url": URL_LTI, "published": True}]}],
            "assignments": [{"name": "Taller PLEXIN", "published": False,
                             "submission_types": ["external_tool"],
                             "external_tool_tag_attributes": {"url": URL_LTI}}],
            "tabs": [{"label": "PLEXIN", "url": URL_LTI, "hidden": False}],
        })
        revision = inv.revisar_simulador(client, AULA)
        self.assertEqual(sorted({h.tipo for h in revision.hallazgos}),
                         sorted([inv.TIPO_HERRAMIENTA, inv.TIPO_ITEM_MODULO,
                                 inv.TIPO_ACTIVIDAD, inv.TIPO_NAVEGACION]))
        self.assertEqual(revision.avisos, [])

        fila = inv._fila_simulador(revision, revisadas_paginas=False)
        self.assertEqual(fila["tiene_simulador"], "Sí")
        self.assertEqual(fila["visible_estudiantes"], "Sí")
        self.assertEqual(fila["items_modulo"], 1)
        self.assertEqual(fila["items_publicados"], 1)
        self.assertEqual(fila["actividades"], 1)
        self.assertEqual(fila["actividades_publicadas"], 0)
        self.assertEqual(fila["en_navegacion"], "Visible")
        self.assertEqual(fila["urls_detectadas"], URL_LTI)
        self.assertEqual(fila["paginas_html"], "")

    def test_aula_sin_simulador(self):
        client = RegistroFalso({"external_tools": [{"name": "Turnitin",
                                                    "url": "https://turnitin.com"}]})
        fila = inv._fila_simulador(inv.revisar_simulador(client, AULA), False)
        self.assertEqual(fila["tiene_simulador"], "No")
        self.assertEqual(fila["visible_estudiantes"], "No")
        self.assertEqual(fila["donde_aparece"], "")

    def test_lo_tiene_pero_el_estudiante_no_lo_ve(self):
        # Ítem despublicado y pestaña oculta: sí lo tiene, no lo muestra.
        client = RegistroFalso({
            "modules": [{"id": 1, "name": "Unidad 1", "items": [
                {"type": "ExternalTool", "title": "PLEXIN",
                 "external_url": URL_LTI, "published": False}]}],
            "tabs": [{"label": "PLEXIN", "url": URL_LTI, "hidden": True}],
        })
        fila = inv._fila_simulador(inv.revisar_simulador(client, AULA), False)
        self.assertEqual(fila["tiene_simulador"], "Sí")
        self.assertEqual(fila["visible_estudiantes"], "No")
        self.assertEqual(fila["en_navegacion"], "Oculta")

    def test_una_sonda_rota_no_borra_lo_que_encontraron_las_otras(self):
        client = RegistroFalso(
            {"modules": [{"id": 1, "name": "Unidad 1", "items": [
                {"type": "ExternalTool", "title": "PLEXIN",
                 "external_url": URL_LTI, "published": True}]}]},
            fallan=("tabs",))
        revision = inv.revisar_simulador(client, AULA)
        self.assertEqual([h.tipo for h in revision.hallazgos], [inv.TIPO_ITEM_MODULO])
        fila = inv._fila_simulador(revision, False)
        self.assertEqual(fila["tiene_simulador"], "Sí")
        # El 'No' de una sonda que no se pudo mirar queda declarado.
        self.assertIn("navegación", fila["revision_incompleta"])

    def test_items_omitidos_por_canvas_se_piden_aparte(self):
        # Canvas omite 'items' cuando el módulo tiene demasiados; si no se
        # pidieran aparte se perderían los módulos más cargados.
        client = RegistroFalso({
            "modules": [{"id": 9, "name": "Unidad grande", "items_count": 120}],
            "modules/9/items": [{"type": "ExternalTool", "title": "PLEXIN",
                                 "external_url": URL_LTI, "published": True}],
        })
        revision = inv.revisar_simulador(client, AULA)
        self.assertEqual([h.tipo for h in revision.hallazgos], [inv.TIPO_ITEM_MODULO])

    def test_actividad_que_no_entrega_por_lti_no_cuenta(self):
        client = RegistroFalso({"assignments": [
            {"name": "Ensayo sobre PLEXIN", "published": True,
             "submission_types": ["online_text_entry"]}]})
        self.assertEqual(inv.revisar_simulador(client, AULA).hallazgos, [])

    def test_paginas_solo_si_se_piden(self):
        paginas = {"pages": [{"url": "unidad-1"}],
                   "pages/unidad-1": {"title": "Unidad 1", "published": True,
                                      "body": f'<iframe src="{URL_LTI}"></iframe>'}}
        self.assertEqual(inv.revisar_simulador(RegistroFalso(paginas), AULA).hallazgos, [])

        revision = inv.revisar_simulador(RegistroFalso(paginas), AULA,
                                         revisar_paginas=True)
        self.assertEqual([h.tipo for h in revision.hallazgos], [inv.TIPO_PAGINA])
        self.assertEqual(inv._fila_simulador(revision, True)["paginas_html"], 1)

    def test_la_palabra_suelta_en_el_cuerpo_no_basta(self):
        # En el HTML solo cuenta el dominio: "plexin" escrito en un párrafo es
        # texto, no un simulador.
        paginas = {"pages": [{"url": "u1"}],
                   "pages/u1": {"title": "U1", "body": "<p>Usaremos PLEXIN</p>"}}
        revision = inv.revisar_simulador(RegistroFalso(paginas), AULA,
                                         revisar_paginas=True)
        self.assertEqual(revision.hallazgos, [])


URL_PEIBOX = "https://peibox.poligran.edu.co/Account/Lti"


class TestDeteccionPeibox(unittest.TestCase):
    def test_reconoce_por_nombre_y_por_dominio(self):
        # En Canvas el ítem se llama "Paibox lti prod": se aceptan las dos grafías.
        self.assertEqual(inv.simulador_de("Paibox lti prod"), "PEIBOX")
        self.assertEqual(inv.simulador_de("PEIBOX"), "PEIBOX")
        self.assertEqual(inv.simulador_de("Simulador", URL_PEIBOX), "PEIBOX")
        self.assertEqual(inv.simulador_de("PLEXIN", URL_LTI), "PLEXIN")
        self.assertEqual(inv.simulador_de("Wiki", "https://wiki.poligran.edu.co"), "")
        self.assertFalse(inv.es_plexin("Paibox lti prod", URL_PEIBOX))

    def test_censo_distingue_los_dos_simuladores(self):
        # Como el curso 101570: PLEXIN publicado y PEIBOX despublicado en el
        # mismo módulo.
        client = RegistroFalso({"modules": [{"id": 1, "name": "Simulador", "items": [
            {"type": "ExternalTool", "title": "Paibox lti prod",
             "external_url": URL_PEIBOX, "published": False},
            {"type": "ExternalTool", "title": "Wiki",
             "external_url": "https://wiki.poligran.edu.co/lti2.php", "published": False},
            {"type": "ExternalTool", "title": "PLEXIN",
             "external_url": URL_LTI, "published": True}]}]})
        revision = inv.revisar_simulador(client, AULA)
        self.assertEqual(sorted(h.simulador for h in revision.hallazgos),
                         ["PEIBOX", "PLEXIN"])
        fila = inv._fila_simulador(revision, False)
        self.assertEqual(fila["simuladores"], "PLEXIN; PEIBOX")
        self.assertEqual(fila["tiene_plexin"], "Sí")
        self.assertEqual(fila["plexin_visible"], "Sí")
        self.assertEqual(fila["tiene_peibox"], "Sí")
        self.assertEqual(fila["peibox_visible"], "No")
        # El chulo verde: PLEXIN publicado, PEIBOX no.
        self.assertEqual(fila["plexin_publicado"], "Sí")
        self.assertEqual(fila["peibox_publicado"], "No")
        self.assertEqual(fila["simuladores_publicados"], "PLEXIN")
        self.assertEqual(fila["items_modulo"], 2)

    def test_solo_peibox(self):
        client = RegistroFalso({"modules": [{"id": 1, "name": "Simulador", "items": [
            {"type": "ExternalTool", "title": "Paibox lti prod",
             "external_url": URL_PEIBOX, "published": True}]}]})
        fila = inv._fila_simulador(inv.revisar_simulador(client, AULA), False)
        self.assertEqual(fila["tiene_simulador"], "Sí")
        self.assertEqual(fila["tiene_plexin"], "No")
        self.assertEqual(fila["tiene_peibox"], "Sí")
        self.assertEqual(fila["visible_estudiantes"], "Sí")
        self.assertEqual(fila["peibox_publicado"], "Sí")
        # Sin PLEXIN, su "publicado" queda vacío: no es lo mismo que despublicado.
        self.assertEqual(fila["plexin_publicado"], "")
        self.assertEqual(fila["simuladores_publicados"], "PEIBOX")

    def test_pestana_visible_no_es_chulo_verde(self):
        # La pestaña de navegación cuenta como visible, pero no como publicado.
        client = RegistroFalso({
            "modules": [{"id": 1, "name": "Simulador", "items": [
                {"type": "ExternalTool", "title": "Paibox lti prod",
                 "external_url": URL_PEIBOX, "published": False}]}],
            "tabs": [{"label": "PEIBOX", "url": URL_PEIBOX, "hidden": False}]})
        fila = inv._fila_simulador(inv.revisar_simulador(client, AULA), False)
        self.assertEqual(fila["peibox_publicado"], "No")
        self.assertEqual(fila["peibox_visible"], "Sí")
        self.assertEqual(fila["simuladores_publicados"], "")

    def test_censo_anota_profesor_y_estudiantes(self):
        client = RegistroFalso({"enrollments": [
            {"user_id": 1, "user": {"id": 1, "name": "Ana Ruiz",
                                    "email": "ana@poligran.edu.co"}}]})
        fila = inv._fila_simulador(
            inv.revisar_simulador(client, AULA, incluir_docencia=True), False)
        self.assertEqual(fila["profesor"], "Ana Ruiz")
        self.assertEqual(fila["correo_profesor"], "ana@poligran.edu.co")
        # El cliente falso devuelve lo mismo a las dos consultas: 1 persona.
        self.assertEqual(fila["estudiantes_activos"], 1)

    def test_si_falla_la_docencia_el_censo_sigue(self):
        client = RegistroFalso({"modules": [{"id": 1, "name": "Simulador", "items": [
            {"type": "ExternalTool", "title": "PLEXIN",
             "external_url": URL_LTI, "published": True}]}]},
            fallan=("enrollments",))
        fila = inv._fila_simulador(
            inv.revisar_simulador(client, AULA, incluir_docencia=True), False)
        self.assertEqual(fila["tiene_plexin"], "Sí")
        self.assertEqual(fila["profesor"], "")
        self.assertIn("docentes", fila["revision_incompleta"])

    def test_paginas_con_los_dos_dominios(self):
        paginas = {"pages": [{"url": "u1"}],
                   "pages/u1": {"title": "U1", "published": True,
                                "body": f'<a href="{URL_LTI}"></a><a href="{URL_PEIBOX}"></a>'}}
        revision = inv.revisar_simulador(RegistroFalso(paginas), AULA,
                                         revisar_paginas=True)
        self.assertEqual(sorted(h.simulador for h in revision.hallazgos),
                         ["PEIBOX", "PLEXIN"])


EBOOK_1 = "https://ebooks.poligran.edu.co/2023_e109_Analisis_de_Algoritmos"
EBOOK_2 = "https://ebooks.poligran.edu.co/2023_e110_Rutas_para_Emprender"
EBOOK_3 = "https://ebooks.poligran.edu.co/2023_e111_Ruta_del_Emprendedor"


class TestNormalizarTitulo(unittest.TestCase):
    def test_las_variantes_del_mismo_titulo_coinciden(self):
        for variante in ("Material de trabajo", "Material de Trabajo",
                         "3. Material de trabajo", "3- MATERIAL DE TRABAJO",
                         "material-de-trabajo", "material_de_trabajo"):
            self.assertEqual(inv.normalizar_titulo(variante), "material de trabajo",
                             f"falló con {variante!r}")

    def test_quita_tildes(self):
        self.assertEqual(inv.normalizar_titulo("Introducción"), "introduccion")

    def test_reconoce_las_dos_paginas_por_titulo_o_por_slug(self):
        self.assertTrue(inv.es_pagina_de_ebooks({"title": "Inicio", "url": "inicio"}))
        self.assertTrue(inv.es_pagina_de_ebooks(
            {"title": "3. Material de trabajo", "url": "material-de-trabajo"}))
        # El slug salva el caso en que el título se escribió de otra forma.
        self.assertTrue(inv.es_pagina_de_ebooks(
            {"title": "Materiales", "url": "material-de-trabajo"}))
        self.assertFalse(inv.es_pagina_de_ebooks(
            {"title": "Unidad 1", "url": "unidad-1"}))


class TestExtraerEbooks(unittest.TestCase):
    def test_extrae_el_enlace_de_un_boton(self):
        html = f'<p><a class="boton" href="{EBOOK_1}" target="_blank">E-Book</a></p>'
        self.assertEqual(inv.extraer_ebooks(html), [EBOOK_1])

    def test_extrae_varios_en_orden(self):
        html = f'<a href="{EBOOK_2}">A</a><a href="{EBOOK_3}">B</a>'
        self.assertEqual(inv.extraer_ebooks(html), [EBOOK_2, EBOOK_3])

    def test_no_duplica_el_href_y_el_data_api_endpoint(self):
        # Canvas añade solo el data-api-endpoint con la misma URL; contarlas
        # las dos duplicaría todos los E-Books del informe.
        html = f'<a href="{EBOOK_1}" data-api-endpoint="{EBOOK_1}">E-Book</a>'
        self.assertEqual(inv.extraer_ebooks(html), [EBOOK_1])

    def test_la_barra_final_no_hace_un_ebook_nuevo(self):
        self.assertEqual(inv.extraer_ebooks(f'<a href="{EBOOK_1}/">x</a>'
                                            f'<a href="{EBOOK_1}">y</a>'),
                         [f"{EBOOK_1}/"])

    def test_no_se_come_la_comilla_ni_la_etiqueta(self):
        urls = inv.extraer_ebooks(f'<iframe src="{EBOOK_1}"></iframe>')
        self.assertEqual(urls, [EBOOK_1])

    def test_url_escapada_en_un_atributo(self):
        self.assertEqual(inv.extraer_ebooks(f'data-x="{EBOOK_1}&quot;"'), [EBOOK_1])

    def test_ignora_otros_dominios(self):
        self.assertEqual(inv.extraer_ebooks(
            '<a href="https://poli.instructure.com/x">no</a>'), [])

    def test_sin_cuerpo(self):
        self.assertEqual(inv.extraer_ebooks(None), [])


class TestRevisarEbooks(unittest.TestCase):
    """Los dos casos reales que reportó el usuario."""

    def test_un_ebook_en_la_pagina_inicio(self):
        client = RegistroFalso({
            "pages": [{"title": "Inicio", "url": "inicio"},
                      {"title": "Unidad 1", "url": "unidad-1"}],
            "pages/inicio": {"title": "Inicio", "published": True,
                             "body": f'<a href="{EBOOK_1}">E-Book</a>'},
        })
        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA))
        self.assertEqual(fila["tiene_ebook"], "Sí")
        self.assertEqual(fila["ebooks"], 1)
        self.assertEqual(fila["paginas_con_ebook"], "Inicio")
        self.assertEqual(fila["urls_ebooks"], EBOOK_1)

    def test_dos_ebooks_en_material_de_trabajo(self):
        client = RegistroFalso({
            "pages": [{"title": "3. Material de trabajo", "url": "material-de-trabajo"}],
            "pages/material-de-trabajo": {
                "title": "3. Material de trabajo", "published": True,
                "body": f'<a href="{EBOOK_2}">A</a><a href="{EBOOK_3}">B</a>'},
        })
        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA))
        self.assertEqual(fila["ebooks"], 2)
        self.assertEqual(fila["urls_ebooks"], f"{EBOOK_2}; {EBOOK_3}")

    def test_no_baja_el_cuerpo_de_las_paginas_que_no_toca(self):
        # Lo que hace barato el barrido: de las 4 páginas solo se pide el
        # cuerpo de las dos que pueden llevar E-Book.
        client = RegistroFalso({
            "pages": [{"title": "Inicio", "url": "inicio"},
                      {"title": "Unidad 1", "url": "unidad-1"},
                      {"title": "Unidad 2", "url": "unidad-2"},
                      {"title": "Material de trabajo", "url": "material-de-trabajo"}],
        })
        inv.revisar_ebooks(client, AULA)
        cuerpos = [e for e in client.pedidos if e.startswith("courses/777/pages/")]
        self.assertEqual(sorted(cuerpos), ["courses/777/pages/inicio",
                                           "courses/777/pages/material-de-trabajo"])

    def test_el_mismo_ebook_en_las_dos_paginas_cuenta_una_vez(self):
        client = RegistroFalso({
            "pages": [{"title": "Inicio", "url": "inicio"},
                      {"title": "Material de trabajo", "url": "material-de-trabajo"}],
            "pages/inicio": {"title": "Inicio", "body": f'<a href="{EBOOK_1}">x</a>'},
            "pages/material-de-trabajo": {"title": "Material de trabajo",
                                          "body": f'<a href="{EBOOK_1}">x</a>'},
        })
        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA))
        # Como recurso del aula es UNO, aunque esté enlazado desde dos sitios.
        self.assertEqual(fila["ebooks"], 1)
        self.assertEqual(fila["paginas_con_ebook"], "Inicio; Material de trabajo")

    def test_declara_las_paginas_esperadas_que_faltan(self):
        # Sin esto, un aula sin la página "Inicio" saldría como "no tiene
        # E-Book" en vez de "no se pudo comprobar".
        client = RegistroFalso({"pages": [{"title": "Unidad 1", "url": "unidad-1"}]})
        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA))
        self.assertEqual(fila["tiene_ebook"], "No")
        self.assertEqual(fila["paginas_esperadas_ausentes"],
                         "inicio; material de trabajo")

    def test_revisar_todas_las_paginas_encuentra_los_de_fuera_de_sitio(self):
        client = RegistroFalso({
            "pages": [{"title": "Unidad 3", "url": "unidad-3"}],
            "pages/unidad-3": {"title": "Unidad 3", "body": f'<a href="{EBOOK_1}">x</a>'},
        })
        self.assertEqual(inv.revisar_ebooks(client, AULA).hallazgos, [])

        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA, todas_las_paginas=True))
        self.assertEqual(fila["ebooks"], 1)
        self.assertEqual(fila["paginas_con_ebook"], "Unidad 3")
        # Con el barrido completo no aplica el aviso de páginas ausentes.
        self.assertEqual(fila["paginas_esperadas_ausentes"], "")

    def test_solo_es_no_concluyente_si_no_habia_donde_mirar(self):
        # Que falte UNA de las dos paginas no invalida el 'No': hay aulas que
        # solo tienen "Inicio", y avisar de todas ahoga el aviso que importa.
        con_una = inv._fila_ebooks(inv.revisar_ebooks(RegistroFalso({
            "pages": [{"title": "Inicio", "url": "inicio"}],
            "pages/inicio": {"title": "Inicio", "body": "<p>nada</p>"}}), AULA))
        self.assertEqual(con_una["paginas_esperadas_ausentes"], "material de trabajo")
        self.assertFalse(inv._sin_paginas_donde_mirar(con_una))

        sin_ninguna = inv._fila_ebooks(inv.revisar_ebooks(RegistroFalso({
            "pages": [{"title": "Unidad 1", "url": "unidad-1"}]}), AULA))
        self.assertTrue(inv._sin_paginas_donde_mirar(sin_ninguna))

    def test_el_alcance_queda_declarado_en_la_fila(self):
        client = RegistroFalso({"pages": [{"title": "Inicio", "url": "inicio"}],
                                "pages/inicio": {"title": "Inicio", "body": ""}})
        self.assertEqual(inv._fila_ebooks(inv.revisar_ebooks(client, AULA))["alcance"],
                         inv.ALCANCE_CLAVE)
        self.assertEqual(
            inv._fila_ebooks(inv.revisar_ebooks(client, AULA, True))["alcance"],
            inv.ALCANCE_TODAS)

    def test_un_fallo_de_la_api_no_se_lee_como_ausencia(self):
        client = RegistroFalso({}, fallan=("pages",))
        fila = inv._fila_ebooks(inv.revisar_ebooks(client, AULA))
        self.assertEqual(fila["tiene_ebook"], "No")
        self.assertIn("páginas", fila["revision_incompleta"])


class TestRescatarAulasCiegas(unittest.TestCase):
    """La segunda pasada a fondo, solo sobre las aulas donde no habia nada
    que mirar. Es lo que convierte su 'No' de vacio en concluyente."""

    def _aula(self, curso_id):
        return dict(AULA, curso_id=curso_id, sis_id=f"XXX-4{curso_id}-000000")

    def _cliente(self):
        # 1: tiene "Inicio" con E-Book. 2 y 3: ninguna de las dos paginas,
        # pero la 2 esconde un E-Book en "Unidad 3".
        return RegistroFalso({
            "courses/1/pages": [{"title": "Inicio", "url": "inicio"}],
            "courses/1/pages/inicio": {"title": "Inicio",
                                       "body": f'<a href="{EBOOK_1}">x</a>'},
            "courses/2/pages": [{"title": "Unidad 3", "url": "unidad-3"}],
            "courses/2/pages/unidad-3": {"title": "Unidad 3",
                                         "body": f'<a href="{EBOOK_2}">x</a>'},
            "courses/3/pages": [{"title": "Unidad 1", "url": "unidad-1"}],
            "courses/3/pages/unidad-1": {"title": "Unidad 1", "body": "<p>nada</p>"},
        })

    def test_solo_repasa_las_ciegas_y_encuentra_lo_escondido(self):
        client = self._cliente()
        aulas = [self._aula(1), self._aula(2), self._aula(3)]
        primera, _ = inv._revisar_en_paralelo(
            lambda a: inv.revisar_ebooks(client, a), aulas)
        primera.sort(key=lambda r: r.aula["curso_id"])

        # De la primera pasada, la 1 concluye y las otras dos quedan ciegas.
        self.assertEqual([bool(r.revisadas) for r in primera], [True, False, False])

        rescatadas, errores = inv._rescatar_aulas_ciegas(client, primera, [])
        rescatadas.sort(key=lambda r: r.aula["curso_id"])
        filas = [inv._fila_ebooks(r) for r in rescatadas]

        # El aula que ya concluia conserva su alcance: no se repasa de balde.
        self.assertEqual(filas[0]["alcance"], inv.ALCANCE_CLAVE)
        self.assertEqual(filas[0]["ebooks"], 1)
        # La 2 tenia un E-Book fuera de sitio y ahora aparece.
        self.assertEqual(filas[1]["alcance"], inv.ALCANCE_TODAS)
        self.assertEqual(filas[1]["ebooks"], 1)
        self.assertEqual(filas[1]["paginas_con_ebook"], "Unidad 3")
        # La 3 sigue sin E-Book, pero ahora su 'No' si concluye.
        self.assertEqual(filas[2]["alcance"], inv.ALCANCE_TODAS)
        self.assertEqual(filas[2]["ebooks"], 0)
        self.assertFalse(inv._sin_paginas_donde_mirar(filas[2]))
        self.assertEqual(errores, [])

    def test_conserva_el_orden_y_no_pierde_aulas(self):
        client = self._cliente()
        aulas = [self._aula(3), self._aula(1), self._aula(2)]
        primera, _ = inv._revisar_en_paralelo(
            lambda a: inv.revisar_ebooks(client, a), aulas)
        rescatadas, _ = inv._rescatar_aulas_ciegas(client, primera, [])
        self.assertEqual([r.aula["curso_id"] for r in rescatadas],
                         [r.aula["curso_id"] for r in primera])

    def test_sin_aulas_ciegas_no_hay_segunda_pasada(self):
        client = self._cliente()
        primera, _ = inv._revisar_en_paralelo(
            lambda a: inv.revisar_ebooks(client, a), [self._aula(1)])
        pedidos = len(client.pedidos)
        rescatadas, _ = inv._rescatar_aulas_ciegas(client, primera, [])
        self.assertEqual(rescatadas, primera)
        self.assertEqual(len(client.pedidos), pedidos, "no debio pedir nada mas")


class ClienteEscritura:
    """Registra los PUT en vez de mandarlos. `rechaza` simula la negativa de
    Canvas a despublicar un curso que ya tiene entregas."""

    class _Resp:
        def __init__(self, status, text=""):
            self.status_code, self.text = status, text

    def __init__(self, rechaza=()):
        self.puts = []
        self.rechaza = set(rechaza)

    def request(self, metodo, endpoint, data=None, **kw):
        self.puts.append((metodo, endpoint, dict(data or {})))
        curso = int(endpoint.rsplit("/", 1)[1])
        if curso in self.rechaza:
            return self._Resp(401, "Can't unpublish if there are student submissions")
        return self._Resp(200)


def aula(curso_id, estado="Publicado", estudiantes=0, periodo="105"):
    return {"periodo_id": periodo, "periodo": "MV", "curso_id": curso_id,
            "sis_id": f"CSC-4{curso_id}-000000", "codigo_materia": f"CSC-4{curso_id}",
            "nivel": "Pregrado", "nombre_curso": f"Curso {curso_id}",
            "estado": estado, "estudiantes": estudiantes,
            "url": f"https://poli.instructure.com/courses/{curso_id}"}


class TestPublicacion(unittest.TestCase):
    def test_publicar_manda_el_evento_offer(self):
        client = ClienteEscritura()
        fila = inv.cambiar_publicacion(client, aula(1, "Sin publicar"),
                                       inv.EVENTO_PUBLICAR, simular=False)
        self.assertEqual(client.puts,
                         [("PUT", "courses/1", {"course[event]": "offer"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["estado_antes"], "Sin publicar")
        self.assertEqual(fila["estado_despues"], "Publicado")

    def test_despublicar_manda_claim(self):
        client = ClienteEscritura()
        inv.cambiar_publicacion(client, aula(2, "Publicado"),
                                inv.EVENTO_DESPUBLICAR, simular=False)
        self.assertEqual(client.puts[0][2], {"course[event]": "claim"})

    def test_la_simulacion_no_manda_nada(self):
        client = ClienteEscritura()
        fila = inv.cambiar_publicacion(client, aula(3, "Sin publicar"),
                                       inv.EVENTO_PUBLICAR, simular=True)
        self.assertEqual(client.puts, [], "una simulación no debe escribir en Canvas")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_no_toca_las_que_ya_estan_como_se_quiere(self):
        # 1226 de 1231 aulas ya estan publicadas: sin esto, "publicar todas"
        # serian 1231 escrituras inutiles en vez de 5.
        client = ClienteEscritura()
        fila = inv.cambiar_publicacion(client, aula(4, "Publicado"),
                                       inv.EVENTO_PUBLICAR, simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_la_negativa_de_canvas_se_reporta_y_no_revienta(self):
        # Canvas rechaza despublicar un curso con entregas; eso es un
        # resultado por aula, no un motivo para tumbar el lote.
        client = ClienteEscritura(rechaza=[5])
        fila = inv.cambiar_publicacion(client, aula(5, "Publicado", estudiantes=30),
                                       inv.EVENTO_DESPUBLICAR, simular=False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        # El aula queda como estaba, no como se pretendia dejarla.
        self.assertEqual(fila["estado_despues"], "Publicado")
        self.assertIn("401", fila["detalle"])

    def test_un_fallo_no_detiene_el_lote(self):
        client = ClienteEscritura(rechaza=[7])
        aulas = [aula(6, "Publicado"), aula(7, "Publicado"), aula(8, "Publicado")]
        filas, errores = inv._revisar_en_paralelo(
            lambda a: inv.cambiar_publicacion(client, a, inv.EVENTO_DESPUBLICAR, False),
            aulas)
        self.assertEqual(errores, [])
        por_curso = {f["curso_id"]: f["resultado"] for f in filas}
        self.assertEqual(por_curso[6], inv.RESULTADO_CAMBIADA)
        self.assertEqual(por_curso[7], inv.RESULTADO_ERROR)
        self.assertEqual(por_curso[8], inv.RESULTADO_CAMBIADA)

    def test_la_fila_lleva_todas_las_columnas(self):
        fila = inv.cambiar_publicacion(ClienteEscritura(), aula(9, "Sin publicar"),
                                       inv.EVENTO_PUBLICAR, simular=True)
        self.assertEqual(set(fila), set(inv.COLUMNAS_PUBLICACION))


class TestAlcancePublicacion(unittest.TestCase):
    def setUp(self):
        self.inventario = inv.Inventario(periodos={"105": "MV", "106": "MVE"})
        self.aulas = [aula(1, periodo="105"), aula(2, periodo="105"),
                      aula(3, periodo="106")]
        self._original = inv.elegir_opcion
        self.addCleanup(setattr, inv, "elegir_opcion", self._original)

    def _responder(self, opcion):
        self.vistas = []
        inv.elegir_opcion = lambda enc, ets: (self.vistas.append(list(ets)), opcion)[1]

    def test_todas(self):
        self._responder("1")
        self.assertEqual(inv._elegir_alcance(self.inventario, self.aulas), self.aulas)

    def test_acotar_a_un_periodo(self):
        self._responder("3")   # 1=todas, 2=periodo 105, 3=periodo 106
        elegidas = inv._elegir_alcance(self.inventario, self.aulas)
        self.assertEqual([a["curso_id"] for a in elegidas], [3])

    def test_cancelar_devuelve_none(self):
        self._responder("4")
        self.assertIsNone(inv._elegir_alcance(self.inventario, self.aulas))

    def test_el_menu_dice_cuantas_aulas_hay_en_cada_opcion(self):
        # Antes de una escritura masiva, el numero tiene que estar delante.
        self._responder("1")
        inv._elegir_alcance(self.inventario, self.aulas)
        self.assertIn("3 aulas", self.vistas[0][0])
        self.assertIn("2 aulas", self.vistas[0][1])
        self.assertIn("1 aula", self.vistas[0][2])

    def test_sin_client_no_se_ofrece_el_curso_suelto(self):
        # Los llamadores que no pasan client conservan el menu de siempre.
        self._responder("4")
        self.assertIsNone(inv._elegir_alcance(self.inventario, self.aulas))
        self.assertEqual(self.vistas[0][-1], "Cancelar")
        self.assertEqual(len(self.vistas[0]), 4)

    def test_con_client_aparece_la_opcion_de_un_solo_curso(self):
        self._responder("5")   # Cancelar corre al 5.º al añadirse la opción
        self.assertIsNone(inv._elegir_alcance(self.inventario, self.aulas,
                                              client=object()))
        self.assertEqual(len(self.vistas[0]), 5)
        self.assertIn("URL", self.vistas[0][3])
        self.assertEqual(self.vistas[0][-1], "Cancelar")

    def _resolver(self, devuelve):
        """Sustituye la resolución contra Canvas, restaurando la original.

        El addCleanup se registra ANTES de pisar el atributo: hacerlo después
        guardaría el propio parche como 'original' y lo dejaría instalado
        para los tests que vengan detrás.
        """
        self.addCleanup(setattr, inv, "cursos_por_id_como_aulas",
                        inv.cursos_por_id_como_aulas)
        inv.cursos_por_id_como_aulas = lambda client: devuelve

    def test_el_curso_suelto_se_resuelve_contra_canvas(self):
        # El curso pegado a mano puede no estar en el inventario: se resuelve
        # con Canvas, no buscándolo entre las aulas ya descargadas.
        self._resolver([dict(aula(99), clasificacion=inv.CLASIF_ACTIVA)])
        self._responder("4")
        elegidas = inv._elegir_alcance(self.inventario, self.aulas, client=object())
        self.assertEqual([a["curso_id"] for a in elegidas], [99])

    def test_cancelar_el_curso_suelto_devuelve_none(self):
        self._resolver(None)
        self._responder("4")
        self.assertIsNone(inv._elegir_alcance(self.inventario, self.aulas,
                                              client=object()))

    def test_avisa_cuando_el_curso_pegado_no_es_aula_master(self):
        # Se ejecuta igual —es el caso de probar en un curso cualquiera— pero
        # quien lanza la acción debe saber sobre qué está escribiendo.
        self._resolver([dict(aula(99), clasificacion=inv.CLASIF_CURSO_NRC)])
        self._responder("4")
        elegidas = inv._elegir_alcance(self.inventario, self.aulas, client=object())
        self.assertEqual([a["curso_id"] for a in elegidas], [99])


class ClienteSettings:
    """courses/:id/settings de mentira. `settings` es el estado por curso;
    los PUT lo modifican, para poder comprobar que se escribio lo justo."""

    class _Resp:
        def __init__(self, status, cuerpo=None, text=""):
            self.status_code, self._cuerpo, self.text = status, cuerpo, text

        def json(self):
            return self._cuerpo

    def __init__(self, settings, rechaza_put=(), rechaza_get=()):
        self.settings = settings
        self.rechaza_put, self.rechaza_get = set(rechaza_put), set(rechaza_get)
        self.puts, self.gets = [], []

    def request(self, metodo, endpoint, json=None, **kw):
        curso = int(endpoint.split("/")[1])
        if metodo == "GET":
            self.gets.append(curso)
            if curso in self.rechaza_get:
                return self._Resp(403, text="Forbidden")
            return self._Resp(200, dict(self.settings[curso]))
        self.puts.append((curso, dict(json or {})))
        if curso in self.rechaza_put:
            return self._Resp(400, text="Invalid setting")
        self.settings[curso].update(json or {})
        return self._Resp(200, dict(self.settings[curso]))


SG = "filter_speed_grader_by_student_group"
SHOW = "show_announcements_on_home_page"
LIMITE = "home_page_announcement_limit"


class TestAjustes(unittest.TestCase):
    def test_speedgrader_usa_el_mismo_campo_que_forums(self):
        # Si los dos scripts no coinciden en el campo, discreparian sobre que
        # significa "SpeedGrader activado".
        self.assertEqual(list(inv.ajuste_speedgrader(True).objetivo), [SG])
        self.assertIs(inv.ajuste_speedgrader(True).objetivo[SG], True)
        self.assertIs(inv.ajuste_speedgrader(False).objetivo[SG], False)

    def test_activar_anuncios_lleva_el_limite(self):
        objetivo = inv.ajuste_anuncios(True, 5).objetivo
        self.assertEqual(objetivo, {SHOW: True, LIMITE: 5})

    def test_desactivar_anuncios_no_toca_el_limite(self):
        # Canvas conserva el numero configurado; pisarlo borraria el que el
        # aula ya tenia para cuando se vuelva a activar.
        self.assertEqual(inv.ajuste_anuncios(False).objetivo, {SHOW: False})

    def test_ya_esta_exige_que_coincidan_todos_los_campos(self):
        ajuste = inv.ajuste_anuncios(True, 5)
        self.assertTrue(ajuste.ya_esta({SHOW: True, LIMITE: 5}))
        # Activado pero con otro numero: NO esta como se quiere.
        self.assertFalse(ajuste.ya_esta({SHOW: True, LIMITE: 3}))
        self.assertFalse(ajuste.ya_esta({SHOW: False, LIMITE: 5}))


class TestAplicarAjuste(unittest.TestCase):
    def _client(self, **kw):
        return ClienteSettings({
            1: {SG: False, SHOW: False, LIMITE: 3},
            2: {SG: True, SHOW: True, LIMITE: 3},
        }, **kw)

    def test_escribe_solo_los_campos_del_ajuste(self):
        client = self._client()
        fila = inv.aplicar_ajuste(client, aula(1), inv.ajuste_speedgrader(True),
                                  simular=False)
        self.assertEqual(client.puts, [(1, {SG: True})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        # Los demas ajustes del curso quedan intactos.
        self.assertEqual(client.settings[1][LIMITE], 3)

    def test_no_escribe_si_ya_esta_asi(self):
        client = self._client()
        fila = inv.aplicar_ajuste(client, aula(2), inv.ajuste_speedgrader(True),
                                  simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(client.gets, [2], "debe leer para poder decidirlo")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_la_simulacion_lee_pero_no_escribe(self):
        client = self._client()
        fila = inv.aplicar_ajuste(client, aula(1), inv.ajuste_speedgrader(True),
                                  simular=True)
        self.assertEqual(client.gets, [1])
        self.assertEqual(client.puts, [], "una simulación no debe escribir")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_cambiar_solo_el_numero_de_anuncios_cuenta_como_cambio(self):
        # El curso 2 ya muestra anuncios, pero con 3 y se piden 8.
        client = self._client()
        fila = inv.aplicar_ajuste(client, aula(2), inv.ajuste_anuncios(True, 8),
                                  simular=False)
        self.assertEqual(client.puts, [(2, {SHOW: True, LIMITE: 8})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_un_get_fallido_no_se_lee_como_ya_estaba(self):
        # Si no se pudo leer la configuración, no se sabe nada: ni se escribe
        # ni se da por buena.
        client = self._client(rechaza_get=[1])
        fila = inv.aplicar_ajuste(client, aula(1), inv.ajuste_speedgrader(True),
                                  simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se pudo leer", fila["detalle"])

    def test_un_put_rechazado_se_reporta(self):
        client = self._client(rechaza_put=[1])
        fila = inv.aplicar_ajuste(client, aula(1), inv.ajuste_speedgrader(True),
                                  simular=False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("400", fila["detalle"])

    def test_la_fila_lleva_todas_las_columnas_y_el_antes(self):
        client = self._client()
        fila = inv.aplicar_ajuste(client, aula(1), inv.ajuste_anuncios(True, 5),
                                  simular=True)
        self.assertEqual(set(fila), set(inv.COLUMNAS_AJUSTE))
        self.assertIn("False", fila["valor_antes"])
        self.assertIn("5", fila["valor_objetivo"])

    def test_un_fallo_no_detiene_el_lote(self):
        client = ClienteSettings({n: {SG: False} for n in (1, 2, 3)},
                                 rechaza_put=[2])
        filas, errores = inv._revisar_en_paralelo(
            lambda a: inv.aplicar_ajuste(client, a, inv.ajuste_speedgrader(True), False),
            [aula(1), aula(2), aula(3)])
        self.assertEqual(errores, [])
        por_curso = {f["curso_id"]: f["resultado"] for f in filas}
        self.assertEqual(por_curso[1], inv.RESULTADO_CAMBIADA)
        self.assertEqual(por_curso[2], inv.RESULTADO_ERROR)
        self.assertEqual(por_curso[3], inv.RESULTADO_CAMBIADA)


class TestLimiteAnuncios(unittest.TestCase):
    def _responder(self, *respuestas):
        it = iter(respuestas)
        inv.input = lambda _: next(it)
        self.addCleanup(lambda: hasattr(inv, "input") and delattr(inv, "input"))

    def test_acepta_un_numero_del_rango(self):
        self._responder("5")
        self.assertEqual(inv.pedir_limite_anuncios(), 5)

    def test_enter_cancela(self):
        self._responder("")
        self.assertIsNone(inv.pedir_limite_anuncios())

    def test_reintenta_con_lo_que_no_vale(self):
        self._responder("cero", "0", "99", "15")
        self.assertEqual(inv.pedir_limite_anuncios(), 15)


URL_VAL = "https://academico.poligran.edu.co/encuesta/lticanvas"
URL_PREG = "https://academico.poligran.edu.co/pregunta/lticanvas"


def actividad_lti(aid, nombre, url, grupo_id, publicada=False):
    return {"id": aid, "name": nombre, "published": publicada,
            "assignment_group_id": grupo_id, "points_possible": 0.0,
            "submission_types": ["external_tool"],
            "external_tool_tag_attributes": {"url": url}}


class ClienteLTI:
    """Curso de mentira con actividades y grupos de tareas."""

    class _Resp:
        def __init__(self, status, cuerpo=None, text=""):
            self.status_code, self._c, self.text = status, cuerpo, text

        def json(self):
            return self._c

    def __init__(self, actividades, grupos, falla=()):
        self.actividades, self.grupos = actividades, grupos
        self.falla = set(falla)
        self.escrituras = []

    def paginate(self, endpoint, params=None, operation="", strict=True):
        if endpoint.endswith("/assignment_groups"):
            return iter(list(self.grupos))
        if endpoint.endswith("/assignments"):
            return iter(list(self.actividades))
        return iter([])

    def request(self, metodo, endpoint, data=None, json=None, **kw):
        self.escrituras.append((metodo, endpoint, dict(data or {})))
        if endpoint.split("/")[-1] in self.falla or metodo in self.falla:
            return self._Resp(400, text="rechazado")
        if metodo == "POST" and endpoint.endswith("/assignment_groups"):
            nuevo = {"id": 900, "name": (data or {}).get("name")}
            self.grupos.append(nuevo)
            return self._Resp(200, nuevo)
        if metodo == "POST" and endpoint.endswith("/assignments"):
            return self._Resp(200, {"id": 999})
        return self._Resp(200, {})



class TestLeerEstadoLTI(unittest.TestCase):
    def _client(self, *actividades):
        return ClienteLTI(list(actividades),
                          [{"id": 10, "name": "Tareas"},
                           {"id": 20, "name": "Herramientas profesor"}])

    def test_se_identifica_por_la_URL_y_no_por_el_nombre(self):
        # El nombre es justo lo que puede estar mal: buscar por nombre
        # dejaria fuera exactamente las aulas que hay que arreglar.
        client = self._client(actividad_lti(1, "Validación del módulo", URL_VAL, 20))
        estado = inv.leer_estado_lti(client, aula(7), inv.VALIDACION_MODULO)
        self.assertTrue(estado.existe)
        self.assertEqual(estado.actividad["name"], "Validación del módulo")
        self.assertEqual(estado.grupo["name"], "Herramientas profesor")

    def test_no_confunde_la_LTI_hermana(self):
        # "Creación de preguntas" vive en el mismo grupo y tiene la misma
        # forma, pero es otra URL.
        client = self._client(actividad_lti(2, "Creación de preguntas", URL_PREG, 20))
        self.assertFalse(inv.leer_estado_lti(client, aula(7),
                                             inv.VALIDACION_MODULO).existe)

    def test_recoge_lo_que_mas_vive_en_el_grupo(self):
        # Renombrar el grupo los arrastra a todos: hay que poder verlos.
        client = self._client(actividad_lti(1, "Validación de módulo", URL_VAL, 20),
                              actividad_lti(2, "Creación de preguntas", URL_PREG, 20),
                              actividad_lti(3, "Otra cosa", "https://x", 10))
        estado = inv.leer_estado_lti(client, aula(7), inv.VALIDACION_MODULO)
        self.assertEqual(estado.hermanas, ["Creación de preguntas"])

    def test_curso_sin_la_LTI(self):
        estado = inv.leer_estado_lti(self._client(), aula(7), inv.VALIDACION_MODULO)
        self.assertFalse(estado.existe)
        self.assertEqual(estado.aviso, "")

    def test_la_fila_marca_lo_que_esta_mal(self):
        client = self._client(actividad_lti(1, "Validación del módulo", URL_VAL, 20))
        fila = inv._fila_lti(inv.leer_estado_lti(client, aula(7), inv.VALIDACION_MODULO),
                             inv.VALIDACION_MODULO)
        self.assertEqual(set(fila), set(inv.COLUMNAS_LTI))
        self.assertEqual(fila["tiene_lti"], "Sí")
        self.assertEqual(fila["nombre_ok"], "No")     # "del" sobra
        self.assertEqual(fila["grupo_ok"], "No")      # falta "del"
        self.assertEqual(fila["url_ok"], "Sí")
        self.assertEqual(fila["publicada"], "No")


class TestAccionesLTI(unittest.TestCase):
    def _client(self, nombre="Validación del módulo", grupo="Herramientas profesor",
                publicada=False, falla=()):
        return ClienteLTI([actividad_lti(1, nombre, URL_VAL, 20, publicada)],
                          [{"id": 20, "name": grupo}], falla=falla)

    def test_renombrar_la_lti(self):
        client = self._client()
        fila = inv.accion_renombrar_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/assignments/1",
                           {"assignment[name]": "Validación de módulo"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["valor_antes"], "Validación del módulo")

    def test_no_renombra_la_que_ya_esta_bien(self):
        client = self._client(nombre="Validación de módulo")
        fila = inv.accion_renombrar_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_renombrar_el_grupo_declara_a_quien_arrastra(self):
        client = ClienteLTI(
            [actividad_lti(1, "Validación de módulo", URL_VAL, 20),
             actividad_lti(2, "Creación de preguntas", URL_PREG, 20)],
            [{"id": 20, "name": "Herramientas profesor"}])
        fila = inv.accion_renombrar_grupo(client, aula(7), inv.VALIDACION_MODULO, True)
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertIn("Creación de preguntas", fila["detalle"])
        self.assertEqual(client.escrituras, [], "la simulación no escribe")

    def test_renombrar_el_grupo_de_verdad(self):
        client = self._client()
        inv.accion_renombrar_grupo(client, aula(7), inv.VALIDACION_MODULO, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/assignment_groups/20",
                           {"name": "Herramientas del profesor"})])

    def test_publicar_y_despublicar(self):
        client = self._client(publicada=False)
        inv.accion_publicacion_lti(client, aula(7), inv.VALIDACION_MODULO, True, False)
        self.assertEqual(client.escrituras[0][2], {"assignment[published]": "true"})

        client = self._client(publicada=True)
        fila = inv.accion_publicacion_lti(client, aula(7), inv.VALIDACION_MODULO,
                                          True, False)
        self.assertEqual(client.escrituras, [], "ya estaba publicada")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_una_accion_sobre_un_curso_sin_la_LTI_es_error_no_silencio(self):
        client = ClienteLTI([], [{"id": 20, "name": "Tareas"}])
        for accion in (inv.accion_renombrar_lti, inv.accion_renombrar_grupo):
            fila = accion(client, aula(7), inv.VALIDACION_MODULO, False)
            self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
            self.assertIn("no tiene esta LTI", fila["detalle"])


class TestCrearLTI(unittest.TestCase):
    def test_crea_replicando_el_patron(self):
        client = ClienteLTI([], [{"id": 20, "name": "Herramientas del profesor"}])
        fila = inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        metodo, endpoint, datos = client.escrituras[-1]
        self.assertEqual((metodo, endpoint), ("POST", "courses/7/assignments"))
        self.assertEqual(datos["assignment[name]"], "Validación de módulo")
        self.assertEqual(datos["assignment[submission_types][]"], "external_tool")
        self.assertEqual(datos["assignment[external_tool_tag_attributes][url]"], URL_VAL)
        self.assertEqual(datos["assignment[points_possible]"], "0")
        self.assertEqual(datos["assignment[published]"], "false")
        self.assertEqual(datos["assignment[assignment_group_id]"], "20")
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_crea_el_grupo_si_no_existe(self):
        client = ClienteLTI([], [{"id": 10, "name": "Tareas"}])
        inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        creaciones = [e for e in client.escrituras if e[1].endswith("assignment_groups")]
        self.assertEqual(creaciones[0][2], {"name": "Herramientas del profesor"})
        # Y la actividad va al grupo recien creado.
        self.assertEqual(client.escrituras[-1][2]["assignment[assignment_group_id]"], "900")

    def test_no_duplica_si_ya_existe(self):
        client = ClienteLTI([actividad_lti(1, "Validación de módulo", URL_VAL, 20)],
                            [{"id": 20, "name": "Herramientas del profesor"}])
        fila = inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertIn("ya la tiene", fila["detalle"])

    def test_la_simulacion_no_crea_ni_el_grupo(self):
        client = ClienteLTI([], [{"id": 10, "name": "Tareas"}])
        fila = inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertIn("habría que crear el grupo", fila["detalle"])

    def test_url_a_medida_para_cualquier_curso(self):
        # El punto 6: crear la LTI apuntando a otra URL.
        client = ClienteLTI([], [{"id": 20, "name": "Herramientas del profesor"}])
        inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, False, url=URL_PREG)
        datos = client.escrituras[-1][2]
        self.assertEqual(datos["assignment[external_tool_tag_attributes][url]"], URL_PREG)

    def test_un_rechazo_de_canvas_se_reporta(self):
        client = ClienteLTI([], [{"id": 20, "name": "Herramientas del profesor"}],
                            falla=["assignments"])
        fila = inv.accion_crear_lti(client, aula(7), inv.VALIDACION_MODULO, False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("400", fila["detalle"])


# ── La otra forma de LTI: la que vive dentro de un módulo ────────────────

URL_ASIS = "https://ltiasesorias.poligran.edu.co"


def item_lti(iid, titulo, url, publicado=True):
    return {"id": iid, "title": titulo, "type": "ExternalTool",
            "external_url": url, "published": publicado}


def modulo(mid, nombre, items, publicado=True):
    return {"id": mid, "name": nombre, "published": publicado,
            "items_count": len(items), "items": list(items)}


class ClienteModulos:
    """Curso de mentira con módulos y sus ítems."""

    class _Resp:
        def __init__(self, status, cuerpo=None, text=""):
            self.status_code, self._c, self.text = status, cuerpo, text

        def json(self):
            return self._c

    def __init__(self, modulos, sin_items=(), falla=False, herramientas=(),
                 item_nace_publicado=False):
        self.modulos = list(modulos)
        # Las LTI instaladas que devuelve external_tools con include_parents.
        self.herramientas = list(herramientas)
        self.item_nace_publicado = item_nace_publicado
        # Los módulos cuyos ítems Canvas NO devuelve en el listado: hay que
        # ir a buscarlos aparte o se pierden justo los más cargados.
        self.sin_items = set(sin_items)
        self.falla = falla
        self.escrituras = []

    def paginate(self, endpoint, params=None, operation="", strict=True):
        if self.falla:
            raise RuntimeError("Canvas se cayó")
        if endpoint.endswith("/external_tools"):
            return iter(list(self.herramientas))
        if endpoint.endswith("/modules"):
            return iter([{**m, "items": None} if m["id"] in self.sin_items else dict(m)
                         for m in self.modulos])
        if "/modules/" in endpoint and endpoint.endswith("/items"):
            mid = int(endpoint.split("/modules/")[1].split("/")[0])
            for m in self.modulos:
                if m["id"] == mid:
                    return iter(list(m["items"]))
        return iter([])

    def request(self, metodo, endpoint, data=None, json=None, **kw):
        self.escrituras.append((metodo, endpoint, dict(data or {})))
        if metodo == "POST" and endpoint.endswith("/modules"):
            nuevo = {"id": 700, "name": (data or {}).get("module[name]")}
            self.modulos.append({**nuevo, "published": False,
                                 "items_count": 0, "items": []})
            return self._Resp(200, nuevo)
        if metodo == "POST" and endpoint.endswith("/items"):
            return self._Resp(200, {"id": 800,
                                    "published": self.item_nace_publicado})
        return self._Resp(200, {})


class TestLeerEstadoLtiModulo(unittest.TestCase):
    def test_encuentra_la_lti_aunque_el_modulo_se_llame_distinto(self):
        # En la instancia real el módulo se llama "Asistencia" en unas aulas
        # y "Asistencia de encuentros sincrónicos" en otras: buscar por
        # nombre dejaría fuera a un tercio.
        for nombre in ("Asistencia", "Asistencia de encuentros sincrónicos"):
            client = ClienteModulos([modulo(50, nombre,
                                            [item_lti(1, "LTI_Asistencia_Encuentros",
                                                      URL_ASIS)])])
            estado = inv.leer_estado_lti_modulo(client, aula(7),
                                                inv.ASISTENCIA_ENCUENTROS)
            self.assertTrue(estado.existe, nombre)
            self.assertEqual(estado.ubicaciones[0].modulo["name"], nombre)

    def test_se_identifica_por_el_dominio_y_no_por_el_titulo(self):
        client = ClienteModulos([modulo(50, "Otro nombre",
                                        [item_lti(1, "Asistencia a encuentros",
                                                  URL_ASIS + "/?x=1")])])
        self.assertTrue(inv.leer_estado_lti_modulo(
            client, aula(7), inv.ASISTENCIA_ENCUENTROS).existe)

    def test_no_confunde_otra_lti(self):
        client = ClienteModulos([modulo(50, "Simuladores",
                                        [item_lti(1, "PLEXIN",
                                                  "https://apiplexin.poligran.edu.co")])])
        self.assertFalse(inv.leer_estado_lti_modulo(
            client, aula(7), inv.ASISTENCIA_ENCUENTROS).existe)

    def test_recoge_las_dos_cuando_el_aula_la_tiene_repetida(self):
        # Pasa de verdad: dos módulos "Asistencia" en la misma aula. Quedarse
        # con el primero es actuar sobre la mitad del aula en silencio.
        client = ClienteModulos([
            modulo(50, "Asistencia", [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS)]),
            modulo(51, "Asistencia", [item_lti(2, "LTI_Asistencia_Encuentros", URL_ASIS)]),
        ])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        self.assertTrue(estado.duplicada)
        self.assertEqual([u.item["id"] for u in estado.ubicaciones], [1, 2])

    def test_rescata_los_items_que_canvas_no_devuelve_en_el_listado(self):
        client = ClienteModulos(
            [modulo(50, "Asistencia",
                    [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS)])],
            sin_items=[50])
        self.assertTrue(inv.leer_estado_lti_modulo(
            client, aula(7), inv.ASISTENCIA_ENCUENTROS).existe)

    def test_recoge_lo_que_mas_vive_en_el_bloque(self):
        client = ClienteModulos([modulo(50, "Asistencia", [
            item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS),
            {"id": 2, "title": "Guía de la sesión", "type": "Page", "published": True},
        ])])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        self.assertEqual(estado.ubicaciones[0].hermanos, ["Guía de la sesión"])

    def test_un_curso_que_no_se_puede_leer_avisa_en_vez_de_reventar(self):
        estado = inv.leer_estado_lti_modulo(ClienteModulos([], falla=True), aula(7),
                                            inv.ASISTENCIA_ENCUENTROS)
        self.assertFalse(estado.existe)
        self.assertIn("no se pudo leer", estado.aviso)

    def test_la_fila_separa_los_dos_estados_de_publicacion(self):
        # "La LTI publicada" y "el bloque publicado" son dos cosas distintas
        # y se administran por separado.
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "Otro nombre", URL_ASIS,
                                                  publicado=False)],
                                        publicado=True)])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        fila = inv.filas_lti_modulo(estado, inv.ASISTENCIA_ENCUENTROS)[0]
        self.assertEqual(set(fila), set(inv.COLUMNAS_LTI_MODULO))
        self.assertEqual(fila["tiene_lti"], "Sí")
        self.assertEqual(fila["titulo_ok"], "No")
        self.assertEqual(fila["lti_publicada"], "No")
        self.assertEqual(fila["modulo_publicado"], "Sí")
        self.assertEqual(fila["items_en_el_modulo"], 1)

    def test_un_aula_sin_la_lti_ocupa_una_fila_igual(self):
        estado = inv.leer_estado_lti_modulo(ClienteModulos([]), aula(7),
                                            inv.ASISTENCIA_ENCUENTROS)
        filas = inv.filas_lti_modulo(estado, inv.ASISTENCIA_ENCUENTROS)
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["tiene_lti"], "No")
        self.assertEqual(filas[0]["lti_publicada"], "")

    def test_un_aula_duplicada_ocupa_dos_filas(self):
        client = ClienteModulos([
            modulo(50, "Asistencia", [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS)]),
            modulo(51, "Asistencia", [item_lti(2, "LTI_Asistencia_Encuentros", URL_ASIS)]),
        ])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        filas = inv.filas_lti_modulo(estado, inv.ASISTENCIA_ENCUENTROS)
        self.assertEqual(len(filas), 2)
        self.assertEqual([f["veces_en_el_aula"] for f in filas], [2, 2])


class TestAccionesLtiModulo(unittest.TestCase):
    def _client(self, lti_publicada=True, modulo_publicado=True, hermanos=()):
        items = [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS, lti_publicada)]
        items += [{"id": 90 + i, "title": h, "type": "Page", "published": True}
                  for i, h in enumerate(hermanos)]
        return ClienteModulos([modulo(50, "Asistencia", items, modulo_publicado)])

    def test_despublicar_la_lti_toca_el_item(self):
        client = self._client(lti_publicada=True)
        fila = inv.accion_publicacion_lti_modulo(client, aula(7),
                                                 inv.ASISTENCIA_ENCUENTROS, False, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50/items/1",
                           {"module_item[published]": "false"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual((fila["valor_antes"], fila["valor_despues"]), ("Sí", "No"))

    def test_publicar_el_modulo_no_arrastra_a_lo_de_dentro(self):
        # skip_content_tags es lo que separa los dos interruptores: sin él,
        # publicar el bloque publicaría además la LTI.
        client = self._client(modulo_publicado=False)
        inv.accion_publicacion_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS,
                                      True, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50",
                           {"module[published]": "true",
                            "module[skip_content_tags]": "true"})])

    def test_no_escribe_la_que_ya_esta_como_se_quiere(self):
        client = self._client(lti_publicada=True, modulo_publicado=True)
        for accion in (inv.accion_publicacion_lti_modulo, inv.accion_publicacion_modulo):
            fila = accion(client, aula(7), inv.ASISTENCIA_ENCUENTROS, True, False)
            self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertEqual(client.escrituras, [])

    def test_la_simulacion_no_escribe(self):
        client = self._client(lti_publicada=True)
        fila = inv.accion_publicacion_lti_modulo(client, aula(7),
                                                 inv.ASISTENCIA_ENCUENTROS, False, True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_el_aviso_del_bloque_dice_a_quien_esconde(self):
        client = self._client(modulo_publicado=True, hermanos=("Guía de la sesión",))
        fila = inv.accion_publicacion_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS,
                                             False, True)
        self.assertIn("Guía de la sesión", fila["detalle"])

    def test_la_lti_repetida_se_toca_entera_y_la_fila_lo_dice(self):
        client = ClienteModulos([
            modulo(50, "Asistencia",
                   [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS, True)]),
            modulo(51, "Asistencia",
                   [item_lti(2, "LTI_Asistencia_Encuentros", URL_ASIS, False)]),
        ])
        fila = inv.accion_publicacion_lti_modulo(client, aula(7),
                                                 inv.ASISTENCIA_ENCUENTROS, False, False)
        self.assertEqual([e[1] for e in client.escrituras],
                         ["courses/7/modules/50/items/1"], "la otra ya estaba así")
        self.assertEqual(fila["valor_antes"], "Sí; No")
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertIn("2 veces", fila["detalle"])

    def test_un_curso_sin_la_lti_es_error_no_silencio(self):
        client = ClienteModulos([])
        for accion in (inv.accion_publicacion_lti_modulo, inv.accion_publicacion_modulo):
            fila = accion(client, aula(7), inv.ASISTENCIA_ENCUENTROS, True, False)
            self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
            self.assertIn("no tiene esta LTI", fila["detalle"])
            self.assertEqual(set(fila), set(inv.COLUMNAS_ACCION_LTI))
        self.assertEqual(client.escrituras, [])

    def test_el_resumen_cuenta_aulas_y_no_ubicaciones(self):
        # Con la LTI repetida hay dos filas de la misma aula: contarlas como
        # dos aulas inflaría el informe.
        client = ClienteModulos([
            modulo(50, "Asistencia", [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS)]),
            modulo(51, "Asistencia", [item_lti(2, "LTI_Asistencia_Encuentros", URL_ASIS)]),
        ])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        resumen = {r["indicador"]: r["valor"] for r in inv._resumen_lti_modulo(
            inv.filas_lti_modulo(estado, inv.ASISTENCIA_ENCUENTROS),
            inv.ASISTENCIA_ENCUENTROS, 0)}
        self.assertEqual(resumen["Aulas revisadas"], 1)
        self.assertEqual(resumen["Aulas con la LTI"], 1)
        self.assertEqual(resumen["Aulas con la LTI más de una vez"], 1)


class TestRenombrarLtiDeModulo(unittest.TestCase):
    def test_renombrar_la_lti_toca_solo_el_titulo_del_item(self):
        # Renombrar el ítem no toca la herramienta instalada en la cuenta:
        # son dos objetos, y el ítem la apunta por content_id.
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "LTI_Asistencia_Encuentros",
                                                  URL_ASIS)])])
        fila = inv.accion_renombrar_lti_modulo(client, aula(7),
                                               inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50/items/1",
                           {"module_item[title]":
                            "LTI: Asistencia de encuentros sincrónicos"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["valor_antes"], "LTI_Asistencia_Encuentros")

    def test_renombrar_el_bloque_no_toca_su_publicacion(self):
        # Mandar module[published] aquí cambiaría en silencio lo que se ve,
        # que es decisión de otra opción del menú.
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        inv.accion_renombrar_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        metodo, endpoint, datos = client.escrituras[0]
        self.assertEqual((metodo, endpoint), ("PUT", "courses/7/modules/50"))
        self.assertEqual(datos, {"module[name]": "Registro de asistencia"})

    def test_no_renombra_las_que_ya_estan_bien(self):
        client = ClienteModulos([modulo(50, "Registro de asistencia", [
            item_lti(1, "LTI: Asistencia de encuentros sincrónicos", URL_ASIS)])])
        for accion in (inv.accion_renombrar_lti_modulo, inv.accion_renombrar_modulo):
            fila = accion(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
            self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertEqual(client.escrituras, [])

    def test_la_simulacion_no_renombra(self):
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        fila = inv.accion_renombrar_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertEqual(fila["valor_despues"], "Registro de asistencia")

    def test_renombrar_no_rompe_la_deteccion(self):
        # Todo se busca por URL, así que tras renombrar se sigue encontrando.
        client = ClienteModulos([modulo(50, "Registro de asistencia", [
            item_lti(1, "LTI: Asistencia de encuentros sincrónicos", URL_ASIS)])])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        self.assertTrue(estado.existe)
        fila = inv.filas_lti_modulo(estado, inv.ASISTENCIA_ENCUENTROS)[0]
        self.assertEqual((fila["titulo_ok"], fila["bloque_ok"]), ("Sí", "Sí"))


class TestEliminarLtiDeModulo(unittest.TestCase):
    def test_eliminar_la_lti_borra_el_item_y_deja_el_bloque(self):
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "LTI_Asistencia_Encuentros",
                                                  URL_ASIS)])])
        fila = inv.accion_eliminar_lti_modulo(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras,
                         [("DELETE", "courses/7/modules/50/items/1", {})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["valor_despues"], "eliminada")

    def test_eliminar_el_bloque_borra_el_modulo(self):
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        inv.accion_eliminar_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras, [("DELETE", "courses/7/modules/50", {})])

    def test_no_borra_un_bloque_que_lleve_algo_mas_dentro(self):
        # Borrar el módulo se lo lleva todo: el script no debe ser quien lo
        # descubra borrándolo.
        client = ClienteModulos([modulo(50, "Asistencia", [
            item_lti(1, "x", URL_ASIS),
            {"id": 2, "title": "Guía de la sesión", "type": "Page", "published": True},
        ])])
        fila = inv.accion_eliminar_modulo(client, aula(7),
                                          inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("Guía de la sesión", fila["detalle"])

    def test_el_detalle_deja_el_rastro_para_reconstruirla(self):
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        fila = inv.accion_eliminar_modulo(client, aula(7),
                                          inv.ASISTENCIA_ENCUENTROS, True)
        self.assertEqual(client.escrituras, [], "la simulación no borra")
        self.assertIn("50", fila["detalle"])
        self.assertIn("1", fila["detalle"])

    def test_borrar_en_un_curso_sin_la_lti_no_borra_nada(self):
        client = ClienteModulos([modulo(50, "Otro", [
            {"id": 9, "title": "Algo", "type": "Page", "published": True}])])
        for accion in (inv.accion_eliminar_lti_modulo, inv.accion_eliminar_modulo):
            fila = accion(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
            self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertEqual(client.escrituras, [])


class TestCrearLtiDeModulo(unittest.TestCase):
    def test_crea_el_bloque_estandar_cuando_el_aula_esta_vacia(self):
        # Las 4 aulas sin la LTI que se midieron no tienen NINGÚN módulo.
        client = ClienteModulos([])
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, False)
        creacion = client.escrituras[0]
        self.assertEqual(creacion[:2], ("POST", "courses/7/modules"))
        self.assertEqual(creacion[2], {"module[name]": "Registro de asistencia",
                                       "module[position]": "1"})
        # Canvas crea los módulos despublicados y no acepta `published` al
        # crear: el estado se pone después, sin arrastrar al contenido.
        publicacion = client.escrituras[1]
        self.assertEqual(publicacion[:2], ("PUT", "courses/7/modules/700"))
        self.assertEqual(publicacion[2], {"module[published]": "true",
                                          "module[skip_content_tags]": "true"})
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_el_item_nace_con_el_nombre_estandar_y_atado_a_la_herramienta(self):
        client = ClienteModulos([], herramientas=[
            {"id": 2525, "name": "LTI_Asistencia_Encuentros", "url": URL_ASIS}])
        inv.accion_crear_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[title]"],
                         "LTI: Asistencia de encuentros sincrónicos")
        self.assertEqual(post[2]["module_item[type]"], "ExternalTool")
        self.assertEqual(post[2]["module_item[external_url]"], URL_ASIS)
        self.assertEqual(post[2]["module_item[content_id]"], "2525")

    def test_avisa_cuando_no_hay_herramienta_instalada_para_esa_url(self):
        # El ítem se crea igual, pero sin herramienta detrás no lanza.
        client = ClienteModulos([], herramientas=[])
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, False)
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertNotIn("module_item[content_id]", post[2])
        self.assertIn("no hay herramienta instalada", fila["detalle"])

    def test_reutiliza_el_bloque_de_asistencia_que_ya_exista(self):
        # Aunque se llame de otra forma: dejar dos bloques de asistencia en
        # la misma aula es peor que reutilizar el que hay.
        client = ClienteModulos([modulo(50, "Asistencia de encuentros sincrónicos", [])])
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual([e[1] for e in client.escrituras if e[0] == "POST"],
                         ["courses/7/modules/50/items"])
        self.assertIn("se reutiliza el bloque", fila["detalle"])

    def test_la_lti_nace_despublicada(self):
        client = ClienteModulos([modulo(50, "Asistencia", [])], item_nace_publicado=True)
        inv.accion_crear_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        ultimo = client.escrituras[-1]
        self.assertEqual(ultimo[0], "PUT")
        self.assertEqual(ultimo[2], {"module_item[published]": "false"})

    def test_no_duplica_la_que_ya_esta(self):
        client = ClienteModulos([modulo(50, "Asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertIn("ya la tiene", fila["detalle"])

    def test_la_simulacion_no_crea_ni_el_bloque(self):
        client = ClienteModulos([])
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.ASISTENCIA_ENCUENTROS, True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertIn("habría que crear el bloque", fila["detalle"])

    def test_crea_con_la_url_que_se_le_pase(self):
        client = ClienteModulos([modulo(50, "Asistencia", [])])
        inv.accion_crear_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS,
                                    False, url="https://otra.poligran.edu.co")
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[external_url]"],
                         "https://otra.poligran.edu.co")


# ── El simulador: misma forma, otra manera de nacer ─────────────────────
#
# Estos tests existen porque `SIMULADOR_PLEXIN` reutiliza el motor de la LTI
# de asistencia y lo único que cambia son los campos de la declaración. Lo
# que hay que defender es justo eso: que los campos se respeten, y que
# haberlos añadido no le haya cambiado nada a la de asistencia.

URL_PLEXIN = "https://apiplexin.poligran.edu.co/ApiPlexin/Auth/AuthorizationCanvas"


class TestCrearSimulador(unittest.TestCase):
    def test_el_bloque_nace_publicado_y_en_la_posicion_2(self):
        # Detrás de `Registro de asistencia`: los dos se crean arriba y sin
        # esto se pelearían por el primer puesto.
        client = ClienteModulos([])
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        creacion = client.escrituras[0]
        self.assertEqual(creacion[:2], ("POST", "courses/7/modules"))
        self.assertEqual(creacion[2], {"module[name]": "Simuladores",
                                       "module[position]": "2"})
        publicacion = client.escrituras[1]
        self.assertEqual(publicacion[2], {"module[published]": "true",
                                          "module[skip_content_tags]": "true"})

    def test_la_lti_nace_publicada(self):
        # Al revés que la de asistencia: el simulador se entrega funcionando.
        client = ClienteModulos([modulo(50, "Simuladores", [])],
                                item_nace_publicado=False)
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        ultimo = client.escrituras[-1]
        self.assertEqual(ultimo[0], "PUT")
        self.assertEqual(ultimo[2], {"module_item[published]": "true"})

    def test_no_reescribe_la_publicacion_si_ya_nacio_publicada(self):
        client = ClienteModulos([modulo(50, "Simuladores", [])],
                                item_nace_publicado=True)
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual([e for e in client.escrituras
                          if "module_item[published]" in e[2]], [])

    def test_abre_en_pestana_nueva(self):
        # PLEXIN autentica contra su dominio y en el iframe de Canvas eso
        # choca con las cookies de terceros.
        client = ClienteModulos([modulo(50, "Simuladores", [])])
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[new_tab]"], "true")

    def test_el_item_se_titula_plexin_a_secas(self):
        client = ClienteModulos([modulo(50, "Simuladores", [])], herramientas=[
            {"id": 3100, "name": "PLEXIN", "url": URL_PLEXIN}])
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[title]"], "PLEXIN")
        self.assertEqual(post[2]["module_item[external_url]"], URL_PLEXIN)
        self.assertEqual(post[2]["module_item[content_id]"], "3100")

    def test_reutiliza_un_bloque_de_simuladores_que_se_llame_distinto(self):
        for nombre in ("Simulador", "Simuladores", "SIMULADORES", "Simulador PLEXIN"):
            client = ClienteModulos([modulo(50, nombre, [])])
            fila = inv.accion_crear_lti_modulo(client, aula(7),
                                               inv.SIMULADOR_PLEXIN, False)
            self.assertEqual([e[1] for e in client.escrituras if e[0] == "POST"],
                             ["courses/7/modules/50/items"], nombre)
            if nombre != "Simuladores":
                self.assertIn("se reutiliza el bloque", fila["detalle"], nombre)

    def test_no_mete_el_simulador_en_el_bloque_de_asistencia(self):
        # La pista es por LTI: "asistencia" no debe atraer al simulador ni
        # "simulador" a la de asistencia. Meterlos en el mismo bloque sería
        # el peor fallo posible de esta funcionalidad.
        client = ClienteModulos([modulo(50, "Registro de asistencia", [])])
        inv.accion_crear_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual(client.escrituras[0][:2], ("POST", "courses/7/modules"))
        self.assertEqual(client.escrituras[0][2]["module[name]"], "Simuladores")

    def test_no_mete_la_de_asistencia_en_el_bloque_de_simuladores(self):
        client = ClienteModulos([modulo(50, "Simuladores", [])])
        inv.accion_crear_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras[0][2]["module[name]"],
                         "Registro de asistencia")

    def test_una_lti_sin_pista_exige_el_nombre_exacto(self):
        # Sin `pista_bloque` no se reutiliza nada: se crea el estándar.
        suelta = inv.LtiDeModulo(nombre="X", url="https://x.poligran.edu.co",
                                 bloque="Bloque X", slug="x")
        client = ClienteModulos([modulo(50, "Bloque parecido a X", [])])
        inv.accion_crear_lti_modulo(client, aula(7), suelta, False)
        self.assertEqual(client.escrituras[0][2]["module[name]"], "Bloque X")


class TestElegirLaHerramientaInstalada(unittest.TestCase):
    """Cuando hay varias instalaciones para el mismo dominio, manda el nombre.

    No es hipotetico: el curso 101371 tiene `PLEXIN` (2947), `PLEXIN2`
    (2976) con la misma url de produccion y `PLEXIN LOCAL` (2977) apuntando a
    localhost. Quedarse con la primera que devuelva Canvas seria acertar por
    el orden y no por criterio.
    """

    # Tal como las devuelve la instancia real, con PLEXIN2 por delante para
    # que el test falle si se vuelve a elegir "la primera".
    TRES = [{"id": 2976, "name": "PLEXIN2", "url": URL_PLEXIN},
            {"id": 2947, "name": "PLEXIN", "url": URL_PLEXIN},
            {"id": 2977, "name": "PLEXIN LOCAL",
             "url": "https://localhost:7174/ApiPlexin/Auth/AuthorizationCanvas"}]

    def test_el_nombre_acordado_manda_sobre_el_orden(self):
        client = ClienteModulos([], herramientas=self.TRES)
        elegida, aviso = inv._herramienta_instalada(
            client, 101371, inv.SIMULADOR_PLEXIN.url, inv.SIMULADOR_PLEXIN.nombre)
        self.assertEqual(elegida, 2947)
        self.assertIn("PLEXIN2", aviso)

    def test_la_de_localhost_no_es_candidata(self):
        # Su dominio no contiene apiplexin, asi que ni entra en la lista.
        client = ClienteModulos([], herramientas=[self.TRES[2]])
        self.assertEqual(inv._herramienta_instalada(
            client, 101371, inv.SIMULADOR_PLEXIN.url,
            inv.SIMULADOR_PLEXIN.nombre), (None, ""))

    def test_una_sola_candidata_no_genera_aviso(self):
        client = ClienteModulos([], herramientas=[
            {"id": 2947, "name": "PLEXIN", "url": URL_PLEXIN}])
        self.assertEqual(inv._herramienta_instalada(
            client, 101371, inv.SIMULADOR_PLEXIN.url,
            inv.SIMULADOR_PLEXIN.nombre), (2947, ""))

    def test_sin_ninguna_con_el_nombre_acordado_se_queda_con_la_primera(self):
        # Alguien la instalo con otro nombre: mejor atarla que dejar el
        # enlace suelto, pero el aviso lo cuenta.
        client = ClienteModulos([], herramientas=[
            {"id": 3001, "name": "Simulador", "url": URL_PLEXIN},
            {"id": 3002, "name": "Laboratorio virtual", "url": URL_PLEXIN}])
        elegida, aviso = inv._herramienta_instalada(
            client, 101371, inv.SIMULADOR_PLEXIN.url, inv.SIMULADOR_PLEXIN.nombre)
        self.assertEqual(elegida, 3001)
        self.assertIn("Laboratorio virtual", aviso)

    def test_el_aviso_de_las_duplicadas_llega_al_informe(self):
        client = ClienteModulos([modulo(50, "Simuladores", [])],
                                herramientas=self.TRES)
        fila = inv.accion_crear_lti_modulo(client, aula(7),
                                           inv.SIMULADOR_PLEXIN, False)
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[content_id]"], "2947")
        # Dos, no tres: la de localhost no atiende ese dominio.
        self.assertIn("hay 2 herramientas instaladas", fila["detalle"])
        self.assertIn("PLEXIN2 (2976)", fila["detalle"])

    def test_el_dominio_se_compara_tambien_contra_el_campo_domain(self):
        # En la instancia real `domain` viene con la URL entera metida.
        client = ClienteModulos([], herramientas=[
            {"id": 2947, "name": "PLEXIN", "url": "", "domain": URL_PLEXIN}])
        self.assertEqual(inv._herramienta_instalada(
            client, 101371, inv.SIMULADOR_PLEXIN.url,
            inv.SIMULADOR_PLEXIN.nombre)[0], 2947)

    def test_un_fallo_al_listar_no_revienta_la_creacion(self):
        elegida, aviso = inv._herramienta_instalada(
            ClienteModulos([], falla=True), 101371, inv.SIMULADOR_PLEXIN.url)
        self.assertIsNone(elegida)
        self.assertEqual(aviso, "")


class TestLaDeAsistenciaNoCambio(unittest.TestCase):
    """Añadir el simulador no debe haberle movido nada a la de asistencia.

    Los tres valores que ahora son campos eran constantes del módulo, y el
    motivo de volverlos campos fue exactamente no tener que tocar estos.
    """

    def test_sigue_naciendo_despublicada_y_empotrada_y_de_primera(self):
        client = ClienteModulos([], item_nace_publicado=True)
        inv.accion_crear_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras[0][2]["module[position]"], "1")
        post = [e for e in client.escrituras if e[1].endswith("/items")][0]
        self.assertEqual(post[2]["module_item[new_tab]"], "false")
        self.assertEqual(client.escrituras[-1][2], {"module_item[published]": "false"})

    def test_los_valores_por_defecto_son_los_de_asistencia(self):
        # Una LTI declarada sin los campos nuevos se comporta como antes.
        suelta = inv.LtiDeModulo(nombre="X", url="https://x.poligran.edu.co",
                                 bloque="B", slug="x")
        self.assertFalse(suelta.nueva_pestana)
        self.assertTrue(suelta.bloque_publicado_al_crear)
        self.assertFalse(suelta.lti_publicada_al_crear)
        self.assertEqual(suelta.posicion_bloque, 1)


class TestSimuladorSeEncuentraPorLaUrl(unittest.TestCase):
    def test_el_dominio_es_solo_el_host_sin_la_ruta(self):
        # La URL del simulador trae ruta y la de asistencia no. Si `dominio`
        # arrastrara la ruta, el simulador solo se encontraría en las aulas
        # instaladas con esa ruta exacta, y la ruta cambia entre
        # instalaciones.
        self.assertEqual(inv.SIMULADOR_PLEXIN.dominio, "apiplexin.poligran.edu.co")
        self.assertEqual(inv.ASISTENCIA_ENCUENTROS.dominio,
                         "ltiasesorias.poligran.edu.co")

    def test_lo_encuentra_aunque_el_bloque_se_llame_de_otra_forma(self):
        client = ClienteModulos([modulo(50, "Recursos varios",
                                        [item_lti(1, "Simulador", URL_PLEXIN)])])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN)
        self.assertTrue(estado.existe)
        self.assertEqual(estado.ubicaciones[0].modulo["id"], 50)

    def test_lo_encuentra_con_la_url_pelada_sin_la_ruta(self):
        # El dominio es lo que se compara: la ruta de la instalación cambia.
        client = ClienteModulos([modulo(50, "Simuladores", [
            item_lti(1, "PLEXIN", "https://apiplexin.poligran.edu.co/otra/ruta")])])
        self.assertTrue(inv.leer_estado_lti_modulo(
            client, aula(7), inv.SIMULADOR_PLEXIN).existe)

    def test_cada_lti_ve_solo_la_suya_en_un_aula_que_tiene_las_dos(self):
        client = ClienteModulos([
            modulo(50, "Registro de asistencia",
                   [item_lti(1, "LTI_Asistencia_Encuentros", URL_ASIS)]),
            modulo(51, "Simuladores", [item_lti(2, "PLEXIN", URL_PLEXIN)])])
        asis = inv.leer_estado_lti_modulo(client, aula(7), inv.ASISTENCIA_ENCUENTROS)
        plex = inv.leer_estado_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN)
        self.assertEqual([u.modulo["id"] for u in asis.ubicaciones], [50])
        self.assertEqual([u.modulo["id"] for u in plex.ubicaciones], [51])

    def test_el_informe_marca_el_bloque_y_el_titulo_estandar(self):
        client = ClienteModulos([modulo(50, "Simuladores",
                                        [item_lti(1, "PLEXIN", URL_PLEXIN)])])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN)
        fila = inv.filas_lti_modulo(estado, inv.SIMULADOR_PLEXIN)[0]
        self.assertEqual(fila["titulo_ok"], "Sí")
        self.assertEqual(fila["bloque_ok"], "Sí")
        self.assertEqual(fila["lti_publicada"], "Sí")

    def test_el_bloque_mal_nombrado_sale_como_no(self):
        client = ClienteModulos([modulo(50, "Simulador",
                                        [item_lti(1, "PLEXIN", URL_PLEXIN)])])
        estado = inv.leer_estado_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN)
        fila = inv.filas_lti_modulo(estado, inv.SIMULADOR_PLEXIN)[0]
        self.assertEqual(fila["bloque_ok"], "No")


class TestAccionesSobreElSimulador(unittest.TestCase):
    def _cliente(self, nombre_bloque="Simulador", publicado_item=False,
                 publicado_modulo=False, hermanos=()):
        items = [item_lti(1, "Simulador virtual", URL_PLEXIN, publicado_item)]
        items += [{"id": 90 + i, "title": h, "type": "Page", "published": True}
                  for i, h in enumerate(hermanos)]
        return ClienteModulos([modulo(50, nombre_bloque, items, publicado_modulo)])

    def test_renombrar_el_bloque_lo_deja_en_simuladores(self):
        client = self._cliente("Simulador")
        fila = inv.accion_renombrar_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50",
                           {"module[name]": "Simuladores"})])
        self.assertEqual(fila["valor_antes"], "Simulador")
        self.assertEqual(fila["valor_despues"], "Simuladores")

    def test_renombrar_la_lti_la_deja_en_plexin(self):
        client = self._cliente()
        inv.accion_renombrar_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50/items/1",
                           {"module_item[title]": "PLEXIN"})])

    def test_publicar_la_lti_toca_el_item_y_no_el_modulo(self):
        client = self._cliente(publicado_item=False)
        inv.accion_publicacion_lti_modulo(client, aula(7), inv.SIMULADOR_PLEXIN,
                                          True, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50/items/1",
                           {"module_item[published]": "true"})])

    def test_publicar_el_modulo_no_arrastra_a_la_lti(self):
        client = self._cliente(publicado_modulo=False)
        inv.accion_publicacion_modulo(client, aula(7), inv.SIMULADOR_PLEXIN,
                                      True, False)
        self.assertEqual(client.escrituras,
                         [("PUT", "courses/7/modules/50",
                           {"module[published]": "true",
                            "module[skip_content_tags]": "true"})])

    def test_despublicar_el_modulo_avisa_de_lo_que_esconde(self):
        client = self._cliente(publicado_modulo=True, hermanos=("Guía del simulador",))
        fila = inv.accion_publicacion_modulo(client, aula(7), inv.SIMULADOR_PLEXIN,
                                             False, False)
        self.assertIn("Guía del simulador", fila["detalle"])

    def test_eliminar_la_lti_borra_solo_el_item(self):
        client = self._cliente()
        fila = inv.accion_eliminar_lti_modulo(client, aula(7),
                                              inv.SIMULADOR_PLEXIN, False)
        self.assertEqual([e[:2] for e in client.escrituras],
                         [("DELETE", "courses/7/modules/50/items/1")])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_eliminar_el_modulo_se_niega_si_hay_algo_mas_dentro(self):
        client = self._cliente(hermanos=("Guía del simulador",))
        fila = inv.accion_eliminar_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("Guía del simulador", fila["detalle"])

    def test_eliminar_el_modulo_borra_el_bloque_cuando_solo_lleva_la_lti(self):
        client = self._cliente()
        inv.accion_eliminar_modulo(client, aula(7), inv.SIMULADOR_PLEXIN, False)
        self.assertEqual([e[:2] for e in client.escrituras],
                         [("DELETE", "courses/7/modules/50")])

    def test_eliminar_duplicados_deja_el_que_esta_en_el_bloque_estandar(self):
        uno = {**modulo(50, "Recursos", [item_lti(1, "PLEXIN", URL_PLEXIN)]),
               "position": 1}
        dos = {**modulo(51, "Simuladores", [item_lti(2, "PLEXIN", URL_PLEXIN)]),
               "position": 2}
        client = ClienteModulos([uno, dos])
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.SIMULADOR_PLEXIN, False)
        borrados = [e[1] for e in client.escrituras if e[0] == "DELETE"]
        self.assertEqual(borrados, ["courses/7/modules/50/items/1",
                                    "courses/7/modules/50"])
        self.assertIn("se conserva el ítem 2", fila["detalle"])

    def test_la_simulacion_no_escribe_nada(self):
        for accion in (
                lambda c: inv.accion_renombrar_modulo(
                    c, aula(7), inv.SIMULADOR_PLEXIN, True),
                lambda c: inv.accion_publicacion_lti_modulo(
                    c, aula(7), inv.SIMULADOR_PLEXIN, True, True),
                lambda c: inv.accion_eliminar_modulo(
                    c, aula(7), inv.SIMULADOR_PLEXIN, True)):
            client = self._cliente()
            fila = accion(client)
            self.assertEqual(client.escrituras, [])
            self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_el_aula_sin_el_simulador_se_reporta_y_no_revienta(self):
        client = ClienteModulos([modulo(50, "Otra cosa", [])])
        fila = inv.accion_publicacion_lti_modulo(client, aula(7),
                                                 inv.SIMULADOR_PLEXIN, True, False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no tiene esta LTI", fila["detalle"])


class TestMenuDelSimulador(unittest.TestCase):
    def _capturar(self):
        vistos = []
        original = inv.recorrer_menu
        inv.recorrer_menu = lambda enc, ops, **kw: vistos.append((enc, list(ops)))
        self.addCleanup(setattr, inv, "recorrer_menu", original)
        return vistos

    def test_gestion_de_lti_ofrece_las_dos_y_el_simulador_va_al_lado(self):
        vistos = self._capturar()
        inv.menu_gestion_lti(None, None)
        encabezado, opciones = vistos[0]
        self.assertEqual(encabezado, "🧰 Gestión de LTI")
        self.assertEqual([o.etiqueta for o in opciones],
                         ["📡 LTI: Asistencia de encuentros sincrónicos",
                          "🎮 Simuladores (PLEXIN)"])

    def test_cada_entrada_abre_la_suya(self):
        # Sin capturar la LTI en la lambda, las dos abrirían la última.
        abiertas = []
        original = inv.menu_lti_de_modulo
        inv.menu_lti_de_modulo = lambda c, s, lti: abiertas.append(lti.slug)
        self.addCleanup(setattr, inv, "menu_lti_de_modulo", original)
        vistos = self._capturar()
        inv.menu_gestion_lti(None, None)
        for opcion in vistos[0][1]:
            opcion.accion()
        self.assertEqual(abiertas, ["asistencia_encuentros", "simulador_plexin"])

    def test_el_simulador_trae_las_once_operaciones_igual_que_asistencia(self):
        vistos = self._capturar()
        inv.menu_lti_de_modulo(None, None, inv.SIMULADOR_PLEXIN)
        inv.menu_lti_de_modulo(None, None, inv.ASISTENCIA_ENCUENTROS)
        self.assertEqual(len(vistos[0][1]), len(vistos[1][1]))
        self.assertEqual(len(vistos[0][1]), 11)
        # Ninguna queda sin implementar: una `Opcion` sin acción se marca
        # pendiente y no hace nada al elegirla.
        self.assertTrue(all(o.accion for o in vistos[0][1]))

    def test_el_menu_se_rotula_con_la_etiqueta_no_con_el_titulo_del_item(self):
        # "PLEXIN" a secas no dice de qué se trata en un menú; el título del
        # ítem en Canvas sí tiene que ser "PLEXIN".
        vistos = self._capturar()
        inv.menu_lti_de_modulo(None, None, inv.SIMULADOR_PLEXIN)
        self.assertEqual(vistos[0][0], "🧰 Simuladores (PLEXIN)")
        self.assertEqual(inv.SIMULADOR_PLEXIN.nombre, "PLEXIN")

    def test_la_opcion_de_crear_se_llama_como_la_pidio_el_area(self):
        vistos = self._capturar()
        inv.menu_lti_de_modulo(None, None, inv.SIMULADOR_PLEXIN)
        etiquetas = [o.etiqueta for o in vistos[0][1]]
        self.assertIn("✏️  Crear LTI de Simulador donde falte  ESCRIBE", etiquetas)
        self.assertIn("✏️  Renombrar el módulo a «Simuladores»  ESCRIBE", etiquetas)
        self.assertIn("✏️  Renombrar la LTI a «PLEXIN»  ESCRIBE", etiquetas)
        self.assertTrue(any("Eliminar duplicados" in e for e in etiquetas))

    def test_la_etiqueta_de_asistencia_sigue_siendo_su_nombre(self):
        # No tiene `etiqueta`, así que `rotulo` cae en `nombre`.
        self.assertEqual(inv.ASISTENCIA_ENCUENTROS.rotulo,
                         "LTI: Asistencia de encuentros sincrónicos")


class TestEliminarDuplicados(unittest.TestCase):
    def _dos(self, nombre1="Registro de asistencia", nombre2="Registro de asistencia",
             pos1=1, pos2=2, id1=50, id2=51, hermanos2=()):
        items2 = [item_lti(2, "x", URL_ASIS)]
        items2 += [{"id": 90 + i, "title": h, "type": "Page", "published": True}
                   for i, h in enumerate(hermanos2)]
        uno = {**modulo(id1, nombre1, [item_lti(1, "x", URL_ASIS)]), "position": pos1}
        dos = {**modulo(id2, nombre2, items2), "position": pos2}
        return ClienteModulos([uno, dos])

    def test_deja_la_de_mas_arriba_y_borra_la_otra_con_su_bloque(self):
        # En las 10 aulas duplicadas reales una copia está en la posición 1 y
        # la otra en la 2, con los dos bloques ya con el nombre estándar.
        client = self._dos()
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras,
                         [("DELETE", "courses/7/modules/51/items/2", {}),
                          ("DELETE", "courses/7/modules/51", {})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual((fila["valor_antes"], fila["valor_despues"]), (2, 1))
        self.assertIn("se conserva el ítem 1", fila["detalle"])

    def test_el_orden_del_listado_no_decide_cual_se_queda(self):
        # Aunque Canvas devuelva primero la de la posición 2.
        client = self._dos(pos1=2, pos2=1)
        inv.accion_eliminar_duplicados(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual([e[1] for e in client.escrituras],
                         ["courses/7/modules/50/items/1", "courses/7/modules/50"])

    def test_gana_la_del_bloque_estandar_si_solo_una_lo_tiene(self):
        # Si alguien ya arregló una de las dos, esa es la buena aunque esté
        # más abajo.
        client = self._dos(nombre1="Asistencia", pos1=1,
                           nombre2="Registro de asistencia", pos2=2)
        inv.accion_eliminar_duplicados(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual([e[1] for e in client.escrituras],
                         ["courses/7/modules/50/items/1", "courses/7/modules/50"])

    def test_a_igual_posicion_se_queda_la_mas_antigua(self):
        client = self._dos(pos1=1, pos2=1, id1=80, id2=40)
        inv.accion_eliminar_duplicados(client, aula(7), inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual([e[1] for e in client.escrituras],
                         ["courses/7/modules/80/items/1", "courses/7/modules/80"])

    def test_el_bloque_con_mas_cosas_dentro_se_conserva(self):
        # Lo que sobra es la LTI repetida, no lo que la acompañe.
        client = self._dos(hermanos2=("Guía de la sesión",))
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras,
                         [("DELETE", "courses/7/modules/51/items/2", {})])
        self.assertIn("se conserva con: Guía de la sesión", fila["detalle"])

    def test_un_aula_con_una_sola_no_se_toca(self):
        client = ClienteModulos([modulo(50, "Registro de asistencia",
                                        [item_lti(1, "x", URL_ASIS)])])
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertIn("no está duplicada", fila["detalle"])

    def test_un_aula_sin_la_lti_no_es_un_error(self):
        # Pasarla sobre las 1227 no debe producir mil errores para decir que
        # casi todas están bien.
        client = ClienteModulos([])
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertEqual(fila["valor_antes"], 0)
        self.assertIn("no tiene la LTI", fila["detalle"])

    def test_la_simulacion_no_borra_pero_dice_que_borraria(self):
        client = self._dos()
        fila = inv.accion_eliminar_duplicados(client, aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertEqual(fila["valor_despues"], 1)
        self.assertIn("se borraría", fila["detalle"])

    def test_un_curso_que_no_se_puede_leer_es_error(self):
        fila = inv.accion_eliminar_duplicados(ClienteModulos([], falla=True), aula(7),
                                              inv.ASISTENCIA_ENCUENTROS, False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertEqual(set(fila), set(inv.COLUMNAS_ACCION_LTI))


class TestConfirmacionExtra(unittest.TestCase):
    """Lo que borra pide una confirmación más; decir que no no escribe nada."""

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.addCleanup(setattr, inv, "OUTPUT_DIR", inv.OUTPUT_DIR)
        self.addCleanup(setattr, inv, "preguntar_modo", inv.preguntar_modo)
        self.addCleanup(setattr, inv, "confirmar", inv.confirmar)
        inv.OUTPUT_DIR = Path(temporal.name)
        inv.preguntar_modo = lambda *a, **k: False      # ejecución real
        self.tocadas = []

    def _responder(self, *respuestas):
        contestadas = iter(respuestas)
        inv.confirmar = lambda *a, **k: next(contestadas)

    def _hacer(self, aula_, simular):
        self.tocadas.append(aula_)
        return inv._fila_accion(aula_, "prueba", inv.RESULTADO_CAMBIADA)

    def _ejecutar(self, **kw):
        return inv.ejecutar_accion_lti(None, [aula(7)], inv.ASISTENCIA_ENCUENTROS,
                                       inv.ACCION_ELIMINAR_MODULO, self._hacer, **kw)

    def test_negar_la_segunda_confirmacion_no_escribe(self):
        self._responder(True, False)      # sí a la primera, no a la segunda
        self.assertIsNone(self._ejecutar(confirmacion_extra="¿Seguro?"))
        self.assertEqual(self.tocadas, [])

    def test_aceptar_las_dos_confirmaciones_sí_aplica(self):
        self._responder(True, True)
        self.assertIsNotNone(self._ejecutar(confirmacion_extra="¿Seguro?"))
        self.assertEqual(len(self.tocadas), 1)

    def test_sin_confirmacion_extra_solo_se_pregunta_una_vez(self):
        # Una segunda pregunta agotaría el iterador y reventaría el test:
        # las acciones que no borran conservan el flujo de siempre.
        self._responder(True)
        self.assertIsNotNone(self._ejecutar())
        self.assertEqual(len(self.tocadas), 1)


class TestMenu(unittest.TestCase):
    def test_la_salida_va_de_ultima_y_devuelve_el_control(self):
        elegidas = []
        opciones = [inv.Opcion("Una", lambda: elegidas.append("una")),
                    inv.Opcion("Otra", lambda: elegidas.append("otra"))]

        vistas = []
        respuestas = iter(["2", "3"])  # ejecuta 'Otra', luego sale

        def falso_elegir(encabezado, etiquetas):
            vistas.append((encabezado, list(etiquetas)))
            return next(respuestas)

        original = inv.elegir_opcion
        inv.elegir_opcion = falso_elegir
        self.addCleanup(setattr, inv, "elegir_opcion", original)

        inv.recorrer_menu("Prueba", opciones, etiqueta_salida="Salir")

        self.assertEqual(elegidas, ["otra"])
        self.assertEqual(vistas[0][1], ["Una", "Otra", "Salir"])

    def test_se_muestran_todas_las_ramas_aunque_esten_por_construir(self):
        # El árbol declarado es el mapa de lo previsto: esconder lo que falta
        # deja al usuario sin saber qué viene ni dónde va a aparecer.
        grupos = [
            inv.Grupo("Hecha", "Hecha", [inv.Opcion("Algo", lambda: None)]),
            inv.Grupo("Por construir", "Por construir", [inv.Opcion("Futuro")]),
        ]
        opciones = inv.menu_principal(grupos, [inv.Opcion("Extra", lambda: None)])
        self.assertEqual([o.etiqueta for o in opciones],
                         ["Hecha", "Por construir  (0 de 1)", "Extra"])

    def test_la_rama_a_medias_lleva_la_cuenta(self):
        grupo = inv.Grupo("Mixta", "Mixta", [inv.Opcion("Hecha", lambda: None),
                                             inv.Opcion("Falta"),
                                             inv.Opcion("Falta otra")])
        self.assertEqual(grupo.texto, "Mixta  (1 de 3)")

    def test_la_rama_completa_no_lleva_cuenta(self):
        grupo = inv.Grupo("Lista", "Lista", [inv.Opcion("Hecha", lambda: None)])
        self.assertEqual(grupo.texto, "Lista")

    def test_una_opcion_pendiente_se_marca_y_no_revienta_al_elegirla(self):
        opciones = [inv.Opcion("Futuro"), inv.Opcion("Hecha", lambda: None)]
        vistas = []
        respuestas = iter(["1", "3"])  # elige la pendiente, luego sale

        def falso_elegir(encabezado, etiquetas):
            vistas.append(list(etiquetas))
            return next(respuestas)

        original = inv.elegir_opcion
        inv.elegir_opcion = falso_elegir
        self.addCleanup(setattr, inv, "elegir_opcion", original)

        inv.recorrer_menu("Prueba", opciones, etiqueta_salida="Salir")

        self.assertIn(inv.MARCA_PENDIENTE, vistas[0][0])
        self.assertNotIn(inv.MARCA_PENDIENTE, vistas[0][1])
        # Elegirla devuelve al menú en vez de intentar llamar a accion=None.
        self.assertEqual(len(vistas), 2)

    def test_cada_rama_abre_la_suya(self):
        # Sin `g=g` en la lambda, todas las ramas abrirían la última.
        abiertas = []
        grupos = [inv.Grupo(f"G{i}", f"G{i}", [inv.Opcion("x", lambda: None)])
                  for i in range(3)]

        original = inv.recorrer_menu
        inv.recorrer_menu = lambda titulo, opciones, **kw: abiertas.append(titulo)
        self.addCleanup(setattr, inv, "recorrer_menu", original)

        for opcion in inv.menu_principal(grupos):
            opcion.accion()
        self.assertEqual(abiertas, ["G0", "G1", "G2"])

    def test_el_encabezado_puede_ser_dinamico(self):
        estado = {"n": 0}

        def encabezado():
            estado["n"] += 1
            return f"Menú {estado['n']}"

        respuestas = iter(["1", "2"])
        original = inv.elegir_opcion
        inv.elegir_opcion = lambda enc, ets: next(respuestas)
        self.addCleanup(setattr, inv, "elegir_opcion", original)

        inv.recorrer_menu(encabezado, [inv.Opcion("Algo", lambda: None)])
        # Se vuelve a evaluar en cada vuelta, no una sola vez al entrar.
        self.assertEqual(estado["n"], 2)


def aula_movible(curso_id=1, sis=None, nivel="Pregrado", periodo="105",
                 subcuenta_id=205, subcuenta="Cursos Master Banner"):
    codigo = f"ART-4{curso_id}" if nivel == "Pregrado" else f"CPE-5{curso_id}"
    return {"periodo_id": periodo, "periodo": "MV" if periodo == "105" else "MVE",
            "curso_id": curso_id, "sis_id": sis or f"{codigo}-000000",
            "codigo_materia": codigo, "nivel": nivel,
            "nombre_curso": f"Curso {curso_id}",
            "subcuenta_id": subcuenta_id, "subcuenta": subcuenta,
            "url": f"https://poli.instructure.com/courses/{curso_id}"}


SUBCUENTAS = [
    inv.Subcuenta(319, "Máster-Pregrados-Escenarios"),
    inv.Subcuenta(317, "Máster-Pregrados-Tradicional"),
    inv.Subcuenta(323, "Máster-Posgrados-Unidades"),
]


# ── Los grupos de la pagina de Tareas ───────────────────────────────────
#
# El grupo se identifica por su CONTENIDO (lleva calificables), no por su
# nombre ni por su ponderacion, que esta a 0 en toda la instancia. Y la
# consolidacion es la unica accion del script capaz de perder trabajo de un
# aula, asi que la mayoria de estos tests defienden que no lo pierda.

URL_ENCUESTA = "https://academico.poligran.edu.co/encuesta/lticanvas"
URL_PREGUNTA = "https://academico.poligran.edu.co/pregunta/lticanvas"
URL_LABORATORIO = "https://laboratorios.poligran.edu.co/planemergencia/forma.php"


def tarea(aid, nombre, puntos=10.0):
    return {"id": aid, "name": nombre, "points_possible": puntos,
            "submission_types": ["online_upload"], "published": True}


def tarea_lti(aid, nombre, url, puntos=0.0):
    return {"id": aid, "name": nombre, "points_possible": puntos,
            "submission_types": ["external_tool"], "published": True,
            "external_tool_tag_attributes": {"url": url}}


def grupo(gid, nombre, actividades, posicion=1):
    return {"id": gid, "name": nombre, "position": posicion,
            "group_weight": 0.0, "assignments": list(actividades)}


class ClienteGrupos:
    """Curso de mentira con assignment_groups y sus actividades."""

    class _Resp:
        def __init__(self, status, cuerpo=None, text=""):
            self.status_code, self._c, self.text = status, cuerpo, text

        def json(self):
            return self._c

    def __init__(self, grupos, pondera=False, falla=False,
                 falla_mover=(), falla_borrar=(), no_vacia=()):
        self.grupos = [dict(g) for g in grupos]
        self.pondera = pondera
        self.falla = falla
        # Ids de actividad cuyo PUT de movimiento devuelve error.
        self.falla_mover = set(falla_mover)
        # Ids de grupo cuyo DELETE devuelve error.
        self.falla_borrar = set(falla_borrar)
        # Ids de grupo que, al releerlos, siguen trayendo actividades: el
        # movimiento dijo que si pero Canvas no lo aplico.
        self.no_vacia = set(no_vacia)
        self.escrituras = []

    # ── lectura ──────────────────────────────────────────────────────────
    def paginate(self, endpoint, params=None, operation="", strict=True):
        if self.falla:
            raise RuntimeError("Canvas se cayo")
        if endpoint.endswith("/assignment_groups"):
            return iter([dict(g) for g in self.grupos])
        return iter([])

    def _grupo(self, gid):
        return next((g for g in self.grupos if g["id"] == gid), None)

    def request(self, metodo, endpoint, data=None, params=None, **kw):
        if metodo == "GET":
            if "/assignment_groups/" in endpoint:
                gid = int(endpoint.rsplit("/", 1)[1])
                g = self._grupo(gid)
                if g is None:
                    return self._Resp(404, None, "not found")
                # Un grupo declarado `no_vacia` sigue trayendo algo dentro
                # al releerse: el PUT dijo que si, pero Canvas no lo aplico.
                asigs = list(g["assignments"])
                if gid in self.no_vacia and not asigs:
                    asigs = [tarea(999, "la que no se movio")]
                return self._Resp(200, {**g, "assignments": asigs})
            return self._Resp(200, {"apply_assignment_group_weights": self.pondera})

        self.escrituras.append((metodo, endpoint, dict(data or {}),
                                dict(params or {})))
        if metodo == "PUT" and "/assignments/" in endpoint:
            aid = int(endpoint.rsplit("/", 1)[1])
            if aid in self.falla_mover:
                return self._Resp(400, None, "no se pudo mover")
            destino = int((data or {})["assignment[assignment_group_id]"])
            for g in self.grupos:
                quedan = [a for a in g["assignments"] if a["id"] != aid]
                movida = [a for a in g["assignments"] if a["id"] == aid]
                if movida and g["id"] != destino:
                    g["assignments"] = quedan
                    self._grupo(destino)["assignments"].append(movida[0])
                    break
            return self._Resp(200, {})
        if metodo == "DELETE":
            gid = int(endpoint.rsplit("/", 1)[1])
            if gid in self.falla_borrar:
                return self._Resp(400, None, "no se pudo borrar")
            self.grupos = [g for g in self.grupos if g["id"] != gid]
            return self._Resp(200, {})
        return self._Resp(200, {})


# Los dos grupos como deben quedar: el acuerdo del area.
def _canonico():
    return [grupo(10, "Tareas", [tarea(1, "Parcial"), tarea(2, "Final")], 1),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 2)]


class TestLeerEstadoGrupos(unittest.TestCase):
    def test_ordena_por_posicion_aunque_canvas_los_devuelva_al_reves(self):
        client = ClienteGrupos(list(reversed(_canonico())))
        estado = inv.leer_estado_grupos(client, aula(7))
        self.assertEqual([g.nombre for g in estado.grupos],
                         ["Tareas", "Herramientas del profesor"])

    def test_un_fallo_de_lectura_se_reporta_y_no_lanza(self):
        estado = inv.leer_estado_grupos(ClienteGrupos([], falla=True), aula(7))
        self.assertIn("no se pudo leer", estado.aviso)
        self.assertEqual(estado.grupos, [])

    def test_lee_la_ponderacion_del_curso(self):
        for valor in (True, False):
            estado = inv.leer_estado_grupos(
                ClienteGrupos(_canonico(), pondera=valor), aula(7))
            self.assertEqual(estado.ponderacion_activa, valor)

    def test_si_no_se_puede_leer_la_ponderacion_se_supone_ENCENDIDA(self):
        # Lo contrario —suponerla apagada— dejaria consolidar un curso que
        # calcula la nota por grupos, y ahi mover si cambia la nota.
        class SinCurso(ClienteGrupos):
            def request(self, metodo, endpoint, **kw):
                if metodo == "GET" and "/assignment_groups/" not in endpoint:
                    raise RuntimeError("403")
                return super().request(metodo, endpoint, **kw)

        estado = inv.leer_estado_grupos(SinCurso(_canonico()), aula(7))
        self.assertTrue(estado.ponderacion_activa)
        self.assertIn("ponderación", estado.aviso)


class TestDestinoDeGrupos(unittest.TestCase):
    def _estado(self, grupos, **kw):
        return inv.leer_estado_grupos(ClienteGrupos(grupos, **kw), aula(7))

    def test_el_unico_con_calificables_es_el_destino(self):
        estado = self._estado(_canonico())
        self.assertEqual(estado.destino.nombre, "Tareas")
        self.assertEqual(estado.sobrantes, [])

    def test_el_que_ya_se_llama_tareas_manda_sobre_el_que_mas_tiene(self):
        # El caso del aula 100770: `Imported Assignments` tenia 3
        # calificables y `Tareas` solo 2. Elegir por cantidad habria
        # renombrado el equivocado.
        estado = self._estado([
            grupo(10, "Tareas", [tarea(1, "a"), tarea(2, "b")], 1),
            grupo(12, "Imported Assignments",
                  [tarea(4, "c"), tarea(5, "d"), tarea(6, "e")], 3),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 2)])
        self.assertEqual(estado.destino.nombre, "Tareas")
        self.assertEqual([g.nombre for g in estado.sobrantes],
                         ["Imported Assignments"])

    def test_sin_ninguno_llamado_tareas_manda_la_posicion(self):
        estado = self._estado([
            grupo(12, "Imported Assignments", [tarea(4, "c")], 3),
            grupo(10, "Actividades", [tarea(1, "a")], 1)])
        self.assertEqual(estado.destino.nombre, "Actividades")
        self.assertEqual([g.nombre for g in estado.sobrantes],
                         ["Imported Assignments"])

    def test_el_nombre_estandar_se_compara_normalizado(self):
        # "TAREAS" y "tareas" son el mismo grupo ya arreglado.
        for escrito in ("TAREAS", "tareas", "Tareas"):
            estado = self._estado([
                grupo(12, "Otro", [tarea(4, "c")], 1),
                grupo(10, escrito, [tarea(1, "a")], 2)])
            self.assertEqual(estado.destino.nombre, escrito)

    def test_sin_calificables_no_hay_destino(self):
        estado = self._estado([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1)])
        self.assertIsNone(estado.destino)
        self.assertEqual(estado.sobrantes, [])

    def test_los_grupos_vacios_tambien_sobran(self):
        # Un `Imported Assignments` sin nada dentro es ruido en la pagina.
        estado = self._estado(_canonico() + [grupo(12, "Imported Assignments", [], 3)])
        self.assertEqual([g.nombre for g in estado.sobrantes],
                         ["Imported Assignments"])

    def test_el_protegido_nunca_sobra(self):
        estado = self._estado(_canonico())
        self.assertNotIn("Herramientas del profesor",
                         [g.nombre for g in estado.sobrantes])


class TestGrupoProtegido(unittest.TestCase):
    def _estado(self, grupos):
        return inv.leer_estado_grupos(ClienteGrupos(grupos), aula(7))

    def test_se_reconoce_por_la_url_no_por_el_nombre(self):
        # Hay grupos llamados `Validación de módulo` porque tomaron el nombre
        # de su LTI, y `Herramientas Profesor` con mayuscula y sin "del".
        for nombre in ("Herramientas del profesor", "Herramientas Profesor",
                       "Herramientas profesor", "Validación de módulo"):
            estado = self._estado([
                grupo(10, "Tareas", [tarea(1, "a")], 1),
                grupo(11, nombre,
                      [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 2)])
            self.assertEqual(estado.protegido.nombre, nombre)

    def test_la_lti_de_creacion_de_preguntas_tambien_lo_identifica(self):
        estado = self._estado([
            grupo(10, "Tareas", [tarea(1, "a")], 1),
            grupo(11, "Herramientas", [tarea_lti(3, "Creación de preguntas",
                                                 URL_PREGUNTA)], 2)])
        self.assertIsNotNone(estado.protegido)

    def test_un_grupo_con_calificables_no_es_el_protegido_aunque_lleve_la_lti(self):
        # El aula 19742: `Tareas` lleva una LTI ademas de sus calificables.
        # Ese es el DESTINO, no el protegido; si se confundieran, el destino
        # quedaria fuera de su propia accion.
        estado = self._estado([
            grupo(10, "Tareas", [tarea(1, "a"),
                                 tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(4, "Creación de preguntas", URL_PREGUNTA)], 2)])
        self.assertEqual(estado.destino.nombre, "Tareas")
        self.assertEqual(estado.protegido.id, 11)

    def test_una_lti_que_no_es_del_profesor_no_protege_nada(self):
        # `Laboratorio` (laboratorios.poligran.edu.co) vive en un grupo y no
        # es una herramienta del profesor.
        estado = self._estado([
            grupo(10, "Tareas", [tarea(1, "a")], 1),
            grupo(12, "Laboratorios",
                  [tarea_lti(3, "Laboratorio", URL_LABORATORIO)], 2)])
        self.assertIsNone(estado.protegido)
        self.assertEqual([g.nombre for g in estado.sobrantes], ["Laboratorios"])


class TestRenombrarGrupoDeTareas(unittest.TestCase):
    def test_manda_solo_el_nombre(self):
        # `group_weight` y `rules` viajan en el mismo PUT: mandarlos
        # cambiaria en silencio como se calcula la nota.
        client = ClienteGrupos([
            grupo(10, "Actividades", [tarea(1, "a")], 1),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 2)])
        fila = inv.accion_renombrar_grupo_tareas(client, aula(7), False)
        self.assertEqual(len(client.escrituras), 1)
        metodo, endpoint, datos, _ = client.escrituras[0]
        self.assertEqual((metodo, endpoint),
                         ("PUT", "courses/7/assignment_groups/10"))
        self.assertEqual(datos, {"name": "Tareas"})
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_no_escribe_si_ya_se_llama_tareas(self):
        client = ClienteGrupos(_canonico())
        fila = inv.accion_renombrar_grupo_tareas(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_la_simulacion_no_escribe(self):
        client = ClienteGrupos([grupo(10, "Actividades", [tarea(1, "a")], 1)])
        fila = inv.accion_renombrar_grupo_tareas(client, aula(7), True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertEqual(fila["valor_despues"], "Tareas")

    def test_sin_grupo_calificable_se_reporta_y_no_escribe(self):
        client = ClienteGrupos([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1)])
        fila = inv.accion_renombrar_grupo_tareas(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("ningún grupo lleva actividades calificables", fila["detalle"])

    def test_avisa_de_los_grupos_de_sobra_aunque_solo_renombre(self):
        client = ClienteGrupos([
            grupo(10, "Actividades", [tarea(1, "a")], 1),
            grupo(12, "Imported Assignments", [tarea(2, "b")], 2)])
        fila = inv.accion_renombrar_grupo_tareas(client, aula(7), True)
        self.assertIn("Imported Assignments", fila["detalle"])

    def test_la_negativa_de_canvas_se_reporta(self):
        class Rechaza(ClienteGrupos):
            def request(self, metodo, endpoint, **kw):
                if metodo == "PUT":
                    self.escrituras.append((metodo, endpoint, {}, {}))
                    return self._Resp(401, None, "sin permiso")
                return super().request(metodo, endpoint, **kw)

        fila = inv.accion_renombrar_grupo_tareas(
            Rechaza([grupo(10, "Actividades", [tarea(1, "a")], 1)]), aula(7), False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("401", fila["detalle"])


class TestReordenarGrupos(unittest.TestCase):
    def test_deja_tareas_primero_y_herramientas_segundo(self):
        client = ClienteGrupos([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1),
            grupo(10, "Tareas", [tarea(1, "a")], 2)])
        fila = inv.accion_reordenar_grupos(client, aula(7), False)
        self.assertEqual([(e[1], e[2]) for e in client.escrituras],
                         [("courses/7/assignment_groups/10", {"position": "1"}),
                          ("courses/7/assignment_groups/11", {"position": "2"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_el_orden_correcto_es_relativo_no_el_numero(self):
        # Posiciones 2 y 3: en la interfaz se ve bien, no hay que tocarlo.
        client = ClienteGrupos([
            grupo(10, "Tareas", [tarea(1, "a")], 2),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 3)])
        fila = inv.accion_reordenar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_con_grupos_de_sobra_se_niega_y_pide_consolidar(self):
        client = ClienteGrupos(_canonico()
                               + [grupo(12, "Imported Assignments", [tarea(9, "x")], 3)])
        fila = inv.accion_reordenar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("consolida antes", fila["detalle"])

    def test_la_simulacion_no_escribe(self):
        client = ClienteGrupos([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1),
            grupo(10, "Tareas", [tarea(1, "a")], 2)])
        fila = inv.accion_reordenar_grupos(client, aula(7), True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_un_grupo_solo_ya_esta_de_primero_aunque_su_numero_no_sea_1(self):
        # Sin vecino, el numero de posicion no se ve: reescribirlo seria
        # tocar un aula para nada.
        client = ClienteGrupos([grupo(10, "Tareas", [tarea(1, "a")], 3)])
        fila = inv.accion_reordenar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)


class TestConsolidarGrupos(unittest.TestCase):
    def _con_sobrante(self, **kw):
        return ClienteGrupos([
            grupo(10, "Tareas", [tarea(1, "a"), tarea(2, "b")], 1),
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 2),
            grupo(12, "Imported Assignments",
                  [tarea(4, "c"), tarea(5, "d")], 3)], **kw)

    def test_mueve_cada_actividad_y_luego_borra_el_grupo_vacio(self):
        client = self._con_sobrante()
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        movimientos = [(e[1], e[2]) for e in client.escrituras if e[0] == "PUT"]
        self.assertEqual(movimientos, [
            ("courses/7/assignments/4", {"assignment[assignment_group_id]": "10"}),
            ("courses/7/assignments/5", {"assignment[assignment_group_id]": "10"})])
        borrados = [e for e in client.escrituras if e[0] == "DELETE"]
        self.assertEqual([e[1] for e in borrados],
                         ["courses/7/assignment_groups/12"])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_el_put_de_mover_lleva_SOLO_el_grupo(self):
        # Ni fechas, ni puntos, ni publicacion: "no se deben modificar las
        # tareas ya existentes".
        client = self._con_sobrante()
        inv.accion_consolidar_grupos(client, aula(7), False)
        for metodo, endpoint, datos, _ in client.escrituras:
            if metodo == "PUT":
                self.assertEqual(list(datos), ["assignment[assignment_group_id]"])

    def test_el_delete_lleva_move_assignments_to_como_cinturon(self):
        client = self._con_sobrante()
        inv.accion_consolidar_grupos(client, aula(7), False)
        borrado = next(e for e in client.escrituras if e[0] == "DELETE")
        self.assertEqual(borrado[3], {"move_assignments_to": 10})

    def test_NO_borra_el_grupo_si_al_releerlo_sigue_con_actividades(self):
        # El seguro: un grupo con actividades dentro las pierde al borrarse.
        client = self._con_sobrante(no_vacia=[12])
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual([e for e in client.escrituras if e[0] == "DELETE"], [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se borra", fila["detalle"])

    def test_si_un_movimiento_falla_no_se_borra_el_grupo(self):
        client = self._con_sobrante(falla_mover=[5])
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual([e for e in client.escrituras if e[0] == "DELETE"], [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se pudo mover", fila["detalle"])

    def test_nunca_toca_el_grupo_protegido(self):
        client = self._con_sobrante()
        inv.accion_consolidar_grupos(client, aula(7), False)
        tocados = [e[1] for e in client.escrituras]
        self.assertNotIn("courses/7/assignment_groups/11", tocados)
        self.assertNotIn("courses/7/assignments/3", tocados)

    def test_se_niega_si_la_ponderacion_por_grupos_esta_activada(self):
        # Ahi mover una actividad de grupo SI cambia la nota.
        client = self._con_sobrante(pondera=True)
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("ponderación por grupos", fila["detalle"])

    def test_la_simulacion_no_escribe_pero_dice_el_plan(self):
        client = self._con_sobrante()
        fila = inv.accion_consolidar_grupos(client, aula(7), True)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertIn("se mueven 2 actividades", fila["detalle"])
        self.assertIn("Imported Assignments", fila["detalle"])

    def test_un_aula_ya_consolidada_no_se_toca(self):
        client = ClienteGrupos(_canonico())
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)
        self.assertIn("ya tiene un solo grupo", fila["detalle"])

    def test_el_grupo_vacio_se_borra_sin_mover_nada(self):
        client = ClienteGrupos(_canonico()
                               + [grupo(12, "Imported Assignments", [], 3)])
        inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual([e[0] for e in client.escrituras], ["DELETE"])

    def test_un_borrado_rechazado_se_reporta(self):
        client = self._con_sobrante(falla_borrar=[12])
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se pudo borrar", fila["detalle"])

    def test_sin_grupo_calificable_no_consolida_nada(self):
        client = ClienteGrupos([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1),
            grupo(12, "Imported Assignments", [], 2)])
        fila = inv.accion_consolidar_grupos(client, aula(7), False)
        self.assertEqual(client.escrituras, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)


class TestFilaEInformeDeGrupos(unittest.TestCase):
    def test_la_fila_lleva_todas_las_columnas(self):
        estado = inv.leer_estado_grupos(ClienteGrupos(_canonico()), aula(7))
        fila = inv._fila_grupos(estado)
        self.assertEqual(set(fila), set(inv.COLUMNAS_GRUPOS))

    def test_el_aula_canonica_sale_toda_en_si(self):
        estado = inv.leer_estado_grupos(ClienteGrupos(_canonico()), aula(7))
        fila = inv._fila_grupos(estado)
        self.assertEqual(fila["nombre_ok"], "Sí")
        self.assertEqual(fila["orden_ok"], "Sí")
        self.assertEqual(fila["hay_que_consolidar"], "No")
        self.assertEqual(fila["protegido"], "Sí")
        self.assertEqual(fila["calificables"], 2)

    def test_el_aula_con_sobrantes_lo_dice_y_cuenta_lo_que_se_moveria(self):
        client = ClienteGrupos(_canonico()
                               + [grupo(12, "Imported Assignments",
                                        [tarea(4, "c"), tarea(5, "d")], 3)])
        fila = inv._fila_grupos(inv.leer_estado_grupos(client, aula(7)))
        self.assertEqual(fila["hay_que_consolidar"], "Sí")
        self.assertEqual(fila["sobrantes"], "Imported Assignments")
        self.assertEqual(fila["actividades_a_mover"], 2)
        # Con grupos de sobra el orden no se considera correcto.
        self.assertEqual(fila["orden_ok"], "No")

    def test_el_aula_sin_grupo_calificable_deja_las_columnas_en_blanco(self):
        client = ClienteGrupos([
            grupo(11, "Herramientas del profesor",
                  [tarea_lti(3, "Validación de módulo", URL_ENCUESTA)], 1)])
        fila = inv._fila_grupos(inv.leer_estado_grupos(client, aula(7)))
        self.assertEqual(fila["nombre_tareas"], "")
        self.assertEqual(fila["nombre_ok"], "")
        self.assertEqual(fila["calificables"], 0)


class TestMenuDeGrupos(unittest.TestCase):
    def _capturar(self):
        vistos = []
        original = inv.recorrer_menu
        inv.recorrer_menu = lambda enc, ops, **kw: vistos.append((enc, list(ops)))
        self.addCleanup(setattr, inv, "recorrer_menu", original)
        return vistos

    def test_las_cuatro_opciones_y_ninguna_pendiente(self):
        vistos = self._capturar()
        inv.menu_grupos_de_tareas(None, None)
        encabezado, opciones = vistos[0]
        self.assertEqual(encabezado, "📝 Grupos de la página de Tareas")
        self.assertEqual(len(opciones), 4)
        self.assertTrue(all(o.accion for o in opciones))

    def test_las_etiquetas_nombran_el_estandar(self):
        vistos = self._capturar()
        inv.menu_grupos_de_tareas(None, None)
        etiquetas = [o.etiqueta for o in vistos[0][1]]
        self.assertTrue(any("«Tareas»" in e for e in etiquetas))
        self.assertTrue(any("«Herramientas del profesor» 2º" in e for e in etiquetas))
        self.assertTrue(any("BORRA" in e for e in etiquetas))

    def test_el_informe_no_escribe_en_canvas(self):
        # La primera opcion es de solo lectura: ninguna etiqueta la marca.
        vistos = self._capturar()
        inv.menu_grupos_de_tareas(None, None)
        self.assertNotIn("ESCRIBE", vistos[0][1][0].etiqueta)

    def test_el_tronco_nombra_los_informes_sin_el_prefijo_de_lti(self):
        self.assertEqual(inv.NORMA_GRUPOS.prefijo_archivo, "grupos_de_tareas")
        self.assertEqual(inv.NORMA_GRUPOS.nombre, "Tareas")


class TestDisenoInstruccional(unittest.TestCase):
    def test_los_cuatro_valores_se_reconocen(self):
        for valor in ("Tradicional", "Escenarios", "Unidades", "Secuencial"):
            self.assertEqual(inv.normalizar_diseno(valor), valor)

    def test_se_acepta_como_lo_escriba_el_area(self):
        # Lo diligencian personas: mayúsculas y espacios sobrantes son normales.
        self.assertEqual(inv.normalizar_diseno("  escenarios "), "Escenarios")
        self.assertEqual(inv.normalizar_diseno("UNIDADES"), "Unidades")

    def test_no_se_adivinan_sinonimos(self):
        # Un destino adivinado manda el aula a una subcuenta equivocada, y eso
        # no se nota hasta que alguien la busca donde ya no está.
        for valor in ("Por Escenarios", "Modelo 2022", "escenario", ""):
            self.assertEqual(inv.normalizar_diseno(valor), "")

    def test_el_nombre_del_destino_cruza_nivel_y_diseno(self):
        self.assertEqual(inv.nombre_subcuenta_destino("Pregrado", "Escenarios"),
                         "Máster-Pregrados-Escenarios")
        self.assertEqual(inv.nombre_subcuenta_destino("Posgrado", "Unidades"),
                         "Máster-Posgrados-Unidades")

    def test_sin_nivel_legible_no_hay_destino(self):
        # Hay aulas como MV-2324-000000, que no son ni pregrado ni posgrado.
        self.assertEqual(inv.nombre_subcuenta_destino("", "Escenarios"), "")


class TestResolverDestino(unittest.TestCase):
    def setUp(self):
        self.por_nombre = inv.indexar_subcuentas(SUBCUENTAS)

    def test_resuelve_la_subcuenta_desde_el_archivo(self):
        aula = aula_movible(1, sis="ART-41341-000000")
        mov, motivo = inv.resolver_destino_subcuenta(
            aula, {"ART-41341-000000": "Escenarios"}, self.por_nombre)
        self.assertEqual(motivo, "")
        self.assertEqual(mov.destino_id, 319)
        self.assertEqual(mov.campo, "course[account_id]")

    def test_el_aula_sin_diligenciar_no_se_mueve(self):
        # El archivo trae las 1231 y el área lo llena por tandas: no diligenciar
        # no es un error, es "todavía no".
        mov, motivo = inv.resolver_destino_subcuenta(aula_movible(2), {}, self.por_nombre)
        self.assertIsNone(mov)
        self.assertIn("sin diseño instruccional", motivo)

    def test_subcuenta_inexistente_en_canvas_se_reporta(self):
        aula = aula_movible(3, sis="ART-43-000000")
        mov, motivo = inv.resolver_destino_subcuenta(
            aula, {"ART-43-000000": "Secuencial"}, self.por_nombre)
        self.assertIsNone(mov)
        self.assertIn("no existe en Canvas", motivo)

    def test_el_periodo_sale_del_nivel_sin_archivo(self):
        aula = aula_movible(4, nivel="Posgrado", periodo="105")
        mov, motivo = inv.resolver_destino_periodo(aula, {"106": "MVE"})
        self.assertEqual(motivo, "")
        self.assertEqual(mov.destino_id, "106")
        self.assertEqual(mov.campo, "course[term_id]")

    def test_sin_nivel_no_hay_periodo_destino(self):
        aula = aula_movible(5)
        aula["nivel"] = ""
        mov, motivo = inv.resolver_destino_periodo(aula, {"105": "MV"})
        self.assertIsNone(mov)
        self.assertIn("no dice el nivel", motivo)


class TestMoverAula(unittest.TestCase):
    def _mov(self, aula, destino_id=319, tipo=None):
        return inv.Movimiento(aula, tipo or inv.MOVIMIENTO_SUBCUENTA,
                              destino_id, "Máster-Pregrados-Escenarios")

    def test_mover_manda_solo_el_account_id(self):
        # Un PUT que además tocara el periodo o el estado sería un problema
        # silencioso repetido 1200 veces.
        client = ClienteEscritura()
        fila = inv.mover_aula(client, self._mov(aula_movible(7836)), simular=False)
        self.assertEqual(client.puts,
                         [("PUT", "courses/7836", {"course[account_id]": 319})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["origen_id"], 205)
        self.assertEqual(fila["destino_id"], 319)

    def test_mover_de_periodo_manda_term_id(self):
        client = ClienteEscritura()
        aula = aula_movible(9, nivel="Posgrado", periodo="105")
        inv.mover_aula(client, inv.Movimiento(aula, inv.MOVIMIENTO_PERIODO, "106", "MVE"),
                       simular=False)
        self.assertEqual(client.puts[0][2], {"course[term_id]": "106"})

    def test_la_simulacion_no_escribe(self):
        client = ClienteEscritura()
        fila = inv.mover_aula(client, self._mov(aula_movible(10)), simular=True)
        self.assertEqual(client.puts, [], "una simulación no debe escribir en Canvas")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_no_toca_la_que_ya_esta_en_destino(self):
        client = ClienteEscritura()
        aula = aula_movible(11, subcuenta_id=319, subcuenta="Máster-Pregrados-Escenarios")
        fila = inv.mover_aula(client, self._mov(aula), simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_la_negativa_de_canvas_se_reporta_y_no_revienta(self):
        client = ClienteEscritura(rechaza=[12])
        fila = inv.mover_aula(client, self._mov(aula_movible(12)), simular=False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        # El aula queda donde estaba, no donde se pretendía dejarla.
        self.assertEqual(fila["origen_id"], 205)
        self.assertIn("401", fila["detalle"])

    def test_la_fila_lleva_todas_las_columnas(self):
        fila = inv.mover_aula(ClienteEscritura(), self._mov(aula_movible(13)),
                              simular=True)
        self.assertEqual(set(fila), set(inv.COLUMNAS_MOVIMIENTO))

    def test_mover_de_subcuenta_no_cambia_la_coherencia_de_periodo(self):
        # Un posgrado alojado en 105 sigue mal alojado después de moverlo de
        # subcuenta: son dos defectos independientes.
        aula = aula_movible(14, nivel="Posgrado", periodo="105")
        fila = inv.mover_aula(ClienteEscritura(),
                              inv.Movimiento(aula, inv.MOVIMIENTO_SUBCUENTA, 323,
                                             "Máster-Posgrados-Unidades"),
                              simular=True)
        self.assertEqual(fila["nivel_coherente_despues"], "No")

    def test_mover_de_periodo_repara_la_coherencia(self):
        aula = aula_movible(15, nivel="Posgrado", periodo="105")
        fila = inv.mover_aula(ClienteEscritura(),
                              inv.Movimiento(aula, inv.MOVIMIENTO_PERIODO, "106", "MVE"),
                              simular=True)
        self.assertEqual(fila["nivel_coherente_despues"], "Sí")


class TestLeerDisenos(unittest.TestCase):
    def _escribir(self, filas):
        ruta = Path(tempfile.mkdtemp()) / inv.ARCHIVO_DISENOS
        pd.DataFrame(filas).to_excel(ruta, sheet_name=inv.HOJA_DISENOS, index=False)
        return ruta

    def test_lee_solo_lo_diligenciado(self):
        ruta = self._escribir([
            {"sis_id": "ART-41341-000000", "diseno_instruccional": "Escenarios"},
            {"sis_id": "CSC-42239-000000", "diseno_instruccional": ""},
        ])
        disenos, rechazadas = inv.leer_disenos(ruta)
        self.assertEqual(disenos, {"ART-41341-000000": "Escenarios"})
        self.assertEqual(rechazadas, [])

    def test_el_valor_no_reconocido_se_rechaza_y_no_se_adivina(self):
        ruta = self._escribir([
            {"sis_id": "ART-41341-000000", "diseno_instruccional": "Por Escenarios"},
        ])
        disenos, rechazadas = inv.leer_disenos(ruta)
        self.assertEqual(disenos, {})
        self.assertEqual(rechazadas,
                         [{"sis_id": "ART-41341-000000", "valor_escrito": "Por Escenarios"}])

    def test_sin_la_columna_esperada_dice_cual_falta(self):
        ruta = self._escribir([{"sis_id": "ART-41341-000000", "otra_cosa": "x"}])
        with self.assertRaises(ValueError) as e:
            inv.leer_disenos(ruta)
        self.assertIn("diseno_instruccional", str(e.exception))


class TestResolverLote(unittest.TestCase):
    def test_separa_las_resolubles_de_las_que_no(self):
        aulas = [aula_movible(1, sis="A-41-000000"), aula_movible(2, sis="B-42-000000")]
        movimientos, sin_destino = inv._resolver_movimientos(
            aulas, inv.MOVIMIENTO_SUBCUENTA, {"A-41-000000": "Escenarios"},
            inv.indexar_subcuentas(SUBCUENTAS), {})
        self.assertEqual([m.aula["sis_id"] for m in movimientos], ["A-41-000000"])
        self.assertEqual([f["sis_id"] for f in sin_destino], ["B-42-000000"])

    def test_la_fila_sin_destino_lleva_sus_columnas(self):
        _, sin_destino = inv._resolver_movimientos(
            [aula_movible(1)], inv.MOVIMIENTO_SUBCUENTA, {},
            inv.indexar_subcuentas(SUBCUENTAS), {})
        self.assertEqual(set(sin_destino[0]), set(inv.COLUMNAS_SIN_DESTINO))


class TestConfiguracion(unittest.TestCase):
    def test_periodos_por_defecto(self):
        anterior = os.environ.pop("AULAS_MASTER_TERM_IDS", None)
        try:
            self.assertEqual(inv.terms_configurados(), ["105", "106"])
        finally:
            if anterior is not None:
                os.environ["AULAS_MASTER_TERM_IDS"] = anterior

    def test_periodos_desde_el_entorno(self):
        os.environ["AULAS_MASTER_TERM_IDS"] = " 105 ; 106, 210 "
        self.addCleanup(os.environ.pop, "AULAS_MASTER_TERM_IDS", None)
        self.assertEqual(inv.terms_configurados(), ["105", "106", "210"])


def tab(tab_id, label, hidden=False, unused=False, position=1):
    """Un tab como lo devuelve Canvas DE VERDAD.

    `hidden` no viaja como False: cuando el ítem es visible la clave no
    aparece (comprobado contra la instancia). Si el falso la mandara siempre,
    los tests pasarían con un código que contra Canvas leería mal el estado.
    """
    crudo = {"id": tab_id, "label": label, "position": position,
             "visibility": "admins" if (hidden or unused) else "public"}
    if hidden:
        crudo["hidden"] = True
    if unused:
        crudo["unused"] = True
    return crudo


# La navegación real de un aula máster, recortada a lo que distingue casos.
TABS_AULA = [
    tab("home", "Página de Inicio", position=1),
    tab("announcements", "Anuncios", unused=True, position=2),
    tab("files", "Archivos", hidden=True, position=3),
    tab("modules", "Módulos", position=4),
    tab("context_external_tool_38", "Chat", position=5),
    tab("settings", "Configuraciones", position=6),
]


class ClienteTabs:
    """courses/:id/tabs de mentira, con la mecánica real de Canvas.

    Los PUT sobre un tab `unused` devuelven 200 y NO cambian nada, que es lo
    que hace Canvas y la razón de que exista RESULTADO_SIN_EFECTO.
    """

    class _Resp:
        def __init__(self, status, text=""):
            self.status_code, self.text = status, text

    def __init__(self, tabs_por_curso=None, rechaza_get=()):
        self.tabs = tabs_por_curso or {}
        self.rechaza_get = set(rechaza_get)
        self.puts = []

    def get(self, endpoint, params=None, operation=""):
        curso = int(endpoint.split("/")[1])
        if curso in self.rechaza_get:
            raise inv.CanvasAPIError(endpoint=endpoint, status_code=403,
                                     body="Forbidden", operation=operation)
        return [dict(t) for t in self.tabs.get(curso, TABS_AULA)]

    def request(self, metodo, endpoint, data=None, **kw):
        partes = endpoint.split("/")
        curso, tab_id = int(partes[1]), partes[3]
        self.puts.append((curso, tab_id, dict(data or {})))

        actuales = self.tabs.setdefault(curso, [dict(t) for t in TABS_AULA])
        destino = next((t for t in actuales if t["id"] == tab_id), None)
        if destino is None:
            return self._Resp(404, '{"error":"no existe"}')
        if tab_id in inv.TABS_NO_ADMINISTRABLES:
            return self._Resp(400, '{"error":"No se puede administrar %s"}' % tab_id)
        if destino.get("unused"):
            return self._Resp(200)  # Canvas acepta y no cambia nada
        if data.get("hidden") == "true":
            destino["hidden"] = True
        else:
            destino.pop("hidden", None)
        return self._Resp(200)


class TestLeerNavegacion(unittest.TestCase):
    def test_los_tres_estados_van_por_separado(self):
        items = inv.leer_navegacion(ClienteTabs(), 1)
        por_etiqueta = {i.etiqueta: i.estado for i in items}
        self.assertEqual(por_etiqueta["Módulos"], inv.ESTADO_VISIBLE)
        self.assertEqual(por_etiqueta["Archivos"], inv.ESTADO_OCULTO)
        # 'Sin usar' no es lo mismo que 'oculto': uno lo decidió alguien y el
        # otro es consecuencia de que la sección esté vacía.
        self.assertEqual(por_etiqueta["Anuncios"], inv.ESTADO_VACIO)

    def test_visible_es_la_ausencia_del_campo(self):
        # Canvas quita 'hidden' al mostrar en vez de mandarlo como False.
        item = inv.buscar_item(inv.leer_navegacion(ClienteTabs(), 1), "Módulos")
        self.assertFalse(item.oculto)

    def test_home_y_settings_no_son_administrables(self):
        items = {i.etiqueta: i for i in inv.leer_navegacion(ClienteTabs(), 1)}
        self.assertFalse(items["Página de Inicio"].administrable)
        self.assertFalse(items["Configuraciones"].administrable)
        self.assertTrue(items["Módulos"].administrable)


class TestBuscarItem(unittest.TestCase):
    def setUp(self):
        self.items = inv.leer_navegacion(ClienteTabs(), 1)

    def test_por_nombre_ignorando_tildes_y_mayusculas(self):
        self.assertEqual(inv.buscar_item(self.items, "modulos").tab_id, "modules")
        self.assertEqual(inv.buscar_item(self.items, "MÓDULOS").tab_id, "modules")

    def test_el_id_de_las_lti_cambia_entre_aulas_y_el_nombre_manda(self):
        # 'Office 365' es context_external_tool_160 en unas aulas y _45 en
        # otras: buscar por id daría 'no lo tiene' en la mitad de ellas.
        otra_aula = [tab("context_external_tool_45", "Chat", position=1)]
        item = inv.buscar_item(inv.leer_navegacion(ClienteTabs({9: otra_aula}), 9),
                               "Chat", tab_id="context_external_tool_38")
        self.assertEqual(item.tab_id, "context_external_tool_45")

    def test_el_id_sirve_de_respaldo_si_el_nombre_no_coincide(self):
        renombrado = [tab("modules", "Unidades del curso", position=1)]
        item = inv.buscar_item(inv.leer_navegacion(ClienteTabs({9: renombrado}), 9),
                               "Módulos", tab_id="modules")
        self.assertEqual(item.etiqueta, "Unidades del curso")

    def test_lo_que_no_esta_devuelve_none(self):
        self.assertIsNone(inv.buscar_item(self.items, "Office 365"))


class TestCambiarNavegacion(unittest.TestCase):
    def test_ocultar_manda_hidden_true(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Módulos", ocultar=True,
                                      simular=False)
        self.assertEqual(client.puts, [(1, "modules", {"hidden": "true"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(fila["estado_antes"], inv.ESTADO_VISIBLE)
        self.assertEqual(fila["estado_despues"], inv.ESTADO_OCULTO)

    def test_habilitar_manda_hidden_false(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Archivos", ocultar=False,
                                      simular=False)
        self.assertEqual(client.puts, [(1, "files", {"hidden": "false"})])
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)

    def test_no_escribe_si_ya_esta_asi(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Archivos", ocultar=True,
                                      simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_CAMBIO)

    def test_la_simulacion_lee_pero_no_escribe(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Módulos", ocultar=True,
                                      simular=True)
        self.assertEqual(client.puts, [], "una simulación no debe escribir")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)

    def test_una_seccion_vacia_se_reporta_sin_efecto_y_no_se_escribe(self):
        # Canvas contesta 200 a un PUT sobre un tab 'unused' y no cambia nada
        # (comprobado). Contarlo como "cambiado" seria reportar un cambio que
        # no ocurrio.
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Anuncios", ocultar=False,
                                      simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIN_EFECTO)
        self.assertEqual(fila["estado_despues"], inv.ESTADO_VACIO)
        self.assertIn("vacía", fila["detalle"])

    def test_el_aula_que_no_tiene_el_item_no_es_un_fallo(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Office 365", ocultar=True,
                                      simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_NO_ESTA)

    def test_los_no_administrables_no_llegan_a_escribirse(self):
        client = ClienteTabs()
        fila = inv.cambiar_navegacion(client, aula(1), "Página de Inicio",
                                      ocultar=True, simular=False)
        self.assertEqual(client.puts, [], "Canvas responderia 400; no se gasta la llamada")
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)

    def test_un_get_fallido_no_se_lee_como_ya_estaba(self):
        client = ClienteTabs(rechaza_get=[1])
        fila = inv.cambiar_navegacion(client, aula(1), "Módulos", ocultar=True,
                                      simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se pudo leer", fila["detalle"])

    def test_la_fila_lleva_todas_las_columnas(self):
        fila = inv.cambiar_navegacion(ClienteTabs(), aula(1), "Módulos",
                                      ocultar=True, simular=True)
        self.assertEqual(set(fila), set(inv.COLUMNAS_NAVEGACION))

    def test_un_fallo_no_detiene_el_lote(self):
        client = ClienteTabs(rechaza_get=[2])
        filas, errores = inv._revisar_en_paralelo(
            lambda a: inv.cambiar_navegacion(client, a, "Módulos", True, simular=False),
            [aula(1), aula(2), aula(3)])
        self.assertEqual(errores, [])
        por_curso = {f["curso_id"]: f["resultado"] for f in filas}
        self.assertEqual(por_curso[1], inv.RESULTADO_CAMBIADA)
        self.assertEqual(por_curso[2], inv.RESULTADO_ERROR)
        self.assertEqual(por_curso[3], inv.RESULTADO_CAMBIADA)


class TestCatalogoNavegacion(unittest.TestCase):
    def test_lee_una_sola_aula(self):
        client = ClienteTabs()
        items, muestra = inv.catalogo_navegacion(client, [aula(1), aula(2), aula(3)])
        self.assertEqual(muestra["curso_id"], 1)
        self.assertEqual(len(items), len(TABS_AULA))

    def test_si_la_primera_falla_prueba_con_la_siguiente(self):
        client = ClienteTabs(rechaza_get=[1])
        items, muestra = inv.catalogo_navegacion(client, [aula(1), aula(2)])
        self.assertEqual(muestra["curso_id"], 2)
        self.assertTrue(items)

    def test_sin_ninguna_legible_devuelve_vacio(self):
        client = ClienteTabs(rechaza_get=[1, 2])
        items, muestra = inv.catalogo_navegacion(client, [aula(1), aula(2)])
        self.assertEqual(items, [])
        self.assertIsNone(muestra)


class TestElegirItems(unittest.TestCase):
    def setUp(self):
        self.items = inv.leer_navegacion(ClienteTabs(), 1)

    def _responder(self, texto):
        inv.input = lambda _: texto
        self.addCleanup(lambda: hasattr(inv, "input") and delattr(inv, "input"))

    def test_varios_numeros(self):
        # Los no administrables no se numeran: 1=Anuncios, 2=Archivos,
        # 3=Modulos, 4=Chat.
        self._responder("2,3")
        self.assertEqual([e for e, _ in inv.elegir_items(self.items)],
                         ["Archivos", "Módulos"])

    def test_enter_cancela(self):
        self._responder("")
        self.assertEqual(inv.elegir_items(self.items), [])

    def test_un_nombre_que_no_esta_en_la_muestra_se_acepta(self):
        # 'Office 365' solo esta en algunas aulas: escribirlo a mano es la via
        # para los items que el aula de muestra no tiene.
        self._responder("Office 365")
        self.assertEqual(inv.elegir_items(self.items), [("Office 365", "")])

    def test_los_no_administrables_se_rechazan_aunque_se_escriban(self):
        self._responder("Página de Inicio")
        self.assertEqual(inv.elegir_items(self.items), [])

    def test_no_se_repite_el_mismo_item(self):
        self._responder("3,3,Módulos")
        self.assertEqual(inv.elegir_items(self.items), [("Módulos", "modules")])


class TestResumenNavegacion(unittest.TestCase):
    def test_separa_los_cambios_de_lo_que_no_tuvo_efecto(self):
        filas = [
            inv._fila_navegacion(aula(1), "Anuncios", inv.RESULTADO_SIN_EFECTO),
            inv._fila_navegacion(aula(2), "Anuncios", inv.RESULTADO_SIN_EFECTO),
            inv._fila_navegacion(aula(3), "Módulos", inv.RESULTADO_CAMBIADA),
            inv._fila_navegacion(aula(4), "Módulos", inv.RESULTADO_NO_ESTA),
        ]
        resumen = {f["indicador"]: f["valor"] for f in inv._resumen_navegacion(
            [("Anuncios", "announcements"), ("Módulos", "modules")],
            filas, ocultar=False, simular=False, errores=0)}
        self.assertEqual(resumen["Sin efecto (sección vacía)"], 2)
        self.assertEqual(resumen["Cambiados"], 1)
        self.assertEqual(resumen["Aulas que no tienen el ítem"], 1)
        # Y el desglose por ítem, que es lo que se mira cuando se eligen varios.
        self.assertEqual(resumen["«Anuncios» — cambiados"], 0)
        self.assertEqual(resumen["«Módulos» — cambiados"], 1)


class ClienteOrden(ClienteTabs):
    """Como ClienteTabs, pero los PUT de `position` DESPLAZAN al resto.

    Es la mecánica real de Canvas (comprobada en el aula 76519): mover un
    ítem a la posición 4 empuja un puesto abajo a todos los de debajo. Un
    falso que se limitara a guardar el número dejaría pasar código que contra
    Canvas produce un orden distinto del pedido.
    """

    def request(self, metodo, endpoint, data=None, **kw):
        partes = endpoint.split("/")
        curso, tab_id = int(partes[1]), partes[3]
        self.puts.append((curso, tab_id, dict(data or {})))

        actuales = self.tabs.setdefault(curso, [dict(t) for t in TABS_AULA])
        if tab_id in inv.TABS_NO_ADMINISTRABLES:
            return self._Resp(400, '{"error":"No se puede administrar %s"}' % tab_id)
        indice = next((i for i, t in enumerate(actuales) if t["id"] == tab_id), None)
        if indice is None:
            return self._Resp(404, '{"error":"no existe"}')

        destino = int(data["position"])
        if not 1 <= destino <= len(actuales):
            # Canvas: 400 {"error":"La ubicación de la pestaña no es válida"}
            return self._Resp(400, '{"error":"La ubicación de la pestaña no es válida"}')
        actuales.insert(destino - 1, actuales.pop(indice))
        for numero, tab in enumerate(actuales, start=1):
            tab["position"] = numero
        return self._Resp(200)

    def orden(self, curso=1):
        return [t["label"] for t in self.tabs.get(curso, TABS_AULA)]


# Un aula desordenada respecto al canónico, con un ítem que la lista no
# nombra (SCORM) para comprobar que queda detrás.
TABS_DESORDENADA = [
    tab("home", "Página de Inicio", position=1),
    tab("search", "Búsqueda con IgniteAI", position=2),
    tab("announcements", "Anuncios", position=3),
    tab("assignments", "Tareas", position=4),
    tab("modules", "Módulos", position=5),
    tab("context_external_tool_6", "SCORM", position=6),
    tab("context_external_tool_38", "Chat", position=7),
    tab("settings", "Configuraciones", position=8),
]


# La navegación REAL del aula 70977 (DRE-41929-000000), leída de Canvas. Los
# casos de 8 ítems no bastan para el cálculo de destinos: con pocos ítems el
# atajo ingenuo (mandar a cada uno su índice final) coincide por casualidad
# con el cálculo correcto, y el test que debía proteger eso pasaba en falso.
TABS_70977 = [
    tab("home", "Página de Inicio", position=1),
    tab("search", "Búsqueda con IgniteAI", position=2),
    tab("announcements", "Anuncios", unused=True, position=3),
    tab("context_external_tool_38", "Chat", position=4),
    tab("discussions", "Foros de discusión", position=5),
    tab("assignments", "Tareas", position=6),
    tab("grades", "Calificaciones", position=7),
    tab("people", "Personas", position=8),
    tab("modules", "Módulos", position=9),
    tab("context_external_tool_2593", "Bancos de ítems", position=10),
    tab("context_external_tool_2721", "Analíticas del curso", position=11),
    tab("context_external_tool_2948", "Lucid (pizarra)", position=12),
    tab("context_external_tool_3036", "Microsoft Education", position=13),
    tab("quizzes", "Evaluaciones", position=14),
    tab("pages", "Páginas", hidden=True, position=15),
    tab("files", "Archivos", hidden=True, position=16),
    tab("context_external_tool_6", "SCORM", hidden=True, position=17),
    tab("outcomes", "Competencias", hidden=True, position=18),
    tab("syllabus", "Programa del curso", hidden=True, position=19),
    tab("collaborations", "Colaboraciones", hidden=True, position=20),
    tab("context_external_tool_160", "Office 365", hidden=True, position=21),
    tab("settings", "Configuraciones", position=22),
]


class TestOrdenObjetivo(unittest.TestCase):
    def test_los_nombrados_van_en_el_orden_de_la_lista(self):
        items = inv.leer_navegacion(ClienteOrden({1: TABS_DESORDENADA}), 1)
        objetivo = [i.etiqueta for i in inv.orden_objetivo(items)]
        # Chat sube al 2.º y Búsqueda baja, que es el orden que pidió el área.
        self.assertEqual(objetivo[:5], ["Página de Inicio", "Chat", "Anuncios",
                                        "Tareas", "Módulos"])

    def test_los_no_nombrados_quedan_detras_conservando_su_orden(self):
        # SCORM no está en ORDEN_CANONICO: va al final, no se pierde ni se
        # coloca alfabéticamente.
        items = inv.leer_navegacion(ClienteOrden({1: TABS_DESORDENADA}), 1)
        objetivo = [i.etiqueta for i in inv.orden_objetivo(items)]
        self.assertEqual(objetivo[-2:], ["SCORM", "Configuraciones"])

    def test_no_pierde_ni_duplica_items(self):
        items = inv.leer_navegacion(ClienteOrden({1: TABS_DESORDENADA}), 1)
        objetivo = inv.orden_objetivo(items)
        self.assertEqual(sorted(i.tab_id for i in objetivo),
                         sorted(i.tab_id for i in items))

    def test_scorm_no_esta_en_la_lista_canonica(self):
        # Decisión del área: SCORM se queda al final, con los no nombrados.
        nombres = {inv.normalizar_titulo(c) for c in inv.ORDEN_CANONICO}
        self.assertNotIn(inv.normalizar_titulo("SCORM"), nombres)

    def test_igniteai_va_en_la_posicion_13(self):
        # Canvas SÍ la deja mover (comprobado); el área la quiere en la 13.
        self.assertEqual(inv.ORDEN_CANONICO[12], "Búsqueda con IgniteAI")
        self.assertEqual(inv.ORDEN_CANONICO[1], "Chat")


class TestMovimientosParaOrdenar(unittest.TestCase):
    def test_un_aula_ya_ordenada_no_genera_escrituras(self):
        client = ClienteOrden({1: TABS_DESORDENADA})
        items = inv.leer_navegacion(client, 1)
        ordenados = inv.orden_objetivo(items)
        self.assertEqual(inv.movimientos_para_ordenar(ordenados), [])

    def test_los_no_administrables_no_generan_movimiento(self):
        items = inv.leer_navegacion(ClienteOrden({1: TABS_DESORDENADA}), 1)
        movidos = {i.tab_id for i, _ in inv.movimientos_para_ordenar(items)}
        self.assertNotIn("home", movidos)
        self.assertNotIn("settings", movidos)

    def test_aplicar_los_movimientos_deja_el_orden_pedido(self):
        # La prueba de fondo: se aplican los PUT sobre un cliente que
        # DESPLAZA como Canvas, y el resultado tiene que ser el objetivo.
        client = ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]})
        items = inv.leer_navegacion(client, 1)
        esperado = [i.etiqueta for i in inv.orden_objetivo(items)]

        for item, destino in inv.movimientos_para_ordenar(items):
            client.request("PUT", f"courses/1/tabs/{item.tab_id}",
                           data={"position": destino})

        self.assertEqual(client.orden(1), esperado)

    def test_los_destinos_no_son_los_indices_de_la_lista(self):
        # Como `position` INSERTA y desplaza, los destinos que hay que mandar
        # no son "la posición final de cada ítem": se calculan sobre el estado
        # que va dejando cada movimiento. En el aula real 70977, Competencias
        # acaba 17.ª pero hay que pedirla en la 17 cuando ya se movieron once
        # ítems por encima — y varios ítems no generan movimiento ninguno.
        # Si alguien "simplifica" a enumerate(objetivo), este test cae.
        items = inv.leer_navegacion(ClienteOrden({1: TABS_70977}), 1)
        movimientos = inv.movimientos_para_ordenar(items)

        objetivo = [i for i in inv.orden_objetivo(items) if i.administrable]
        indices = {i.tab_id: n for n, i in enumerate(objetivo, start=1)}
        self.assertNotEqual([(i.tab_id, d) for i, d in movimientos],
                            [(i.tab_id, indices[i.tab_id]) for i, _ in movimientos])

    def test_aplicar_los_movimientos_deja_el_orden_pedido_en_un_aula_real(self):
        # La comprobación de fondo sobre la navegación real de 70977 (22
        # ítems): aplicar los PUT sobre un cliente que desplaza como Canvas
        # tiene que reproducir exactamente el orden canónico.
        client = ClienteOrden({1: [dict(t) for t in TABS_70977]})
        items = inv.leer_navegacion(client, 1)
        esperado = [i.etiqueta for i in inv.orden_objetivo(items)]

        for item, destino in inv.movimientos_para_ordenar(items):
            client.request("PUT", f"courses/1/tabs/{item.tab_id}",
                           data={"position": destino})

        self.assertEqual(client.orden(1), esperado)
        self.assertEqual(client.orden(1)[:4],
                         ["Página de Inicio", "Chat", "Anuncios",
                          "Microsoft Education"])
        # SCORM no está en la lista: queda detrás de los nombrados.
        self.assertEqual(client.orden(1)[-2:], ["SCORM", "Configuraciones"])


class TestOrdenarNavegacion(unittest.TestCase):
    def test_deja_el_aula_en_el_orden_canonico(self):
        client = ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]})
        fila = inv.ordenar_navegacion(client, aula(1), simular=False)
        self.assertEqual(fila["resultado"], inv.RESULTADO_CAMBIADA)
        self.assertEqual(client.orden(1)[:3],
                         ["Página de Inicio", "Chat", "Anuncios"])
        self.assertEqual(fila["movimientos"], len(client.puts))

    def test_la_simulacion_lee_pero_no_escribe(self):
        client = ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]})
        fila = inv.ordenar_navegacion(client, aula(1), simular=True)
        self.assertEqual(client.puts, [], "una simulación no debe escribir")
        self.assertEqual(fila["resultado"], inv.RESULTADO_SIMULADA)
        self.assertGreater(fila["movimientos"], 0)

    def test_un_aula_ya_ordenada_no_se_toca(self):
        client = ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]})
        inv.ordenar_navegacion(client, aula(1), simular=False)
        client.puts.clear()
        fila = inv.ordenar_navegacion(client, aula(1), simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_YA_ORDENADA)

    def test_no_toca_la_visibilidad(self):
        # Reordenar y decidir qué se ve son cosas distintas: ningún PUT del
        # reordenamiento puede llevar `hidden`.
        client = ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]})
        inv.ordenar_navegacion(client, aula(1), simular=False)
        self.assertTrue(client.puts)
        for _, _, datos in client.puts:
            self.assertNotIn("hidden", datos)

    def test_el_informe_dice_cuales_no_estaban_nombrados(self):
        fila = inv.ordenar_navegacion(
            ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]}), aula(1),
            simular=True)
        self.assertIn("SCORM", fila["no_nombrados"])

    def test_un_get_fallido_se_reporta(self):
        client = ClienteOrden(rechaza_get=[1])
        fila = inv.ordenar_navegacion(client, aula(1), simular=False)
        self.assertEqual(client.puts, [])
        self.assertEqual(fila["resultado"], inv.RESULTADO_ERROR)
        self.assertIn("no se pudo leer", fila["detalle"])

    def test_la_fila_lleva_todas_las_columnas(self):
        fila = inv.ordenar_navegacion(
            ClienteOrden({1: [dict(t) for t in TABS_DESORDENADA]}), aula(1),
            simular=True)
        self.assertEqual(set(fila), set(inv.COLUMNAS_ORDEN))

    def test_un_fallo_no_detiene_el_lote(self):
        client = ClienteOrden({n: [dict(t) for t in TABS_DESORDENADA]
                               for n in (1, 2, 3)}, rechaza_get=[2])
        filas, errores = inv._revisar_en_paralelo(
            lambda a: inv.ordenar_navegacion(client, a, simular=False),
            [aula(1), aula(2), aula(3)])
        self.assertEqual(errores, [])
        por_curso = {f["curso_id"]: f["resultado"] for f in filas}
        self.assertEqual(por_curso[1], inv.RESULTADO_CAMBIADA)
        self.assertEqual(por_curso[2], inv.RESULTADO_ERROR)
        self.assertEqual(por_curso[3], inv.RESULTADO_CAMBIADA)


class TestResumenOrden(unittest.TestCase):
    def test_cuenta_aulas_y_movimientos(self):
        filas = [
            inv._fila_orden(aula(1), inv.RESULTADO_CAMBIADA, movimientos=4),
            inv._fila_orden(aula(2), inv.RESULTADO_CAMBIADA, movimientos=2),
            inv._fila_orden(aula(3), inv.RESULTADO_YA_ORDENADA),
        ]
        resumen = {f["indicador"]: f["valor"]
                   for f in inv._resumen_orden(filas, simular=False, errores=0)}
        self.assertEqual(resumen["Reordenadas"], 2)
        self.assertEqual(resumen["Ya estaban en ese orden"], 1)
        self.assertEqual(resumen["Movimientos (PUT) en total"], 6)


if __name__ == "__main__":
    unittest.main()

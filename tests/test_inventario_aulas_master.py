"""Pruebas del inventario de Aulas Máster.

Lo que se prueba es la clasificación por ID SIS y el armado de los informes,
que es donde se decide qué entra y qué queda fuera. La descarga no se prueba
contra Canvas: se le pasan cursos ya en forma de diccionario, igual que los
devuelve la API.
"""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

import pandas as pd

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "02_courses" / "03_aulas_master" / "inventario_aulas_master.py"
_spec = importlib.util.spec_from_file_location("inventario_aulas_master", SCRIPT)
inv = importlib.util.module_from_spec(_spec)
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


if __name__ == "__main__":
    unittest.main()

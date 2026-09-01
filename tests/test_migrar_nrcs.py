"""Pruebas de contents_migration.py: qué se borra, qué se preserva y qué no
se toca nunca.

Este script borra contenido en cursos de producción sin deshacer, así que lo
que se protege aquí es justamente lo que un Excel posterior ya no permitiría
arreglar:

- Que borrar "tareas" NO se lleve por delante los quizzes ni los foros
  calificados cuando esas categorías no se eligieron (sus assignments son la
  puerta trasera por la que se perderían).
- Que los anuncios del docente y las carpetas de sistema queden siempre fuera.
- Que un NRC con entregas de estudiantes se bloquee entero.
- Que el snapshot de fechas cubra solo lo que se va a recopiar, y separe los
  quizzes de las tareas (se restauran por endpoints distintos).

El script se carga por ruta y no por nombre de módulo: vive fuera de un
paquete importable, y así el test sigue al archivo si vuelve a renombrarse.
"""

import importlib.util
import os
import unittest
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "02_courses" / "03_aulas_master" / "contents_migration.py"


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("contents_migration", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


mg = cargar_script()

TODAS = [c.property for c in mg.CATALOGO]


# ── Dobles de prueba ─────────────────────────────────────────────────────

def tarea(id, nombre, entregada=False, tipo="online_upload", quiz_id=None):
    return {"id": id, "name": nombre, "submission_types": [tipo],
            "has_submitted_submissions": entregada, "quiz_id": quiz_id}


def quiz(id, titulo, **fechas):
    return {"id": id, "title": titulo, **fechas}


def carpeta(id, nombre):
    return {"id": id, "name": nombre, "full_name": f"course files/{nombre}",
            "files_count": 3, "folders_count": 1, "parent_folder_id": 1}


class ClienteFalso:
    """Cliente que responde con listas fijas por endpoint y anota lo que se
    le pidió borrar. No hace red."""

    def __init__(self, por_endpoint=None):
        self.por_endpoint = por_endpoint or {}
        self.borrados = []
        self.puestos = []

    def paginate(self, endpoint, params=None, operation="", strict=True):
        sufijo = endpoint.split("/", 2)[-1] if endpoint.count("/") > 1 else endpoint
        for clave, items in self.por_endpoint.items():
            if sufijo == clave or endpoint.endswith("/" + clave):
                # only_announcements se sirve desde su propia clave.
                if clave == "discussion_topics" and (params or {}).get("only_announcements"):
                    return iter(self.por_endpoint.get("announcements", []))
                return iter(items)
        return iter(())

    def delete(self, endpoint, params=None, operation=""):
        self.borrados.append((endpoint, params))
        return {"success": True}

    def put(self, endpoint, data=None, operation=""):
        self.puestos.append((endpoint, data))
        return {"id": 1}

    def get(self, endpoint, params=None, operation=""):
        return None


def cliente_con(**kwargs):
    return ClienteFalso(kwargs)


def plan_de(cliente, propiedades):
    curso = {"id": 999, "sis_course_id": "MYE-42734-202660-B1-10829"}
    return mg.planificar(cliente, mg.PeriodoSeleccionado(term_id="1327", etiqueta="202660-B1"),
                         curso, propiedades)


# ── Lo que nunca se toca ─────────────────────────────────────────────────

class TestAnunciosYCarpetasProtegidos(unittest.TestCase):

    def test_los_anuncios_nunca_entran_en_el_borrado(self):
        cliente = cliente_con(
            discussion_topics=[{"id": 1, "title": "Foro general", "is_announcement": False}],
            announcements=[{"id": 2, "title": "Bienvenida", "is_announcement": True}],
        )
        plan = plan_de(cliente, TODAS)
        foros = plan.a_borrar.get("copy[all_discussion_topics]", [])
        self.assertEqual([f["title"] for f in foros], ["Foro general"])

    def test_un_anuncio_colado_en_el_listado_se_filtra_igual(self):
        """Segunda cerradura: aunque Canvas devolviera el anuncio en el
        listado de foros, el filtro por is_announcement lo deja fuera."""
        cliente = cliente_con(discussion_topics=[
            {"id": 1, "title": "Foro general", "is_announcement": False},
            {"id": 2, "title": "Aviso del docente", "is_announcement": True},
        ])
        plan = plan_de(cliente, TODAS)
        foros = plan.a_borrar.get("copy[all_discussion_topics]", [])
        self.assertEqual([f["title"] for f in foros], ["Foro general"])

    def test_las_carpetas_de_sistema_no_se_borran(self):
        cliente = cliente_con(folders=[
            {"id": 1, "name": "course files", "parent_folder_id": None, "files_count": 0},
            carpeta(2, "ES0"),
            carpeta(3, "Uploaded Media"),
            carpeta(4, "unfiled"),
        ])
        plan = plan_de(cliente, TODAS)
        carpetas = plan.a_borrar.get("copy[all_attachments]", [])
        self.assertEqual([c["name"] for c in carpetas], ["ES0"])

    def test_solo_se_borran_carpetas_de_primer_nivel(self):
        """Una subcarpeta no va en la lista: su padre se borra con force=true
        y se la lleva. Incluirla sería borrarla dos veces."""
        cliente = cliente_con(folders=[
            {"id": 1, "name": "course files", "parent_folder_id": None, "files_count": 0},
            carpeta(2, "ES0"),
            {"id": 5, "name": "assets", "full_name": "course files/ES0/assets",
             "files_count": 9, "parent_folder_id": 2},
        ])
        plan = plan_de(cliente, TODAS)
        carpetas = plan.a_borrar.get("copy[all_attachments]", [])
        self.assertEqual([c["id"] for c in carpetas], [2])


# ── La puerta trasera de los assignments ─────────────────────────────────

class TestTareasDeQuizzesYForos(unittest.TestCase):
    """Un quiz y un foro calificado tienen cada uno su assignment. Borrar
    'todas las tareas' sin haber elegido esas categorías se los llevaría."""

    def cliente(self):
        return cliente_con(assignments=[
            tarea(1, "Entrega previa 1"),
            tarea(2, "Parcial", tipo="online_quiz", quiz_id=77),
            tarea(3, "Foro calificado", tipo="discussion_topic"),
        ])

    def test_solo_tareas_no_toca_las_de_quiz_ni_foro(self):
        plan = plan_de(self.cliente(), ["copy[all_assignments]"])
        nombres = [a["name"] for a in plan.a_borrar["copy[all_assignments]"]]
        self.assertEqual(nombres, ["Entrega previa 1"])

    def test_con_evaluaciones_elegidas_si_entra_la_tarea_del_quiz(self):
        plan = plan_de(self.cliente(), ["copy[all_assignments]", "copy[all_quizzes]"])
        nombres = [a["name"] for a in plan.a_borrar["copy[all_assignments]"]]
        self.assertIn("Parcial", nombres)
        self.assertNotIn("Foro calificado", nombres)

    def test_eligiendo_todo_entran_las_tres(self):
        plan = plan_de(self.cliente(), TODAS)
        nombres = [a["name"] for a in plan.a_borrar["copy[all_assignments]"]]
        self.assertEqual(len(nombres), 3)

    def test_el_orden_de_borrado_pone_quizzes_antes_que_tareas(self):
        """Borrar un quiz se lleva su assignment; al revés dejaría huérfano el
        quiz. El orden es parte del contrato, no una casualidad."""
        orden = list(mg.ORDEN_BORRADO)
        self.assertLess(orden.index("copy[all_quizzes]"),
                        orden.index("copy[all_assignments]"))
        self.assertLess(orden.index("copy[all_discussion_topics]"),
                        orden.index("copy[all_assignments]"))


# ── La guarda de entregas ────────────────────────────────────────────────

class TestGuardaDeEntregas(unittest.TestCase):

    def test_una_tarea_entregada_bloquea_el_nrc_entero(self):
        cliente = cliente_con(assignments=[
            tarea(1, "Entrega previa 1"),
            tarea(2, "Entrega final", entregada=True),
        ])
        plan = plan_de(cliente, TODAS)
        self.assertIsNotNone(plan.bloqueado)
        self.assertIn("Entrega final", plan.bloqueado)

    def test_sin_entregas_no_se_bloquea(self):
        cliente = cliente_con(assignments=[tarea(1, "Entrega previa 1")])
        self.assertIsNone(plan_de(cliente, TODAS).bloqueado)

    def test_migrar_solo_paginas_no_mira_las_entregas(self):
        """Las páginas no tienen entregas: una tarea entregada no debe impedir
        que se actualicen los contenidos que nadie ha respondido."""
        cliente = cliente_con(
            assignments=[tarea(1, "Entrega final", entregada=True)],
            pages=[{"id": 9, "url": "escenario-1", "title": "Escenario 1"}],
        )
        plan = plan_de(cliente, ["copy[all_wiki_pages]"])
        self.assertIsNone(plan.bloqueado)
        self.assertEqual(len(plan.a_borrar["copy[all_wiki_pages]"]), 1)

    def test_un_nrc_bloqueado_no_recibe_ninguna_escritura(self):
        cliente = cliente_con(assignments=[tarea(1, "Entrega final", entregada=True)])
        plan = plan_de(cliente, TODAS)
        resultado = mg.procesar_nrc(cliente, None, None, plan, TODAS, dry_run=False)
        self.assertEqual(resultado.estado, "bloqueado")
        self.assertEqual(cliente.borrados, [])
        self.assertEqual(cliente.puestos, [])


# ── Snapshot de fechas ───────────────────────────────────────────────────

class TestSnapshotDeFechas(unittest.TestCase):

    def cliente(self):
        return cliente_con(
            assignments=[
                tarea(1, "Entrega previa 1"),
                tarea(2, "Parcial", tipo="online_quiz", quiz_id=77),
            ],
            quizzes=[quiz(77, "Parcial", due_at="2026-09-23T04:55:59Z")],
        )

    def _fechas(self, propiedades):
        inv = mg.inventariar(self.cliente(), 999, "NRC")
        # Las fechas de las tareas se ponen aquí para no ensuciar el doble.
        for a in inv.objetos["copy[all_assignments]"]:
            a["due_at"] = "2026-09-16T04:55:59Z"
        return mg._snapshot_fechas(inv, set(propiedades))

    def test_la_tarea_de_un_quiz_se_guarda_como_quiz_y_no_dos_veces(self):
        filas = self._fechas(TODAS)
        self.assertEqual(sorted((f["tipo"], f["nombre"]) for f in filas),
                         [("assignment", "Entrega previa 1"), ("quiz", "Parcial")])

    def test_solo_se_guardan_las_categorias_que_se_van_a_recopiar(self):
        filas = self._fechas(["copy[all_assignments]"])
        self.assertEqual([f["tipo"] for f in filas], ["assignment"])

    def test_una_actividad_sin_ninguna_fecha_no_entra(self):
        inv = mg.inventariar(self.cliente(), 999, "NRC")
        filas = mg._snapshot_fechas(inv, {"copy[all_assignments]"})
        self.assertEqual(filas, [])


class TestRestaurarFechas(unittest.TestCase):

    def test_cada_tipo_va_por_su_endpoint(self):
        cliente = cliente_con(
            assignments=[tarea(10, "Entrega previa 1")],
            quizzes=[quiz(20, "Parcial")],
        )
        fechas = [
            {"tipo": "assignment", "nombre": "Entrega previa 1", "clave": "entrega previa 1",
             "unlock_at": "A", "due_at": "B", "lock_at": "C"},
            {"tipo": "quiz", "nombre": "Parcial", "clave": "parcial",
             "unlock_at": "D", "due_at": "E", "lock_at": "F"},
        ]
        resultados = mg.restaurar_fechas(cliente, 999, fechas)

        self.assertTrue(all(r["restaurada"] for r in resultados))
        endpoints = [e for e, _ in cliente.puestos]
        self.assertIn("courses/999/assignments/10", endpoints)
        self.assertIn("courses/999/quizzes/20", endpoints)
        datos_quiz = dict(cliente.puestos)["courses/999/quizzes/20"]
        self.assertEqual(datos_quiz["quiz[due_at]"], "E")

    def test_el_emparejamiento_ignora_mayusculas_y_espacios(self):
        cliente = cliente_con(assignments=[tarea(10, "  ENTREGA Previa 1 ")])
        resultados = mg.restaurar_fechas(cliente, 999, [
            {"tipo": "assignment", "nombre": "Entrega previa 1", "clave": "entrega previa 1",
             "unlock_at": None, "due_at": "B", "lock_at": None}])
        self.assertTrue(resultados[0]["restaurada"])

    def test_una_actividad_que_ya_no_existe_se_reporta_sin_fallar(self):
        cliente = cliente_con(assignments=[])
        resultados = mg.restaurar_fechas(cliente, 999, [
            {"tipo": "assignment", "nombre": "Renombrada", "clave": "renombrada",
             "unlock_at": None, "due_at": "B", "lock_at": None}])
        self.assertFalse(resultados[0]["restaurada"])
        self.assertIn("no existe", resultados[0]["detalle"])
        self.assertEqual(cliente.puestos, [])


# ── Selección de categorías ──────────────────────────────────────────────

class TestAlcanceDelInventario(unittest.TestCase):
    """Listar las carpetas de un curso de esta materia cuesta minutos. Al
    planificar solo se pide lo que hace falta."""

    class ClienteQueAnota(ClienteFalso):
        def __init__(self, por_endpoint=None):
            super().__init__(por_endpoint)
            self.pedidos = []

        def paginate(self, endpoint, params=None, operation="", strict=True):
            self.pedidos.append(endpoint.split("/")[-1])
            return super().paginate(endpoint, params, operation, strict)

    def test_migrar_paginas_no_lista_las_carpetas(self):
        cliente = self.ClienteQueAnota({"pages": [{"id": 1, "url": "e1", "title": "E1"}]})
        plan_de(cliente, ["copy[all_wiki_pages]"])
        self.assertIn("pages", cliente.pedidos)
        self.assertNotIn("folders", cliente.pedidos)
        self.assertNotIn("quizzes", cliente.pedidos)

    def test_migrar_archivos_si_lista_las_carpetas(self):
        cliente = self.ClienteQueAnota({"folders": []})
        plan_de(cliente, ["copy[all_attachments]"])
        self.assertIn("folders", cliente.pedidos)

    def test_migrar_evaluaciones_lista_tareas_para_la_guarda(self):
        """La guarda de entregas se evalúa sobre los assignments, así que hay
        que pedirlos aunque solo se migren evaluaciones."""
        cliente = self.ClienteQueAnota({"quizzes": [], "assignments": []})
        plan_de(cliente, ["copy[all_quizzes]"])
        self.assertIn("assignments", cliente.pedidos)

    def test_el_diagnostico_lo_inventaria_todo(self):
        cliente = self.ClienteQueAnota()
        mg.inventariar(cliente, 999, "NRC")
        for endpoint in ("assignments", "quizzes", "pages", "folders", "modules"):
            self.assertIn(endpoint, cliente.pedidos)

    def test_las_carpetas_se_piden_en_paginas_pequenas(self):
        """El endpoint es lento y lo que vence el timeout es la página grande."""
        capturado = {}

        class Cliente(ClienteFalso):
            def paginate(self, endpoint, params=None, operation="", strict=True):
                if endpoint.endswith("/folders"):
                    capturado.update(params or {})
                return iter(())

        mg.inventariar(Cliente(), 999, "NRC", solo={"copy[all_attachments]"})
        self.assertEqual(capturado.get("per_page"), mg.PER_PAGE_CARPETAS)


class TestEsperaDeMigracion(unittest.TestCase):
    """Medido en producción: una copia que borra y recopia 1.622 archivos tarda
    28,6 min. Un tope corto la da por fallida aunque el servidor la termine, y
    de paso se salta la restauración de fechas."""

    class ClienteConEstados(ClienteFalso):
        def __init__(self, estados):
            super().__init__({})
            self.estados = list(estados)
            self.consultas = 0

        def get(self, endpoint, params=None, operation=""):
            self.consultas += 1
            return {"workflow_state": self.estados.pop(0) if self.estados else "running"}

    def test_el_tope_cubre_una_migracion_real_medida(self):
        self.assertGreaterEqual(mg.MAX_ESPERA, 29 * 60)

    def setUp(self):
        # Sin esto el sondeo duerme de verdad y la suite tarda 15s por test.
        self._intervalo = mg.INTERVALO_SONDEO
        mg.INTERVALO_SONDEO = 0

    def tearDown(self):
        mg.INTERVALO_SONDEO = self._intervalo

    def test_devuelve_completed_y_el_tiempo_esperado(self):
        cliente = self.ClienteConEstados(["running", "completed"])
        estado, _, minutos = mg.esperar_migracion(cliente, 999, 1)
        self.assertEqual(estado, "completed")
        self.assertEqual(cliente.consultas, 2)
        self.assertGreaterEqual(minutos, 0)

    def test_una_migracion_fallida_no_se_confunde_con_una_lenta(self):
        cliente = self.ClienteConEstados(["failed"])
        estado, _, _ = mg.esperar_migracion(cliente, 999, 1)
        self.assertEqual(estado, "failed")

    def test_al_agotarse_el_tope_devuelve_timeout(self):
        cliente = self.ClienteConEstados([])
        original = mg.MAX_ESPERA
        try:
            mg.MAX_ESPERA = 0
            estado, _, _ = mg.esperar_migracion(cliente, 999, 1)
        finally:
            mg.MAX_ESPERA = original
        self.assertEqual(estado, "timeout")


class TestCatalogo(unittest.TestCase):

    def test_las_categorias_no_borrables_nunca_generan_borrado(self):
        """Configuraciones, syllabus y bancos de preguntas se copian encima o
        no tienen API de borrado: no deben aparecer en el orden de borrado."""
        no_borrables = {c.property for c in mg.CATALOGO if not c.borrable}
        self.assertTrue(no_borrables)
        self.assertFalse(no_borrables & set(mg.ORDEN_BORRADO))

    def test_todo_lo_borrable_esta_en_el_orden_de_borrado(self):
        borrables = {c.property for c in mg.CATALOGO if c.borrable}
        self.assertEqual(borrables, set(mg.ORDEN_BORRADO))

    def test_elegir_todo_equivale_al_catalogo_completo(self):
        self.assertTrue(mg._todas_las_categorias(TODAS))
        self.assertFalse(mg._todas_las_categorias(TODAS[:-1]))


class TestBorrado(unittest.TestCase):
    """Qué URL recibe cada DELETE. Es la llamada que no tiene deshacer, y un
    endpoint mal armado borraría otra cosa o fallaría en silencio."""

    def test_cada_categoria_usa_su_endpoint(self):
        cliente = ClienteFalso()
        casos = [
            ("copy[all_quizzes]", [{"id": 20, "title": "Parcial"}],
             "courses/999/quizzes/20"),
            ("copy[all_discussion_topics]", [{"id": 30, "title": "Foro"}],
             "courses/999/discussion_topics/30"),
            ("copy[all_assignments]", [{"id": 10, "name": "Entrega"}],
             "courses/999/assignments/10"),
            ("copy[all_context_modules]", [{"id": 40, "name": "Módulo"}],
             "courses/999/modules/40"),
            ("copy[all_wiki_pages]", [{"id": 50, "url": "escenario-1", "title": "E1"}],
             "courses/999/pages/escenario-1"),
        ]
        for propiedad, objetos, esperado in casos:
            with self.subTest(propiedad=propiedad):
                cliente.borrados.clear()
                resultados = mg.borrar_categoria(cliente, 999, propiedad, objetos)
                self.assertEqual([e for e, _ in cliente.borrados], [esperado])
                self.assertTrue(resultados[0]["borrado"])

    def test_a_la_pagina_de_inicio_se_le_quita_la_portada_antes_de_borrarla(self):
        """Canvas devuelve 400 al borrar la página de inicio ('La página de
        información no se puede eliminar'). Sin quitarle antes esa condición,
        la portada del periodo pasado sobrevive a la migración."""
        cliente = ClienteFalso()
        mg.borrar_categoria(cliente, 999, "copy[all_wiki_pages]",
                            [{"id": 50, "url": "inicio", "title": "Inicio",
                              "front_page": True}])
        self.assertEqual(cliente.puestos,
                         [("courses/999/pages/inicio", {"wiki_page[front_page]": "false"})])
        self.assertEqual([e for e, _ in cliente.borrados], ["courses/999/pages/inicio"])

    def test_una_pagina_normal_se_borra_sin_pasos_previos(self):
        cliente = ClienteFalso()
        mg.borrar_categoria(cliente, 999, "copy[all_wiki_pages]",
                            [{"id": 51, "url": "escenario-1", "title": "E1",
                              "front_page": False}])
        self.assertEqual(cliente.puestos, [])

    def test_las_paginas_se_borran_por_url_y_no_por_id(self):
        """El endpoint de páginas es courses/:id/pages/:url. Usar el id
        numérico daría 404 y la página vieja seguiría ahí tras la copia."""
        cliente = ClienteFalso()
        mg.borrar_categoria(cliente, 999, "copy[all_wiki_pages]",
                            [{"id": 50, "url": "escenario-1", "title": "E1"}])
        self.assertEqual(cliente.borrados[0][0], "courses/999/pages/escenario-1")

    def test_las_carpetas_se_borran_con_force_para_arrastrar_su_contenido(self):
        cliente = ClienteFalso()
        mg.borrar_categoria(cliente, 999, "copy[all_attachments]",
                            [carpeta(2, "ES0")])
        endpoint, params = cliente.borrados[0]
        self.assertEqual(endpoint, "folders/2")
        self.assertEqual(params, {"force": "true"})

    def test_solo_se_borran_los_grupos_de_tarea_vacios(self):
        cliente = cliente_con(assignment_groups=[
            {"id": 1, "name": "Tareas", "assignments": []},
            {"id": 2, "name": "Herramientas profesor",
             "assignments": [{"id": 9, "name": "Sigue viva"}]},
        ])
        resultados = mg.borrar_grupos_vacios(cliente, 999)
        self.assertEqual([e for e, _ in cliente.borrados],
                         ["courses/999/assignment_groups/1"])
        self.assertEqual([r["objeto"] for r in resultados], ["Tareas"])


class TestCodigoDeMateria(unittest.TestCase):

    def test_del_sis_de_un_aula_master(self):
        self.assertEqual(
            mg.PATRON_CODIGO_MATERIA.match("MYE-42734-000000").group("codigo"), "MYE-42734")

    def test_del_sis_de_un_nrc(self):
        self.assertEqual(
            mg.PATRON_CODIGO_MATERIA.match("MYE-42734-202660-B1-10829").group("codigo"),
            "MYE-42734")

    def test_un_sis_sin_formato_no_coincide(self):
        self.assertIsNone(mg.PATRON_CODIGO_MATERIA.match("curso-de-pruebas"))


if __name__ == "__main__":
    unittest.main()

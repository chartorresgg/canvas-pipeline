"""Pruebas de 00_subgrupos.py: reparto de estudiantes, distribución de nuevos,
filtrado de cursos por código SIS y diario de matrículas.

Lo que se protege aquí es lo que no se puede comprobar mirando el Excel
después: que el reparto respete el mínimo de 3 sin casos especiales, que la
distribución de nuevos rellene antes de crear, que el filtro por código no
arrastre cursos vecinos ni aulas máster, y que la desmatriculación jamás
toque una matrícula que el script no creó.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "03_users" / "04_subgrupos" / "00_subgrupos.py"


def cargar_script():
    spec = importlib.util.spec_from_file_location("subgrupos", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


sg = cargar_script()


def curso(sis, course_id=1, nombre="Curso"):
    return {"id": course_id, "sis_course_id": sis, "name": nombre}


def estudiantes(n, desde=1):
    return [{"id": i, "name": f"Estudiante {i}", "sis_user_id": str(1000 + i)}
            for i in range(desde, desde + n)]


class TestRepartir(unittest.TestCase):
    """El reparto inicial: techo(N/5) subgrupos lo más parejos posible."""

    def test_casos_de_la_especificacion(self):
        self.assertEqual(sg.repartir(13), [5, 4, 4])
        self.assertEqual(sg.repartir(7), [4, 3])
        self.assertEqual(sg.repartir(11), [4, 4, 3])
        self.assertEqual(sg.repartir(17), [5, 4, 4, 4])
        self.assertEqual(sg.repartir(23), [5, 5, 5, 4, 4])

    def test_multiplos_exactos_llenan_todos_los_subgrupos(self):
        self.assertEqual(sg.repartir(5), [5])
        self.assertEqual(sg.repartir(10), [5, 5])
        self.assertEqual(sg.repartir(60), [5] * 12)

    def test_nunca_baja_del_minimo_a_partir_de_seis(self):
        # La propiedad que hace innecesario un caso especial para el mínimo:
        # si fallara, un reparto "codicioso" estaría dejando grupos de 1 o 2.
        for n in range(6, 501):
            with self.subTest(n=n):
                tamanos = sg.repartir(n)
                self.assertGreaterEqual(min(tamanos), sg.TAMANO_MINIMO)
                self.assertLessEqual(max(tamanos), sg.TAMANO_MAXIMO)
                self.assertEqual(sum(tamanos), n)

    def test_diferencia_maxima_de_uno_entre_subgrupos(self):
        for n in range(1, 501):
            tamanos = sg.repartir(n)
            self.assertLessEqual(max(tamanos) - min(tamanos), 1, f"n={n}")

    def test_cursos_diminutos_reciben_un_solo_subgrupo(self):
        # Acordado: con 1 o 2 estudiantes se crea igual su SUBGRUPOS 1.
        self.assertEqual(sg.repartir(1), [1])
        self.assertEqual(sg.repartir(2), [2])

    def test_sin_estudiantes_no_hay_subgrupos(self):
        self.assertEqual(sg.repartir(0), [])
        self.assertEqual(sg.repartir(-3), [])


class TestPlanificarDistribucion(unittest.TestCase):
    """La fase 2: rellenar vacantes, luego crear, y el tope duro de 6."""

    def test_solo_rellena_vacantes_si_alcanzan(self):
        plan = sg.planificar_distribucion([3, 3], 4)
        self.assertEqual(plan.anadidos, [2, 2])
        self.assertEqual(plan.nuevos, [])

    def test_reparte_las_vacantes_del_mas_pequeno_hacia_arriba(self):
        # Con [5,3] y 1 nuevo, el único con vacante es el segundo.
        plan = sg.planificar_distribucion([5, 3], 1)
        self.assertEqual(plan.anadidos, [0, 1])

    def test_un_estudiante_suelto_llega_a_seis_si_todos_estan_llenos(self):
        plan = sg.planificar_distribucion([5, 5], 1)
        self.assertEqual(sum(plan.anadidos), 1)
        self.assertEqual(plan.nuevos, [])
        self.assertEqual(max(t + a for t, a in zip([5, 5], plan.anadidos)), sg.TAMANO_TOPE)

    def test_dos_sueltos_van_a_subgrupos_distintos(self):
        plan = sg.planificar_distribucion([5, 5], 2)
        self.assertEqual(plan.anadidos, [1, 1])
        self.assertEqual(plan.nuevos, [])

    def test_caso_mixto_rellena_y_luego_sube_a_seis(self):
        # [5,3] + 4: el de 3 sube a 5 y los dos restantes dejan ambos en 6.
        plan = sg.planificar_distribucion([5, 3], 4)
        finales = [t + a for t, a in zip([5, 3], plan.anadidos)]
        self.assertEqual(finales, [6, 6])
        self.assertEqual(plan.nuevos, [])

    def test_tres_o_mas_sobrantes_abren_subgrupos_nuevos(self):
        plan = sg.planificar_distribucion([5, 5, 5], 7)
        self.assertEqual(plan.anadidos, [0, 0, 0])
        self.assertEqual(plan.nuevos, [4, 3])

    def test_rellena_antes_de_crear(self):
        # [3] + 8: el existente sube a 5 y los 6 restantes forman 3 y 3.
        plan = sg.planificar_distribucion([3], 8)
        self.assertEqual(plan.anadidos, [2])
        self.assertEqual(plan.nuevos, [3, 3])

    def test_tope_duro_de_seis_nunca_se_supera(self):
        for tamanos in ([5, 5], [6, 6], [3, 4, 5], [5], [6]):
            for nuevos in range(1, 30):
                plan = sg.planificar_distribucion(tamanos, nuevos)
                finales = [t + a for t, a in zip(tamanos, plan.anadidos)]
                self.assertLessEqual(max(finales, default=0), sg.TAMANO_TOPE,
                                      f"{tamanos} + {nuevos}")

    def test_todo_el_mundo_queda_ubicado(self):
        for tamanos in ([], [3], [5, 5], [6, 6], [4, 5, 3]):
            for nuevos in range(1, 40):
                plan = sg.planificar_distribucion(tamanos, nuevos)
                self.assertEqual(plan.total, nuevos, f"{tamanos} + {nuevos}")

    def test_grupo_bajo_minimo_solo_cuando_todo_esta_en_el_tope(self):
        plan = sg.planificar_distribucion([6, 6], 2)
        self.assertEqual(plan.anadidos, [0, 0])
        self.assertEqual(plan.nuevos, [2])
        self.assertIn("por debajo del mínimo", plan.excepcion)

    def test_creacion_inicial_no_se_reporta_como_excepcion(self):
        # Sin subgrupos previos, 2 estudiantes son la creación normal de un
        # curso diminuto, no una anomalía que revisar a mano.
        plan = sg.planificar_distribucion([], 2)
        self.assertEqual(plan.nuevos, [2])
        self.assertEqual(plan.excepcion, "")

    def test_sin_nuevos_no_hace_nada(self):
        plan = sg.planificar_distribucion([3, 4], 0)
        self.assertEqual(plan.anadidos, [0, 0])
        self.assertEqual(plan.nuevos, [])


class TestNumeracion(unittest.TestCase):
    def test_continua_desde_el_maximo_existente(self):
        self.assertEqual(sg.siguiente_numero(["SUBGRUPOS 1", "SUBGRUPOS 2"]), 3)

    def test_no_reutiliza_numeros_de_subgrupos_borrados(self):
        # Si se borró el 2, el siguiente es el 4 y no el 3: reutilizar dejaría
        # dos subgrupos distintos con el mismo nombre.
        self.assertEqual(sg.siguiente_numero(["SUBGRUPOS 1", "SUBGRUPOS 3"]), 4)

    def test_ignora_grupos_con_otro_nombre(self):
        self.assertEqual(sg.siguiente_numero(["Equipo A", "Project Groups"]), 1)
        self.assertEqual(sg.siguiente_numero([]), 1)

    def test_tolera_espacios_y_mayusculas(self):
        self.assertEqual(sg.siguiente_numero(["  subgrupos 7  "]), 8)

    def test_numero_de_grupo(self):
        self.assertEqual(sg.numero_de_grupo("SUBGRUPOS 12"), 12)
        self.assertIsNone(sg.numero_de_grupo("SUBGRUPOS"))
        self.assertIsNone(sg.numero_de_grupo("SUBGRUPOS 1 bis"))


class TestAcotarCursos(unittest.TestCase):
    """La selección fina de cursos: la red de seguridad antes de escribir."""

    def setUp(self):
        self.p1 = sg.PeriodoSeleccionado(term_id="1327", etiqueta="202660-B1")
        self.p2 = sg.PeriodoSeleccionado(term_id="1341", etiqueta="202680-FD2")
        self.plano = [
            (self.p1, {"id": 97270, "sis_course_id": "MYE-41220-202660-B1-10810"}),
            (self.p1, {"id": 101965, "sis_course_id": "MYE-41229-202660-B1-14930"}),
            (self.p2, {"id": 101996, "sis_course_id": "ECA-51094-202680-FD2-10873"}),
        ]

    def test_empareja_por_numero_de_lista(self):
        elegidos, faltan = sg._emparejar_cursos(self.plano, ["2"])
        self.assertEqual([c["id"] for _, c in elegidos], [101965])
        self.assertEqual(faltan, [])

    def test_empareja_por_id_de_canvas(self):
        elegidos, _ = sg._emparejar_cursos(self.plano, ["101996"])
        self.assertEqual([c["id"] for _, c in elegidos], [101996])

    def test_empareja_por_nrc(self):
        elegidos, _ = sg._emparejar_cursos(self.plano, ["14930"])
        self.assertEqual([c["id"] for _, c in elegidos], [101965])

    def test_reporta_lo_que_no_encuentra_sin_elegir_de_mas(self):
        elegidos, faltan = sg._emparejar_cursos(self.plano, ["97270", "99999"])
        self.assertEqual(faltan, ["99999"])
        self.assertEqual([c["id"] for _, c in elegidos], [97270])

    def test_no_repite_un_curso_pedido_dos_veces(self):
        # El mismo curso por su numero de lista y por su NRC: una sola vez.
        elegidos, _ = sg._emparejar_cursos(self.plano, ["1", "10810"])
        self.assertEqual([c["id"] for _, c in elegidos], [97270])

    def test_reagrupa_respetando_el_periodo_de_cada_curso(self):
        elegidos, _ = sg._emparejar_cursos(self.plano, ["101996", "97270"])
        seleccion = sg._reagrupar(elegidos)
        self.assertEqual([(p.term_id, [c["id"] for c in cs]) for p, cs in seleccion],
                         [("1341", [101996]), ("1327", [97270])])

    def test_nrc_de_ignora_los_sis_que_no_son_de_un_curso(self):
        self.assertEqual(sg.nrc_de({"sis_course_id": "MYE-41220-202660-B1-10810"}), "10810")
        self.assertEqual(sg.nrc_de({"sis_course_id": "AULA-MASTER-MYE-41220"}), "")
        self.assertEqual(sg.nrc_de({}), "")


class TestFiltradoDeCursos(unittest.TestCase):
    """El filtro por código: prefijo completo, nunca subcadena."""

    def test_selecciona_todos_los_nrc_de_la_asignatura(self):
        cursos = [
            curso("IPA-51176-202680-PL2-10092", 1),
            curso("IPA-51176-202680-T2-10719", 2),
            curso("DRE-41527-202660-B1-10391", 3),
        ]
        elegidos = sg.filtrar_cursos(cursos, [sg.Asignatura("IPA-51176", "")])
        self.assertEqual([c["id"] for c in elegidos], [1, 2])

    def test_no_arrastra_codigos_que_comparten_prefijo(self):
        # Con una búsqueda por subcadena, IPA-5117 se llevaría los tres.
        cursos = [
            curso("IPA-5117-202680-PL2-10001", 1),
            curso("IPA-51176-202680-PL2-10002", 2),
            curso("IPA-51170-202680-PL2-10003", 3),
        ]
        elegidos = sg.filtrar_cursos(cursos, [sg.Asignatura("IPA-5117", "")])
        self.assertEqual([c["id"] for c in elegidos], [1])

    def test_excluye_aulas_master(self):
        # IPA-51176-000000 no tiene NRC: es un aula máster sin estudiantes.
        cursos = [curso("IPA-51176-000000", 1), curso("IPA-51176-202680-PL2-10092", 2)]
        elegidos = sg.filtrar_cursos(cursos, [sg.Asignatura("IPA-51176", "")])
        self.assertEqual([c["id"] for c in elegidos], [2])

    def test_excluye_cursos_sin_sis(self):
        cursos = [{"id": 1, "name": "Sandbox"}, {"id": 2, "sis_course_id": None}]
        self.assertEqual(sg.filtrar_cursos(cursos, [sg.Asignatura("IPA-51176", "")]), [])

    def test_el_programa_es_parte_del_codigo(self):
        # 51176 existe como IPA-51176; un ECA-51176 no debe engancharlo.
        cursos = [curso("IPA-51176-202680-PL2-10092", 1)]
        self.assertEqual(sg.filtrar_cursos(cursos, [sg.Asignatura("ECA-51176", "")]), [])


class TestMezclaReproducible(unittest.TestCase):
    def test_la_misma_semilla_da_el_mismo_reparto(self):
        alumnos = estudiantes(30)
        self.assertEqual([e["id"] for e in sg.mezclar(alumnos, 96855)],
                          [e["id"] for e in sg.mezclar(alumnos, 96855)])

    def test_el_orden_de_llegada_no_altera_el_resultado(self):
        # Canvas no garantiza un orden estable entre llamadas; sin el sorted()
        # previo, la simulación dejaría de predecir la ejecución real.
        alumnos = estudiantes(30)
        self.assertEqual([e["id"] for e in sg.mezclar(alumnos, 96855)],
                          [e["id"] for e in sg.mezclar(list(reversed(alumnos)), 96855)])

    def test_cursos_distintos_reparten_distinto(self):
        alumnos = estudiantes(30)
        self.assertNotEqual([e["id"] for e in sg.mezclar(alumnos, 1)],
                             [e["id"] for e in sg.mezclar(alumnos, 2)])

    def test_no_pierde_ni_duplica_estudiantes(self):
        alumnos = estudiantes(47)
        mezclados = sg.mezclar(alumnos, 123)
        self.assertEqual(sorted(e["id"] for e in mezclados),
                          sorted(e["id"] for e in alumnos))


class TestPlanificarCreacion(unittest.TestCase):
    def _estado(self, n_estudiantes, categoria=None, grupos=None, miembros=None):
        estado = sg.EstadoCurso(
            periodo=MagicMock(etiqueta="202660-B1", term_id="1327"),
            curso=curso("DRE-41527-202660-B1-10391", 96855),
            estudiantes=estudiantes(n_estudiantes),
            categoria=categoria,
        )
        estado.grupos = grupos or []
        estado.miembros = miembros or {}
        return estado

    def test_reparte_a_todos_los_matriculados(self):
        plan = sg.planificar_creacion(self._estado(60))
        self.assertTrue(plan.crear_categoria)
        self.assertEqual(len(plan.grupos_nuevos), 12)
        self.assertEqual(plan.total_estudiantes, 60)
        self.assertEqual([n for n, _ in plan.grupos_nuevos][:2],
                          ["SUBGRUPOS 1", "SUBGRUPOS 2"])

    def test_ningun_estudiante_en_dos_subgrupos(self):
        plan = sg.planificar_creacion(self._estado(47))
        ids = [e["id"] for _, alumnos in plan.grupos_nuevos for e in alumnos]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 47)

    def test_no_duplica_una_pestana_existente(self):
        plan = sg.planificar_creacion(self._estado(30, categoria={"id": 1, "name": "SUBGRUPOS"}))
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("ya tiene la pestaña", plan.omitido)

    def test_curso_sin_estudiantes_se_omite(self):
        plan = sg.planificar_creacion(self._estado(0))
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("no tiene estudiantes", plan.omitido)

    def test_curso_diminuto_se_crea_y_se_marca_como_excepcion(self):
        plan = sg.planificar_creacion(self._estado(2))
        self.assertEqual(len(plan.grupos_nuevos), 1)
        self.assertEqual(plan.total_estudiantes, 2)
        self.assertIn("por debajo del mínimo", plan.excepcion)


class TestPlanificarNuevos(unittest.TestCase):
    def _estado_con_grupos(self, tamanos, nuevos):
        """Curso con subgrupos ya poblados más `nuevos` sin asignar."""
        asignados = estudiantes(sum(tamanos))
        sin_asignar = estudiantes(nuevos, desde=sum(tamanos) + 1)
        grupos, miembros, indice = [], {}, 0
        for numero, tamano in enumerate(tamanos, start=1):
            grupos.append({"id": numero, "name": f"SUBGRUPOS {numero}"})
            miembros[numero] = asignados[indice:indice + tamano]
            indice += tamano
        estado = sg.EstadoCurso(
            periodo=MagicMock(etiqueta="202660-B1", term_id="1327"),
            curso=curso("DRE-41527-202660-B1-10391", 96855),
            estudiantes=asignados + sin_asignar,
            categoria={"id": 500, "name": "SUBGRUPOS"},
        )
        estado.grupos = grupos
        estado.miembros = miembros
        return estado

    def test_no_mueve_a_quien_ya_tiene_subgrupo(self):
        estado = self._estado_con_grupos([5, 3], 4)
        plan = sg.planificar_nuevos(estado)
        movidos = {e["id"] for _, alumnos in plan.adiciones for e in alumnos}
        self.assertTrue(movidos.isdisjoint(estado.asignados))

    def test_solo_reparte_a_los_no_asignados(self):
        plan = sg.planificar_nuevos(self._estado_con_grupos([5, 5, 5], 7))
        self.assertEqual(plan.total_estudiantes, 7)
        self.assertEqual(len(plan.grupos_nuevos), 2)

    def test_numera_los_nuevos_a_partir_de_los_existentes(self):
        plan = sg.planificar_nuevos(self._estado_con_grupos([5, 5, 5], 7))
        self.assertEqual([n for n, _ in plan.grupos_nuevos], ["SUBGRUPOS 4", "SUBGRUPOS 5"])

    def test_sin_estudiantes_nuevos_no_hace_nada(self):
        plan = sg.planificar_nuevos(self._estado_con_grupos([5, 4], 0))
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("sin subgrupo", plan.omitido)

    def test_sin_pestana_manda_a_crearla_primero(self):
        estado = self._estado_con_grupos([5], 3)
        estado.categoria = None
        plan = sg.planificar_nuevos(estado)
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("no tiene la pestaña", plan.omitido)

    def test_el_test_student_no_entra_en_el_reparto(self):
        self.assertFalse(sg._es_estudiante_real(
            {"id": 1, "name": "Test Student",
             "enrollments": [{"type": "StudentViewEnrollment", "enrollment_state": "active"}]}))
        self.assertTrue(sg._es_estudiante_real(
            {"id": 2, "enrollments": [{"type": "StudentEnrollment",
                                        "enrollment_state": "active"}]}))

    def test_los_invited_quedan_fuera(self):
        self.assertFalse(sg._es_estudiante_real(
            {"id": 3, "enrollments": [{"type": "StudentEnrollment",
                                        "enrollment_state": "invited"}]}))


class TestMatriculador(unittest.TestCase):
    """La salvaguarda crítica: no tocar matrículas ajenas al script."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.diario = sg.DiarioMatriculas(Path(self.tmp.name) / "diario.json")
        self.client = MagicMock()

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_matricula_si_el_usuario_ya_estaba_dentro(self):
        self.client.get.return_value = [{"id": 77, "role": "Operador"}]
        matriculador = sg.Matriculador(self.client, 149814, self.diario)
        entrada, motivo = matriculador.entrar(96855)
        self.assertIsNone(entrada)
        self.assertIn("ya estaba matriculado", motivo)
        self.client.post.assert_not_called()

    def test_no_retira_una_matricula_que_no_creo(self):
        # entrada None = el script no matriculó; salir() no debe borrar nada.
        matriculador = sg.Matriculador(self.client, 149814, self.diario)
        self.assertEqual(matriculador.salir(96855, None), "")
        self.client.delete.assert_not_called()

    def test_matricula_con_el_rol_operador_y_sin_notificar(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        matriculador = sg.Matriculador(self.client, 149814, self.diario)
        entrada, _ = matriculador.entrar(96855, "DRE-41527-202660-B1-10391")
        datos = self.client.post.call_args.kwargs["data"]
        self.assertEqual(datos["enrollment[role_id]"], sg.ROLE_OPERADOR_ID)
        self.assertEqual(datos["enrollment[user_id]"], 149814)
        self.assertEqual(datos["enrollment[notify]"], "false")
        self.assertEqual(entrada["enrollment_id"], 999)

    def test_la_simulacion_no_matricula(self):
        self.client.get.return_value = []
        matriculador = sg.Matriculador(self.client, 149814, self.diario, dry_run=True)
        entrada, motivo = matriculador.entrar(96855)
        self.assertIsNone(entrada)
        self.assertIn("simulación", motivo)
        self.client.post.assert_not_called()

    def test_retira_con_task_delete(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        self.client.delete.return_value = {"success": True}
        matriculador = sg.Matriculador(self.client, 149814, self.diario)
        entrada, _ = matriculador.entrar(96855)
        matriculador.salir(96855, entrada)
        self.assertEqual(self.client.delete.call_args.kwargs["params"], {"task": "delete"})
        self.assertEqual(self.diario.pendientes, [])

    def test_una_matricula_que_no_se_pudo_retirar_queda_en_el_diario(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        self.client.delete.return_value = None
        matriculador = sg.Matriculador(self.client, 149814, self.diario)
        entrada, _ = matriculador.entrar(96855)
        aviso = matriculador.salir(96855, entrada)
        self.assertIn("NO se pudo retirar", aviso)
        self.assertEqual(len(self.diario.pendientes), 1)


class TestDiarioMatriculas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "diario.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_anota_antes_de_tener_el_id(self):
        # El orden es lo que hace útil el diario: si el proceso muere entre el
        # POST y la respuesta, la entrada ya está en disco.
        diario = sg.DiarioMatriculas(self.path)
        entrada = diario.anotar(96855, "DRE-41527-202660-B1-10391")
        self.assertIsNone(entrada["enrollment_id"])
        guardado = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(guardado["pendientes"][0]["course_id"], 96855)

    def test_sobrevive_a_un_reinicio(self):
        sg.DiarioMatriculas(self.path).anotar(96855, "SIS")
        self.assertEqual(len(sg.DiarioMatriculas(self.path).pendientes), 1)

    def test_un_diario_corrupto_no_tumba_el_script(self):
        self.path.write_text("{roto", encoding="utf-8")
        self.assertEqual(sg.DiarioMatriculas(self.path).pendientes, [])


class TestCargaDeAsignaturas(unittest.TestCase):
    def _escribir(self, contenido):
        path = Path(self.tmp.name) / "asignaturas.csv"
        path.write_text(contenido, encoding="utf-8")
        return path

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_lee_las_activas_e_ignora_comentarios(self):
        path = self._escribir("# comentario\nCODIGO,NOMBRE,ACTIVO\n"
                              "IPA-51176,MATERIA A,S\nDRE-41527,MATERIA B,N\n")
        asignaturas = sg.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["IPA-51176"])

    def test_normaliza_mayusculas_y_espacios(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\n  ipa-51176 ,Materia,s\n")
        self.assertEqual(sg.cargar_asignaturas(path)[0].codigo, "IPA-51176")

    def test_descarta_codigos_mal_formados_sin_tumbar_el_resto(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\nIPA 51176,Mala,S\nDRE-41527,Buena,S\n")
        self.assertEqual([a.codigo for a in sg.cargar_asignaturas(path)], ["DRE-41527"])

    def test_acepta_punto_y_coma_de_excel_en_espanol(self):
        path = self._escribir("CODIGO;NOMBRE;ACTIVO\n"
                              "ECA-48801;HERRAMIENTAS PARA LA PRODUCTIVIDAD;S\n")
        asignaturas = sg.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["ECA-48801"])
        self.assertEqual(asignaturas[0].nombre, "HERRAMIENTAS PARA LA PRODUCTIVIDAD")

    def test_el_separador_se_decide_ignorando_los_comentarios(self):
        # Un comentario con comas no debe hacer creer que el archivo es CSV
        # de comas cuando los datos vienen con punto y coma.
        path = self._escribir("# ojo, aqui, hay, muchas, comas\n"
                              "CODIGO;NOMBRE;ACTIVO\nECA-48801;Materia;S\n")
        self.assertEqual([a.codigo for a in sg.cargar_asignaturas(path)], ["ECA-48801"])

    def test_acepta_windows_1252_de_excel(self):
        # "Guardar como CSV" en Excel no produce UTF-8: una tilde bastaba para
        # tumbar la carga con un UnicodeDecodeError.
        path = Path(self.tmp.name) / "latin.csv"
        path.write_bytes("CODIGO;NOMBRE;ACTIVO\nMYE-41229;MÉTODOS NUMÉRICOS;1\n"
                         .encode("cp1252"))
        asignaturas = sg.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["MYE-41229"])
        self.assertEqual(asignaturas[0].nombre, "MÉTODOS NUMÉRICOS")

    def test_utf8_con_acentos_no_se_corrompe(self):
        # El respaldo a cp1252 no debe activarse cuando el archivo sí es UTF-8:
        # cp1252 decodifica cualquier byte, así que leería "Ã‰" en vez de "É".
        path = Path(self.tmp.name) / "utf8.csv"
        path.write_bytes("CODIGO,NOMBRE,ACTIVO\nMYE-41229,MÉTODOS NUMÉRICOS,S\n"
                         .encode("utf-8"))
        self.assertEqual(sg.cargar_asignaturas(path)[0].nombre, "MÉTODOS NUMÉRICOS")

    def test_activo_admite_1_ademas_de_s(self):
        path = self._escribir("CODIGO;NOMBRE;ACTIVO\nECA-48801;Materia;1\n"
                              "DRE-41527;Otra;0\n")
        self.assertEqual([a.codigo for a in sg.cargar_asignaturas(path)], ["ECA-48801"])

    def test_falla_si_no_hay_ninguna_activa(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\nIPA-51176,Materia,N\n")
        with self.assertRaises(sg.AsignaturasNoEncontradas):
            sg.cargar_asignaturas(path)

    def test_falla_si_falta_el_archivo(self):
        with self.assertRaises(sg.AsignaturasNoEncontradas):
            sg.cargar_asignaturas(Path(self.tmp.name) / "no_existe.csv")

    def test_el_archivo_del_repo_es_valido(self):
        asignaturas = sg.cargar_asignaturas()
        self.assertTrue(asignaturas)
        self.assertTrue(all(sg.PATRON_CODIGO.match(a.codigo) for a in asignaturas))


if __name__ == "__main__":
    unittest.main()

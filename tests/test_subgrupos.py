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
import re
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
        return sg.EstadoCurso.con_pestana_canonica(
            periodo=MagicMock(etiqueta="202660-B1", term_id="1327"),
            curso=curso("DRE-41527-202660-B1-10391", 96855),
            estudiantes=estudiantes(n_estudiantes),
            categoria=categoria, grupos=grupos, miembros=miembros,
        )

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
        return sg.EstadoCurso.con_pestana_canonica(
            periodo=MagicMock(etiqueta="202660-B1", term_id="1327"),
            curso=curso("DRE-41527-202660-B1-10391", 96855),
            estudiantes=asignados + sin_asignar,
            categoria={"id": 500, "name": "SUBGRUPOS"},
            grupos=grupos, miembros=miembros,
        )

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
        estado.pestanas = []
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



def pestana(nombre, cat_id, grupos_y_miembros):
    """Una pestaña con sus grupos: [(group_id, nombre, n_integrantes), ...]."""
    grupos, miembros, siguiente = [], {}, 1
    for group_id, nombre_grupo, cuantos in grupos_y_miembros:
        grupos.append({"id": group_id, "name": nombre_grupo})
        miembros[group_id] = estudiantes(cuantos, desde=siguiente)
        siguiente += cuantos
    return sg.Pestana(categoria={"id": cat_id, "name": nombre},
                      grupos=grupos, miembros=miembros)


def estado_con(pestanas, n_estudiantes=0):
    estado = sg.EstadoCurso(
        periodo=MagicMock(etiqueta="202660-B1", term_id="1327"),
        curso=curso("DRE-41527-202660-B1-10391", 96855),
        estudiantes=estudiantes(n_estudiantes),
    )
    estado.pestanas = list(pestanas)
    return estado


class TestPestanasDelEstado(unittest.TestCase):
    """El estado guarda todas las pestañas, pero categoria/grupos/miembros
    siguen apuntando solo a la SUBGRUPOS, que es la que reparten las fases
    1 y 2."""

    def test_la_canonica_es_la_llamada_subgrupos(self):
        estado = estado_con([
            pestana("Grupos de trabajo", 10, [(101, "Equipo A", 2)]),
            pestana("SUBGRUPOS", 20, [(201, "SUBGRUPOS 1", 3)]),
        ])
        self.assertEqual(estado.categoria["id"], 20)
        self.assertEqual([g["id"] for g in estado.grupos], [201])
        self.assertEqual(len(estado.miembros[201]), 3)

    def test_sin_pestana_canonica_el_curso_se_ve_vacio(self):
        estado = estado_con([pestana("Grupos de trabajo", 10, [(101, "A", 2)])])
        self.assertIsNone(estado.categoria)
        self.assertEqual(estado.grupos, [])
        self.assertEqual(estado.miembros, {})

    def test_el_nombre_se_reconoce_sin_importar_mayusculas(self):
        estado = estado_con([pestana("  subgrupos  ", 10, [])])
        self.assertIsNotNone(estado.categoria)

    def test_ya_es_estandar_exige_la_numeracion_en_orden(self):
        buena = pestana("SUBGRUPOS", 10, [(1, "SUBGRUPOS 1", 2), (2, "SUBGRUPOS 2", 2)])
        self.assertTrue(buena.ya_es_estandar)
        desordenada = pestana("SUBGRUPOS", 10, [(1, "SUBGRUPOS 2", 2), (2, "SUBGRUPOS 1", 2)])
        self.assertFalse(desordenada.ya_es_estandar)
        otra = pestana("Grupos", 10, [(1, "SUBGRUPOS 1", 2)])
        self.assertFalse(otra.ya_es_estandar)


class TestPlanificarRenombrado(unittest.TestCase):
    """Renombrar conserva la distribución: los mismos grupos, el mismo
    contenido, otro nombre."""

    def test_renombra_pestana_y_grupos_en_orden(self):
        p = pestana("Grupos de trabajo", 10, [(101, "Equipo B", 4), (102, "Equipo A", 3)])
        estado = estado_con([p])
        plan = sg.planificar_renombrado(estado, p)

        self.assertEqual(plan.nombre_pestana, "SUBGRUPOS")
        self.assertEqual([(g["name"], nuevo) for g, nuevo in plan.grupos],
                         [("Equipo B", "SUBGRUPOS 1"), ("Equipo A", "SUBGRUPOS 2")])

    def test_no_toca_a_ningun_estudiante(self):
        p = pestana("Grupos", 10, [(101, "A", 4), (102, "B", 3)])
        estado = estado_con([p])
        antes = {gid: [e["id"] for e in miembros] for gid, miembros in p.miembros.items()}
        sg.planificar_renombrado(estado, p)
        despues = {gid: [e["id"] for e in miembros] for gid, miembros in p.miembros.items()}
        self.assertEqual(antes, despues)

    def test_lo_que_ya_esta_bien_no_se_renombra(self):
        p = pestana("SUBGRUPOS", 10, [(1, "SUBGRUPOS 1", 3), (2, "SUBGRUPOS 2", 3)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("ya usan la nomenclatura", plan.omitido)

    def test_solo_renombra_los_grupos_que_no_encajan(self):
        p = pestana("SUBGRUPOS", 10, [(1, "SUBGRUPOS 1", 3), (2, "Equipo raro", 3)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        self.assertEqual(plan.nombre_pestana, "", "la pestaña ya se llama bien")
        self.assertEqual([nuevo for _, nuevo in plan.grupos], ["SUBGRUPOS 2"])

    def test_los_grupos_vacios_cuentan_para_la_numeracion(self):
        p = pestana("Grupos", 10, [(1, "A", 3), (2, "Vacio", 0), (3, "C", 3)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        self.assertEqual([nuevo for _, nuevo in plan.grupos],
                         ["SUBGRUPOS 1", "SUBGRUPOS 2", "SUBGRUPOS 3"])

    def test_se_omite_si_el_curso_ya_tiene_otra_pestana_subgrupos(self):
        ajena = pestana("Grupos de trabajo", 10, [(101, "A", 3)])
        propia = pestana("SUBGRUPOS", 20, [(201, "SUBGRUPOS 1", 3)])
        plan = sg.planificar_renombrado(estado_con([ajena, propia]), ajena)
        self.assertFalse(plan.hay_trabajo)
        self.assertIn("ya tiene otra pestaña", plan.omitido)


class TestEjecutarRenombrado(unittest.TestCase):
    def _client_ok(self):
        client = MagicMock()
        respuesta = MagicMock(status_code=200)
        respuesta.json.return_value = {"id": 1}
        client.request.return_value = respuesta
        return client

    def _matriculador(self, dry_run=False):
        matriculador = MagicMock(dry_run=dry_run)
        matriculador.entrar.return_value = ({"id": 1}, "matriculado")
        matriculador.salir.return_value = ""
        return matriculador

    def test_emite_un_put_por_pestana_y_por_grupo(self):
        p = pestana("Grupos", 10, [(101, "B", 2), (102, "A", 2)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        client = self._client_ok()

        resultado = sg.ejecutar_renombrado(client, self._matriculador(), plan)

        llamadas = [(c.args[0], c.args[1], c.kwargs.get("data"))
                    for c in client.request.call_args_list]
        self.assertEqual(llamadas, [
            ("PUT", "group_categories/10", {"name": "SUBGRUPOS"}),
            ("PUT", "groups/101", {"name": "SUBGRUPOS 1"}),
            ("PUT", "groups/102", {"name": "SUBGRUPOS 2"}),
        ])
        self.assertTrue(resultado.pestana_renombrada)
        self.assertEqual(resultado.grupos_renombrados, 2)
        self.assertFalse(resultado.errores)

    def test_la_simulacion_no_escribe_nada(self):
        p = pestana("Grupos", 10, [(101, "B", 2)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        client = self._client_ok()

        sg.ejecutar_renombrado(client, self._matriculador(dry_run=True), plan)
        client.request.assert_not_called()

    def test_si_falla_la_pestana_los_grupos_se_renombran_igual(self):
        p = pestana("Grupos", 10, [(101, "B", 2)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        client = MagicMock()
        fallo = MagicMock(status_code=403, text="Forbidden")
        exito = MagicMock(status_code=200)
        exito.json.return_value = {"id": 1}
        client.request.side_effect = [fallo, exito]

        resultado = sg.ejecutar_renombrado(client, self._matriculador(), plan)
        self.assertFalse(resultado.pestana_renombrada)
        self.assertEqual(resultado.grupos_renombrados, 1)
        self.assertEqual(len(resultado.errores), 1)

    def test_la_matricula_se_retira_aunque_algo_falle(self):
        p = pestana("Grupos", 10, [(101, "B", 2)])
        plan = sg.planificar_renombrado(estado_con([p]), p)
        client = MagicMock()
        client.request.side_effect = RuntimeError("red caída")
        matriculador = self._matriculador()

        with self.assertRaises(RuntimeError):
            sg.ejecutar_renombrado(client, matriculador, plan)
        matriculador.salir.assert_called_once()


class TestEjecutarBorrado(unittest.TestCase):
    def _matriculador(self, dry_run=False):
        matriculador = MagicMock(dry_run=dry_run)
        matriculador.entrar.return_value = ({"id": 1}, "matriculado")
        matriculador.salir.return_value = ""
        return matriculador

    def test_borra_cada_pestana_del_plan(self):
        estado = estado_con([pestana("A", 10, [(101, "x", 2)]),
                             pestana("B", 20, [(201, "y", 2)])])
        plan = sg.PlanBorrado(estado=estado, pestanas=estado.pestanas)
        client = MagicMock()
        client.request.return_value = MagicMock(status_code=204)

        resultado = sg.ejecutar_borrado(client, self._matriculador(), plan)

        self.assertEqual([(c.args[0], c.args[1]) for c in client.request.call_args_list],
                         [("DELETE", "group_categories/10"),
                          ("DELETE", "group_categories/20")])
        self.assertEqual(resultado.borradas, 2)

    def test_fuerza_la_matricula_porque_sin_ella_canvas_responde_403(self):
        estado = estado_con([pestana("A", 10, [])])
        plan = sg.PlanBorrado(estado=estado, pestanas=estado.pestanas)
        client = MagicMock()
        client.request.return_value = MagicMock(status_code=204)
        matriculador = self._matriculador()

        sg.ejecutar_borrado(client, matriculador, plan)
        self.assertTrue(matriculador.entrar.call_args.kwargs.get("forzar"))

    def test_un_403_explica_que_falta_el_permiso(self):
        estado = estado_con([pestana("A", 10, [])])
        plan = sg.PlanBorrado(estado=estado, pestanas=estado.pestanas)
        client = MagicMock()
        client.request.return_value = MagicMock(status_code=403, text="Forbidden")

        resultado = sg.ejecutar_borrado(client, self._matriculador(), plan)
        self.assertEqual(resultado.borradas, 0)
        self.assertIn("manage_groups_delete", resultado.errores[0])

    def test_la_simulacion_no_borra_nada(self):
        estado = estado_con([pestana("A", 10, [])])
        plan = sg.PlanBorrado(estado=estado, pestanas=estado.pestanas)
        client = MagicMock()

        resultado = sg.ejecutar_borrado(client, self._matriculador(dry_run=True), plan)
        client.request.assert_not_called()
        self.assertEqual(resultado.borradas, 1)


class TestRespaldoPrevioAlBorrado(unittest.TestCase):
    """El respaldo es lo único que permite rehacer un borrado equivocado."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self._output = sg.OUTPUT_DIR
        sg.OUTPUT_DIR = Path(self.dir.name)
        self.addCleanup(lambda: setattr(sg, "OUTPUT_DIR", self._output))

    def test_anota_cada_estudiante_de_cada_subgrupo(self):
        import pandas as pd
        estado = estado_con([pestana("Grupos", 10, [(101, "A", 2), (102, "Vacio", 0)])])

        df = pd.read_excel(sg.generar_respaldo([(estado, estado.pestanas)], "borrado"))
        self.assertEqual(len(df), 3, "2 estudiantes + la fila del subgrupo vacío")
        self.assertEqual(set(df["Subgrupo"]), {"A", "Vacio"})
        self.assertIn("(subgrupo vacío)", list(df["Estudiante_Nombre"]))

    def test_para_renombrar_guarda_el_nombre_de_ida_y_de_vuelta(self):
        """Sin la pareja (nombre viejo, nombre nuevo) la reversión es
        imposible: nadie recuerda cuál de los quince era 'Equipo Delta'."""
        import pandas as pd
        p = pestana("Project Groups", 10, [(101, "Equipo Delta", 2),
                                          (102, "Equipo Alfa", 1)])
        estado = estado_con([p])
        plan = sg.planificar_renombrado(estado, p)
        nombres = {int(g["id"]): nuevo for g, nuevo in plan.grupos}

        path = sg.generar_respaldo([(estado, [p])], "renombrado", nombres)
        df = pd.read_excel(path).set_index("Subgrupo")
        self.assertEqual(df.loc["Equipo Delta", "Subgrupo_Despues"].iloc[0],
                         "SUBGRUPOS 1")
        self.assertEqual(df.loc["Equipo Alfa", "Subgrupo_Despues"],
                         "SUBGRUPOS 2")
        self.assertIn("renombrado", path.name)


class TestMenuCoherente(unittest.TestCase):
    """Lo que el menú ANUNCIA y lo que el despacho EJECUTA tienen que ser la
    misma lista.

    Existe porque ya se desincronizaron una vez: se renumeró el bloque de
    `if opcion == ...` sin renumerar los `print`, y el script quedó
    ofreciendo diez opciones mientras ejecutaba doce. No falla nada de forma
    visible —el script arranca igual— pero quien pulsa 3 esperando el informe
    entra en renombrar, que sí escribe en Canvas.
    """

    def setUp(self):
        self.fuente = SCRIPT.read_text(encoding="utf-8")
        inicio = self.fuente.index("def main():")
        self.main = self.fuente[inicio:]

    def _opciones_impresas(self):
        return [int(n) for n in re.findall(r'print\(Fore\.\w+\s*\+\s*"\s*(\d+)\)', self.main)]

    def _opciones_despachadas(self):
        return [int(n) for n in re.findall(r'opcion == "(\d+)"', self.main)]

    def test_el_menu_ofrece_exactamente_lo_que_el_despacho_atiende(self):
        self.assertEqual(self._opciones_impresas(), self._opciones_despachadas())

    def test_la_numeracion_es_correlativa_desde_uno(self):
        impresas = self._opciones_impresas()
        self.assertEqual(impresas, list(range(1, len(impresas) + 1)))

    def test_el_rango_del_prompt_coincide_con_las_opciones(self):
        total = len(self._opciones_impresas())
        self.assertIn(f"[1-{total}]", self.main,
                      "el prompt anuncia un rango distinto del número de opciones")
        self.assertIn(f"elige entre 1 y {total}", self.main,
                      "el mensaje de opción inválida anuncia otro rango")

    def test_las_opciones_que_escriben_estan_conectadas(self):
        """Las cuatro operaciones de escritura tienen que estar en el
        despacho: son las que justifican el script."""
        for funcion in ("planificar_creacion", "planificar_nuevos",
                        "operacion_renombrado", "operacion_borrado"):
            self.assertIn(funcion, self.main, f"{funcion} no está en el menú")


if __name__ == "__main__":
    unittest.main()

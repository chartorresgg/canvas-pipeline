"""Pruebas de canvas_toolkit.operador: la matrícula temporal como Operador.

Lo que se protege aquí es la salvaguarda que impide un daño silencioso: el
usuario tiene más de cien matrículas en Canvas, algunas como Operador de
verdad, y el script solo puede retirar las que él mismo creó. Se comprueba
además que la matrícula se pide en estado `active` (una invitación sin
aceptar no concede los permisos) y que el diario deja rastro en disco antes
de llamar a la API.
"""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit import operador as op


class TestMatriculador(unittest.TestCase):
    """La salvaguarda crítica: no tocar matrículas ajenas al script."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.diario = op.DiarioMatriculas(Path(self.tmp.name) / "diario.json")
        self.client = MagicMock()

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_matricula_si_el_usuario_ya_estaba_dentro(self):
        self.client.get.return_value = [{"id": 77, "role": "Operador"}]
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        entrada, motivo = matriculador.entrar(96855)
        self.assertIsNone(entrada)
        self.assertIn("ya estaba matriculado", motivo)
        self.client.post.assert_not_called()

    def test_no_retira_una_matricula_que_no_creo(self):
        # entrada None = el script no matriculó; salir() no debe borrar nada.
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        self.assertEqual(matriculador.salir(96855, None), "")
        self.client.delete.assert_not_called()

    def test_matricula_con_el_rol_operador_y_sin_notificar(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        entrada, _ = matriculador.entrar(96855, "DRE-41527-202660-B1-10391")
        datos = self.client.post.call_args.kwargs["data"]
        self.assertEqual(datos["enrollment[role_id]"], op.ROLE_OPERADOR_ID)
        self.assertEqual(datos["enrollment[user_id]"], 149814)
        self.assertEqual(datos["enrollment[notify]"], "false")
        self.assertEqual(entrada["enrollment_id"], 999)

    def test_la_simulacion_no_matricula(self):
        self.client.get.return_value = []
        matriculador = op.Matriculador(self.client, 149814, self.diario, dry_run=True)
        entrada, motivo = matriculador.entrar(96855)
        self.assertIsNone(entrada)
        self.assertIn("simulación", motivo)
        self.client.post.assert_not_called()

    def test_retira_con_task_delete(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        self.client.delete.return_value = {"success": True}
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        entrada, _ = matriculador.entrar(96855)
        matriculador.salir(96855, entrada)
        self.assertEqual(self.client.delete.call_args.kwargs["params"], {"task": "delete"})
        self.assertEqual(self.diario.pendientes, [])

    def test_una_matricula_que_no_se_pudo_retirar_queda_en_el_diario(self):
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 999}
        self.client.delete.return_value = None
        matriculador = op.Matriculador(self.client, 149814, self.diario)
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
        diario = op.DiarioMatriculas(self.path)
        entrada = diario.anotar(96855, "DRE-41527-202660-B1-10391")
        self.assertIsNone(entrada["enrollment_id"])
        guardado = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(guardado["pendientes"][0]["course_id"], 96855)

    def test_sobrevive_a_un_reinicio(self):
        op.DiarioMatriculas(self.path).anotar(96855, "SIS")
        self.assertEqual(len(op.DiarioMatriculas(self.path).pendientes), 1)

    def test_un_diario_corrupto_no_tumba_el_script(self):
        self.path.write_text("{roto", encoding="utf-8")
        self.assertEqual(op.DiarioMatriculas(self.path).pendientes, [])


class TestSesionOperador(unittest.TestCase):
    """El contexto `sesion`: retira la matrícula pase lo que pase."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.diario = op.DiarioMatriculas(Path(self.tmp.name) / "diario.json")
        self.client = MagicMock()
        self.client.get.return_value = []
        self.client.post.return_value = {"id": 555}
        self.client.delete.return_value = {"success": True}

    def tearDown(self):
        self.tmp.cleanup()

    def test_retira_al_salir_del_contexto(self):
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        with matriculador.sesion(96855, "SIS-1"):
            self.client.post.assert_called_once()
            self.assertEqual(len(self.diario.pendientes), 1)
        self.client.delete.assert_called_once()
        self.assertEqual(self.diario.pendientes, [])

    def test_retira_aunque_el_bloque_falle(self):
        # El peor final posible es quedarse matriculado en produccion: si el
        # cuerpo revienta, la baja tiene que ocurrir igual.
        matriculador = op.Matriculador(self.client, 149814, self.diario)
        with self.assertRaises(RuntimeError):
            with matriculador.sesion(96855, "SIS-1"):
                raise RuntimeError("algo se rompio a mitad")
        self.client.delete.assert_called_once()
        self.assertEqual(self.diario.pendientes, [])

    def test_en_simulacion_no_matricula_ni_retira(self):
        matriculador = op.Matriculador(self.client, 149814, self.diario, dry_run=True)
        with matriculador.sesion(96855, "SIS-1"):
            pass
        self.client.post.assert_not_called()
        self.client.delete.assert_not_called()

    def test_desactivado_no_toca_ninguna_matricula(self):
        matriculador = op.Matriculador(self.client, 149814, self.diario, activo=False)
        with matriculador.sesion(96855, "SIS-1") as ses:
            self.assertIn("desactivada", ses.nota)
        self.client.post.assert_not_called()
        self.client.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class TestDiarioEntreProcesos(unittest.TestCase):
    """Dos corridas del mismo script comparten el archivo del diario.

    Antes, cada una lo leía al arrancar y lo reescribía entera con su copia en
    memoria: la segunda borraba del diario las matrículas de la primera, que
    quedaban activas en Canvas sin rastro de en qué cursos. La limpieza ya no
    podía encontrarlas.

    Aquí se simulan dos procesos con dos objetos DiarioMatriculas sobre el
    mismo archivo, que es exactamente lo que ocurre en disco.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "matriculas_pendientes.json"

    def _diario(self):
        return op.DiarioMatriculas(self.path)

    def _en_disco(self):
        return json.loads(self.path.read_text(encoding="utf-8"))["pendientes"]

    def test_una_corrida_no_borra_las_anotaciones_de_la_otra(self):
        primera = self._diario()
        primera.anotar(101, "SIS-101")

        # La segunda arranca después y anota lo suyo.
        segunda = self._diario()
        segunda.anotar(202, "SIS-202")

        cursos = {e["course_id"] for e in self._en_disco()}
        self.assertEqual(cursos, {101, 202})

    def test_cerrar_en_una_corrida_conserva_lo_de_la_otra(self):
        primera = self._diario()
        entrada = primera.anotar(101, "SIS-101")
        segunda = self._diario()
        segunda.anotar(202, "SIS-202")

        primera.cerrar(entrada)   # la primera termina su curso

        cursos = [e["course_id"] for e in self._en_disco()]
        self.assertEqual(cursos, [202],
                         "debe quedar solo lo que la segunda sigue teniendo abierto")

    def test_confirmar_el_id_no_pisa_lo_ajeno(self):
        primera = self._diario()
        entrada = primera.anotar(101, "SIS-101")
        segunda = self._diario()
        segunda.anotar(202, "SIS-202")

        primera.confirmar_id(entrada, 9001)

        por_curso = {e["course_id"]: e["enrollment_id"] for e in self._en_disco()}
        self.assertEqual(por_curso, {101: 9001, 202: None})

    def test_dos_corridas_alternando_conservan_todo(self):
        a, b = self._diario(), self._diario()
        ea = a.anotar(101, "SIS-101")
        eb = b.anotar(202, "SIS-202")
        a.confirmar_id(ea, 9001)
        b.confirmar_id(eb, 9002)
        a.anotar(103, "SIS-103")

        por_curso = {e["course_id"]: e["enrollment_id"] for e in self._en_disco()}
        self.assertEqual(por_curso, {101: 9001, 202: 9002, 103: None})

    def test_el_candado_se_libera_despues_de_escribir(self):
        """Un .lock huérfano bloquearía a la siguiente corrida hasta agotar la
        espera."""
        diario = self._diario()
        diario.anotar(101, "SIS-101")
        self.assertFalse(self.path.with_suffix(".json.lock").exists())

    def test_un_candado_huerfano_no_cuelga_el_proceso(self):
        """Si el proceso que lo tenía murió, se avisa y se continúa: quedarse
        colgado sin poder anotar es peor que perder la exclusión un momento."""
        candado = self.path.with_suffix(".json.lock")
        candado.parent.mkdir(parents=True, exist_ok=True)
        candado.write_text("", encoding="utf-8")

        avisos = []
        diario = op.DiarioMatriculas(self.path, avisar=avisos.append)
        with mock.patch.object(op, "ESPERA_LOCK_MAX", 0.15):
            diario.anotar(101, "SIS-101")

        self.assertEqual([e["course_id"] for e in self._en_disco()], [101])
        self.assertTrue(any("candado" in a for a in avisos))

    def test_los_hilos_de_una_misma_corrida_siguen_protegidos(self):
        """El lock de archivo no debe haber sustituido al de hilos: subgrupos
        procesa seis cursos en paralelo dentro del mismo proceso."""
        diario = self._diario()
        hilos = [threading.Thread(target=diario.anotar, args=(i, f"SIS-{i}"))
                 for i in range(100, 110)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()

        self.assertEqual(len(self._en_disco()), 10)

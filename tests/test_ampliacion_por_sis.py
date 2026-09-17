"""Pruebas de 00_ampliacion_por_sis.py: a quién se le amplía y qué se descarta.

El script amplía fechas de actividades vencidas a estudiantes concretos, a
partir de un Excel de pares (ID SIS, PIDM). Escribe overrides en producción,
así que lo que se protege aquí es lo que un informe posterior ya no arregla:

- Que el ID SIS se lea entero. De él sale el INGRESO que determina el periodo;
  leerlo mal manda la ampliación a un curso de otro semestre.
- Que un curso que vive en un término distinto al que dice su ID SIS se
  descarte. Los códigos se reciclan entre semestres, y ampliar ahí toca un
  aula que no es la que se pidió.
- Que no se amplíe a quien no está matriculado. Canvas ACEPTA un override con
  el student_id de alguien ajeno al curso: no falla, pero deja un override
  huérfano y el informe diría que se amplió algo que nunca llegó a nadie.
- Que "vencida" signifique vencida para ESE estudiante. Quien ya tiene un
  override a futuro no debe volver a aparecer, o cada corrida repetiría el
  trabajo de la anterior.
- Que una fila irresoluble se descarte con su motivo sin arrastrar al lote.

Nada de esto toca la red.

El script no se puede importar por nombre (empieza por dígito), así que se
carga por ruta.
"""

import importlib.util
import os
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import pandas as pd

from canvas_toolkit.terms import cargar_terms

from test_terms import escribir_csv

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = (RAIZ / "scripts" / "04_activities" / "ampliacion_tardios"
          / "00_ampliacion_por_sis.py")


def cargar_script():
    if not SCRIPT.is_file():
        raise unittest.SkipTest(
            f"No se encontró {SCRIPT.name} en {SCRIPT.parent}. Si el script se "
            "renombró, actualiza SCRIPT en este archivo.")
    spec = importlib.util.spec_from_file_location("ampliacion_por_sis", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


aps = cargar_script()

AHORA = datetime(2026, 9, 1, 10, 0, 0)


# ── Dobles de prueba ─────────────────────────────────────────────────────

class ClienteFalso:
    """Cliente que no sale a la red. `matriculas` decide quién está inscrito."""

    def __init__(self, matriculas=None):
        self.matriculas = matriculas or {}
        self.consultas = []

    def get(self, endpoint, params=None, operation=None):
        self.consultas.append((endpoint, dict(params or {})))
        if "/enrollments" in endpoint:
            course_id = int(endpoint.split("/")[1])
            return self.matriculas.get((course_id, (params or {}).get("user_id")), [])
        return None


def actividad(id=1, nombre="Quiz 1", vence=None, intentos=None):
    """Una actividad tal como la devuelve el motor de fechas."""
    return {"id": id, "name": nombre, "due_at_local": vence,
            "intentos_disponibles": intentos}


# El DataFrame de periodos lleva columnas derivadas que añade cargar_terms
# (_ingreso_norm, entre otras), así que se construye con el mismo cargador que
# usa el script en vez de a mano: un dict suelto no las tiene y las búsquedas
# fallarían por una razón que no es la que se está probando.
_TMP_TERMS = TemporaryDirectory()
TERMS_CSV = escribir_csv(Path(_TMP_TERMS.name))
TERMS = cargar_terms(TERMS_CSV)

# Los term_id de FILAS_BASE, para no repetir los números por el archivo.
TERM_K1 = 1003     # 202680-K1
TERM_B1 = 1002     # 202660-B1


def terms_df():
    return TERMS


# ── Lectura del ID SIS ───────────────────────────────────────────────────

class TestExtraerIngreso(unittest.TestCase):
    """Del ID SIS sale el periodo; si se lee mal, se amplía en otro semestre."""

    def test_extrae_el_ingreso_de_un_id_sis_completo(self):
        self.assertEqual(
            aps.extraer_ingreso("DRE-51391-202680-K1-10639"), "202680-K1")

    def test_tolera_espacios_y_minusculas(self):
        """El Excel lo llena una persona: sobra un espacio o va en minúscula."""
        self.assertEqual(
            aps.extraer_ingreso("  dre-51391-202680-k1-10639  "), "202680-K1")

    def test_un_aula_master_no_tiene_ingreso_valido(self):
        """Las aulas máster (NRC 000000) no llevan estudiantes: si una se cuela
        en el Excel debe descartarse, no procesarse."""
        self.assertIsNone(aps.extraer_ingreso("DRE-51391-000000"))

    def test_un_id_mal_formado_no_inventa_periodo(self):
        for malo in ("", "DRE-51391", "no-es-un-id", "DRE-51391-2026-K1"):
            self.assertIsNone(aps.extraer_ingreso(malo),
                              f"'{malo}' no debería producir un ingreso")


# ── Verificación de periodo ──────────────────────────────────────────────

class TestVerificarPeriodo(unittest.TestCase):
    """El curso tiene que vivir en el término que dice su ID SIS."""

    def _fila(self, term_id=TERM_K1):
        return aps.Fila(id_sis="DRE-51391-202680-K1-10639", pidm="146451",
                        ingreso="202680-K1", term_id=term_id,
                        etiqueta_periodo="202680-K1")

    def test_un_curso_del_termino_correcto_pasa(self):
        curso = {"id": 101, "enrollment_term_id": TERM_K1}
        self.assertIsNone(aps._verificar_periodo(curso, self._fila(TERM_K1), terms_df()))

    def test_un_curso_de_otro_termino_se_rechaza(self):
        """Es el caso del código reciclado entre semestres: mismo ID SIS,
        curso distinto. Ampliar ahí toca un aula que no se pidió."""
        curso = {"id": 101, "enrollment_term_id": TERM_B1}
        motivo = aps._verificar_periodo(curso, self._fila(TERM_K1), terms_df())
        self.assertIsNotNone(motivo)
        self.assertIn("202680-K1", motivo)

    def test_sin_termino_conocido_no_se_bloquea(self):
        """Si Canvas no expone el término o el ID SIS no lo resolvió, no hay
        contradicción que detectar: se deja pasar en vez de descartar de más."""
        self.assertIsNone(
            aps._verificar_periodo({"id": 101}, self._fila(TERM_K1), terms_df()))
        self.assertIsNone(
            aps._verificar_periodo({"id": 101, "enrollment_term_id": TERM_B1},
                                   self._fila(None), terms_df()))


# ── Matrícula ────────────────────────────────────────────────────────────

class TestEstaMatriculado(unittest.TestCase):
    def test_un_estudiante_matriculado_se_reconoce(self):
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 1}]})
        self.assertTrue(aps._esta_matriculado(cliente, 101, 555))

    def test_sin_matricula_devuelve_falso(self):
        """Canvas aceptaría el override igualmente y lo dejaría huérfano: el
        informe diría 'ampliado' sobre algo que no llegó a ningún estudiante."""
        self.assertFalse(aps._esta_matriculado(ClienteFalso(), 101, 555))

    def test_solo_cuentan_las_matriculas_de_estudiante(self):
        cliente = ClienteFalso(matriculas={(101, 555): [{"id": 1}]})
        aps._esta_matriculado(cliente, 101, 555)
        _, params = cliente.consultas[0]
        self.assertEqual(params["type[]"], "StudentEnrollment")


# ── Detección de vencidas ────────────────────────────────────────────────

class TestDetectarVencidas(unittest.TestCase):
    """'Vencida' es respecto a la fecha efectiva de ESE estudiante."""

    def _objetivo(self):
        fila = aps.Fila("DRE-51391-202680-K1-10639", "146451", "202680-K1", TERM_K1,
                        "202680-K1")
        return aps.Objetivo(fila=fila, estudiante={"id": 555},
                            curso={"id": 101, "name": "Curso"})

    def _detectar(self, actividades):
        with mock.patch.object(aps, "motor") as motor:
            motor.obtener_actividades_con_datos_completos.return_value = actividades
            return aps.detectar_vencidas(self._objetivo(), AHORA)

    def test_una_actividad_pasada_esta_vencida(self):
        vencidas = self._detectar([actividad(1, vence=datetime(2026, 8, 20))])
        self.assertEqual([a["id"] for a in vencidas], [1])

    def test_una_actividad_futura_no_esta_vencida(self):
        """Aquí entra quien ya recibió una ampliación: su fecha efectiva es
        futura, así que no debe volver a procesarse en la siguiente corrida."""
        self.assertEqual(self._detectar([actividad(1, vence=datetime(2026, 9, 30))]), [])

    def test_una_actividad_sin_fecha_nunca_vence(self):
        self.assertEqual(self._detectar([actividad(1, vence=None)]), [])

    def test_una_fecha_con_zona_horaria_se_compara_igual(self):
        """Canvas devuelve fechas con tz y el corte es naive: sin normalizar,
        la comparación lanza TypeError y se pierde la actividad."""
        from datetime import timezone
        vencidas = self._detectar([
            actividad(1, vence=datetime(2026, 8, 20, tzinfo=timezone.utc))])
        self.assertEqual([a["id"] for a in vencidas], [1])

    def test_se_separan_las_vencidas_de_las_vigentes(self):
        vencidas = self._detectar([
            actividad(1, "Vieja", vence=datetime(2026, 8, 1)),
            actividad(2, "Nueva", vence=datetime(2026, 12, 1)),
            actividad(3, "Sin fecha", vence=None),
        ])
        self.assertEqual([a["id"] for a in vencidas], [1])


# ── Intentos ─────────────────────────────────────────────────────────────

class TestSinIntentos(unittest.TestCase):
    def test_cero_intentos_es_el_caso_a_destrabar(self):
        self.assertTrue(aps.sin_intentos(actividad(intentos=0)))

    def test_con_intentos_restantes_no_hace_falta_conceder(self):
        self.assertFalse(aps.sin_intentos(actividad(intentos=2)))

    def test_ilimitado_no_es_cero(self):
        """El motor escribe 'Ilimitado' cuando allowed_attempts es negativo;
        tratarlo como 0 concedería intentos que nadie necesita."""
        self.assertFalse(aps.sin_intentos(actividad(intentos="Ilimitado")))


class TestConcederIntento(unittest.TestCase):
    def _objetivo(self):
        fila = aps.Fila("DRE-51391-202680-K1-10639", "146451", "202680-K1", TERM_K1,
                        "202680-K1")
        return aps.Objetivo(fila=fila, estudiante={"id": 555}, curso={"id": 101})

    def test_un_intento_concedido_devuelve_ok(self):
        with mock.patch.object(aps, "motor") as motor:
            motor.agregar_intento_extra.return_value = True
            ok, error = aps.conceder_intento(self._objetivo(), actividad(7))
        self.assertTrue(ok)
        self.assertEqual(error, "")

    def test_un_error_de_canvas_no_propaga(self):
        """Que falle un intento no debe abortar el resto del lote."""
        with mock.patch.object(aps, "motor") as motor:
            motor.agregar_intento_extra.side_effect = aps.CanvasAPIError("403")
            ok, error = aps.conceder_intento(self._objetivo(), actividad(7))
        self.assertFalse(ok)
        self.assertIn("403", error)


# ── Lectura del Excel ────────────────────────────────────────────────────

class TestLeerEntrada(unittest.TestCase):
    """El Excel de entrada: dos columnas, ID_SIS y PIDM."""

    def _leer(self, filas):
        with TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "data.xlsx"
            pd.DataFrame(filas).to_excel(ruta, index=False)
            return aps.leer_entrada(ruta, terms_df())

    def test_una_fila_valida_se_acepta_con_su_periodo(self):
        filas, descartes = self._leer([
            {"ID_SIS": "DRE-51391-202680-K1-10639", "PIDM": 146451}])
        self.assertEqual(descartes, [])
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0].ingreso, "202680-K1")
        self.assertEqual(filas[0].term_id, TERM_K1)

    def test_un_id_sis_mal_formado_se_descarta_con_motivo(self):
        filas, descartes = self._leer([{"ID_SIS": "no-es-un-id", "PIDM": 146451}])
        self.assertEqual(filas, [])
        self.assertEqual(len(descartes), 1)

    def test_un_periodo_fuera_del_catalogo_se_descarta(self):
        """Sin term_id no se puede verificar que el curso sea del semestre
        correcto, que es la salvaguarda principal del script."""
        filas, descartes = self._leer([
            {"ID_SIS": "DRE-51391-209999-Z9-10639", "PIDM": 146451}])
        self.assertEqual(filas, [])
        self.assertEqual(len(descartes), 1)

    def test_una_fila_mala_no_arrastra_a_las_buenas(self):
        filas, descartes = self._leer([
            {"ID_SIS": "DRE-51391-202680-K1-10639", "PIDM": 146451},
            {"ID_SIS": "basura", "PIDM": 999},
            {"ID_SIS": "DRE-51391-202660-B1-10640", "PIDM": 146452},
        ])
        self.assertEqual(len(filas), 2)
        self.assertEqual(len(descartes), 1)

    def test_la_columna_canvas_se_lee_como_id_sis(self):
        """La base de matricula tardia que exporta el area nombra CANVAS a la
        columna del sis_course_id. Es el mismo dato con otro encabezado: si no
        se reconoce, el archivo entero se rechaza por 'falta columna de ID SIS'
        aunque todas sus filas sean validas."""
        filas, descartes = self._leer([
            {"CANVAS": "DRE-51391-202680-K1-10639", "PIDM": 146451}])
        self.assertEqual(descartes, [])
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0].ingreso, "202680-K1")

    def test_una_columna_extra_no_estorba(self):
        """Esa misma base trae PERIODO ademas de CANVAS y PIDM. El periodo real
        se extrae del ID SIS, asi que la columna sobra, pero no debe romper."""
        filas, descartes = self._leer([
            {"CANVAS": "DRE-51391-202680-K1-10639", "PIDM": 146451,
             "PERIODO": "202680-K1"}])
        self.assertEqual(descartes, [])
        self.assertEqual(len(filas), 1)


class TestConservarInicio(unittest.TestCase):
    """La ampliación mueve el CIERRE, nunca la apertura.

    El estudiante de matrícula tardía necesita más plazo para entregar, no que
    la actividad se le vuelva a abrir hoy: mandar unlock_at con la fecha de la
    corrida le ocultaría una actividad que ya tenía visible. Conservarla es
    copiarle la apertura de la actividad, cosa que resuelve el motor cuando se
    le pasa fecha_inicio=None."""

    def _aplicar(self, act):
        objetivo = aps.Objetivo(
            fila=aps.Fila("DRE-51391-202680-K1-10639", "146451", "202680-K1",
                          TERM_K1, "202680-K1"),
            estudiante={"id": 555, "name": "Alguien"},
            curso={"id": 101, "name": "Curso"})
        objetivo.actividades = [act]

        with mock.patch.object(aps, "motor") as motor:
            motor.extender_actividad_estudiante.return_value = True
            motor.sin_intentos = aps.sin_intentos
            filas = aps.aplicar([objetivo], AHORA)
        self.llamada = motor.extender_actividad_estudiante.call_args
        return filas

    def test_el_script_pide_conservar_la_apertura(self):
        self._aplicar(actividad(7))
        args, _ = self.llamada
        # fecha_inicio (4o posicional) va en None: es como el motor expresa
        # "copiale al override la apertura que la actividad ya tiene".
        self.assertIsNone(
            args[3],
            "con una fecha de inicio el override reescribe la fecha de apertura")

    def test_el_informe_dice_que_apertura_quedo(self):
        """"Sin cambio" no decía nada: hay que poder ver la fecha aplicada."""
        act = dict(actividad(7), unlock_at_base="2026-08-20T05:00:00Z")
        filas = self._aplicar(act)
        self.assertEqual(filas[0]["Apertura"], "2026-08-20 00:00")

    def test_una_actividad_sin_apertura_se_reporta_como_tal(self):
        filas = self._aplicar(dict(actividad(7), unlock_at_base=None))
        self.assertEqual(filas[0]["Apertura"], "Sin fecha")


class TestSolicitarFechaCierre(unittest.TestCase):
    """Solo se pide el cierre, porque la apertura ya no se toca.

    El selector del motor pedía un rango inicio→fin; aquí el inicio sería un
    dato que se teclea y se descarta."""

    def _pedir(self, respuestas):
        with mock.patch("builtins.input", side_effect=respuestas):
            return aps.solicitar_fecha_cierre()

    def test_una_fecha_futura_cierra_a_las_2355(self):
        fecha = self._pedir(["31/12/2026", "s"])
        self.assertEqual((fecha.day, fecha.month, fecha.year), (31, 12, 2026))
        self.assertEqual((fecha.hour, fecha.minute), (23, 55))

    def test_se_puede_dar_la_hora_exacta(self):
        fecha = self._pedir(["31/12/2026 18:30", "s"])
        self.assertEqual((fecha.hour, fecha.minute), (18, 30))

    def test_una_fecha_pasada_se_rechaza(self):
        """Ampliar a una fecha ya vencida deja la actividad igual de cerrada:
        el lote entero no serviría y no se notaría hasta mirar Canvas."""
        fecha = self._pedir(["01/01/2020", "31/12/2026", "s"])
        self.assertEqual(fecha.year, 2026)

    def test_un_formato_invalido_vuelve_a_preguntar(self):
        fecha = self._pedir(["mañana", "31/12/2026", "s"])
        self.assertEqual(fecha.year, 2026)

    def test_enter_vacio_cancela(self):
        self.assertIsNone(self._pedir([""]))

    def test_no_confirmar_permite_corregir(self):
        """Un dedazo en el año no debe quedar aplicado por no poder volver."""
        fecha = self._pedir(["31/12/2030", "n", "31/12/2026", "s"])
        self.assertEqual(fecha.year, 2026)


class TestFiltrarPorPeriodo(unittest.TestCase):
    """Elegir que periodos de la base se procesan en esta corrida.

    La base trae varios semestres juntos y una corrida completa son horas de
    llamadas al API. Procesar un periodo chico primero permite revisar el
    informe antes de comprometerse con el resto."""

    def _filas(self):
        with TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "data.xlsx"
            pd.DataFrame([
                {"ID_SIS": "DRE-51391-202680-K1-10639", "PIDM": 1},
                {"ID_SIS": "DRE-51391-202680-K1-10640", "PIDM": 2},
                {"ID_SIS": "DRE-51391-202660-B1-10641", "PIDM": 3},
            ]).to_excel(ruta, index=False)
            filas, _ = aps.leer_entrada(ruta, terms_df())
        return filas

    def _filtrar(self, respuestas):
        with mock.patch("builtins.input", side_effect=respuestas):
            return aps.filtrar_por_periodo(self._filas())

    def test_enter_deja_pasar_todo(self):
        """El default no debe cambiar el comportamiento que ya existia."""
        self.assertEqual(len(self._filtrar([""])), 3)

    def test_se_puede_elegir_un_solo_periodo(self):
        filas = self._filtrar(["2"])
        self.assertEqual({f.etiqueta_periodo for f in filas}, {"202680-K1"})
        self.assertEqual(len(filas), 2)

    def test_se_pueden_elegir_varios(self):
        filas = self._filtrar(["1,2"])
        self.assertEqual(len(filas), 3)

    def test_una_entrada_invalida_vuelve_a_preguntar(self):
        """Un dedazo no puede saltarse el filtro y mandar la corrida completa."""
        filas = self._filtrar(["9", "1"])
        self.assertEqual({f.etiqueta_periodo for f in filas}, {"202660-B1"})

    def test_con_un_solo_periodo_no_pregunta(self):
        """Sin nada que elegir, preguntar solo estorba: si pidiera input aqui,
        el side_effect vacio lanzaria StopIteration y la prueba fallaria."""
        with TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "data.xlsx"
            pd.DataFrame([
                {"ID_SIS": "DRE-51391-202680-K1-10639", "PIDM": 1}]).to_excel(ruta, index=False)
            filas, _ = aps.leer_entrada(ruta, terms_df())
        with mock.patch("builtins.input", side_effect=[]):
            self.assertEqual(len(aps.filtrar_por_periodo(filas)), 1)


class TestResolverArchivoEntrada(unittest.TestCase):
    """De donde sale el Excel: argumento > TARDIOS_FILE > data.xlsx.

    El area exporta el archivo con otros nombres y en otras carpetas, y apuntar
    a la copia equivocada es ampliarle a la lista de otro semestre."""

    def test_el_argumento_gana(self):
        ruta = aps._resolver_archivo_entrada(["/datos/otro.xlsx"])
        self.assertEqual(ruta.name, "otro.xlsx")

    def test_sin_argumento_manda_la_variable_de_entorno(self):
        with mock.patch.dict(os.environ, {"TARDIOS_FILE": "/datos/env.xlsx"}):
            self.assertEqual(aps._resolver_archivo_entrada([]).name, "env.xlsx")

    def test_el_argumento_tiene_prioridad_sobre_la_variable(self):
        with mock.patch.dict(os.environ, {"TARDIOS_FILE": "/datos/env.xlsx"}):
            ruta = aps._resolver_archivo_entrada(["/datos/arg.xlsx"])
            self.assertEqual(ruta.name, "arg.xlsx")

    def test_sin_nada_cae_en_el_default_junto_al_script(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            ruta = aps._resolver_archivo_entrada([])
        self.assertEqual(ruta, aps.ARCHIVO_POR_DEFECTO)
        self.assertEqual(ruta.name, "data.xlsx")


if __name__ == "__main__":
    unittest.main()

"""Pruebas del receso académico en 01_fechas_actividades.py.

Lo que se protege es la regla de vacaciones de Posgrado Virtual (23/12/2026
al 13/01/2027, días incluidos): ninguna actividad abre ni cierra en esos días,
el calendario se detiene las tres semanas completas y el día suelto (el
miércoles 13/01) se resuelve llevando la fecha al día siguiente. El caso de
referencia es 202730-KO1, que inicia clases el 18/11/2026.

La plantilla de Excel no está versionada, así que se sustituye por offsets
construidos aquí. El script no se puede importar por nombre (empieza por
dígito), así que se carga por ruta.
"""

import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import pandas as pd  # noqa: E402

from canvas_toolkit.cli import a_fecha_local  # noqa: E402
from canvas_toolkit.terms import Periodo  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "04_activities" / "assignments" / "01_fechas_actividades.py"


def cargar_script():
    spec = importlib.util.spec_from_file_location("fechas_actividades", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


f = cargar_script()

CSV_RECESO = ("NIVEL DE ESTUDIO,INICIO,FIN,DESCRIPCION\n"
              "Posgrado,2026-12-23,2027-01-13,Vacaciones fin de año\n")

KO1 = Periodo(ingreso="202730-KO1", canvas_term_id=1530, nivel_estudio="Posgrado",
              inicio_clases=pd.Timestamp("2026-11-18"), fin_clases=pd.Timestamp("2027-02-02"),
              name_term="PRIMER SEMESTRE 2027 POSGRADO - MAE 1|2 A-PB")


def actividad(nombre, dia_inicio, dia_fin):
    """Offsets en días desde el martes de la semana 1 (FIN exclusivo, como
    en la plantilla: la actividad cierra la noche anterior)."""
    return f.ActividadPlantilla(tipo="Tarea", nombre=nombre,
                                offset_inicio=timedelta(days=dia_inicio),
                                offset_fin=timedelta(days=dia_fin))


# Semana N arranca el martes 17/11 + 7*(N-1). Sábado = +4, miércoles = +1.
PLANTILLA = [
    actividad("Semana 5 - entrega", 7 * 4 + 4, 7 * 4 + 8),     # sáb 19/12 -> mar 22/12
    actividad("Foro - Semana 5 y 6", 7 * 4 + 1, 7 * 5 + 8),    # mié 16/12 -> mar 29/12
    actividad("Semana 6 - formativa", 7 * 5 + 1, 7 * 5 + 8),   # mié 23/12 -> mar 29/12
    actividad("Semana 6 - entrega", 7 * 5 + 4, 7 * 5 + 8),     # sáb 26/12 -> mar 29/12
    actividad("Semana 8 - examen", 7 * 7 + 4, 7 * 7 + 8),      # sáb 09/01 -> mar 12/01
]


class BaseReceso(unittest.TestCase):
    def setUp(self):
        f.cargar_recesos.cache_clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def escribir(self, contenido: str, encoding: str = "utf-8") -> Path:
        path = Path(self.tmp.name) / "recesos_academicos.csv"
        path.write_text(contenido, encoding=encoding)
        return path


class TestAjustarPorRecesos(BaseReceso):
    def setUp(self):
        super().setUp()
        self.recesos = f.recesos_del_nivel("Posgrado", f.cargar_recesos(self.escribir(CSV_RECESO)))

    def ajustar(self, fecha):
        return f._ajustar_por_recesos(pd.Timestamp(fecha), self.recesos).date().isoformat()

    def test_tres_semanas_completas_de_corrimiento(self):
        self.assertEqual(self.recesos[0].corrimiento, timedelta(weeks=3))

    def test_fecha_anterior_al_receso_no_se_mueve(self):
        self.assertEqual(self.ajustar("2026-12-22"), "2026-12-22")

    def test_sabado_dentro_del_receso_se_corre_tres_semanas(self):
        self.assertEqual(self.ajustar("2026-12-26"), "2027-01-16")

    def test_primer_dia_del_receso_cae_en_el_13_y_pasa_al_14(self):
        # 23/12 + 21 días = 13/01, que también es vacación.
        self.assertEqual(self.ajustar("2026-12-23"), "2027-01-14")

    def test_fecha_posterior_al_receso_tambien_se_corre(self):
        # Si no se corriera, quedaría antes que las semanas que sí se movieron.
        self.assertEqual(self.ajustar("2027-01-20"), "2027-02-10")


class TestCargarRecesos(BaseReceso):
    def test_sin_archivo_no_hay_recesos_pero_avisa(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            self.assertEqual(f.cargar_recesos(Path(self.tmp.name) / "no-existe.csv"), ())
        self.assertIn("sin recesos", salida.getvalue())

    def test_acepta_fechas_como_las_graba_excel(self):
        path = self.escribir("NIVEL DE ESTUDIO,INICIO,FIN,DESCRIPCION\n"
                             "posgrado,23/12/2026,13/01/2027,x\n", encoding="utf-8-sig")
        (receso,) = f.cargar_recesos(path)
        self.assertEqual((receso.nivel_estudio, receso.inicio, receso.fin),
                         ("Posgrado", pd.Timestamp("2026-12-23"), pd.Timestamp("2027-01-13")))

    def test_fin_anterior_a_inicio_se_rechaza(self):
        path = self.escribir("NIVEL DE ESTUDIO,INICIO,FIN\nPosgrado,2027-01-13,2026-12-23\n")
        with self.assertRaisesRegex(ValueError, "fila 2"):
            f.cargar_recesos(path)

    def test_receso_de_posgrado_no_aplica_a_pregrado(self):
        recesos = f.cargar_recesos(self.escribir(CSV_RECESO))
        self.assertEqual(f.recesos_del_nivel("Pregrado", recesos), [])


class TestCalcularFechasKO1(BaseReceso):
    def calcular(self, periodo=KO1):
        with patch.object(f, "cargar_plantilla_actividades", return_value=PLANTILLA):
            df = f.calcular_fechas_actividades(periodo, recesos_file=self.escribir(CSV_RECESO))
        return {r["nombre"]: (a_fecha_local(r["fecha_inicio"]).date().isoformat(),
                              a_fecha_local(r["fecha_fin"]).date().isoformat(),
                              r["ajuste_receso"])
                for _, r in df.iterrows()}

    def test_fechas_de_202730_KO1(self):
        fechas = self.calcular()
        self.assertEqual(fechas["Semana 5 - entrega"], ("2026-12-19", "2026-12-22", ""))
        self.assertEqual(fechas["Semana 6 - entrega"],
                         ("2027-01-16", "2027-01-19", "Corrido por receso: inicio y cierre"))
        # La única que abría el miércoles 23/12 cae en el 13/01 y pasa al 14/01.
        self.assertEqual(fechas["Semana 6 - formativa"][:2], ("2027-01-14", "2027-01-19"))
        self.assertEqual(fechas["Foro - Semana 5 y 6"],
                         ("2026-12-16", "2027-01-19", "Corrido por receso: cierre"))
        self.assertEqual(fechas["Semana 8 - examen"][:2], ("2027-01-30", "2027-02-02"))

    def test_ninguna_fecha_cae_en_vacaciones(self):
        for inicio, cierre, _ in self.calcular().values():
            for fecha in (inicio, cierre):
                self.assertFalse("2026-12-23" <= fecha <= "2027-01-13", fecha)

    def test_pregrado_no_se_corre(self):
        pregrado = replace(KO1, nivel_estudio="Pregrado")
        fechas = self.calcular(pregrado)
        self.assertEqual(fechas["Semana 6 - entrega"], ("2026-12-26", "2026-12-29", ""))


class ClienteFalso:
    def __init__(self, actividades):
        self.actividades = actividades

    def paginate(self, endpoint, **kwargs):
        return iter(self.actividades)


def lti(nombre, url):
    return {"id": hash(nombre) % 1000, "name": nombre, "points_possible": 0,
            "submission_types": ["external_tool"],
            "external_tool_tag_attributes": {"url": url}}


class TestHerramientasDelProfesor(unittest.TestCase):
    """Validación de módulo es una encuesta al docente: siempre va sin fecha,
    así que no debe salir como actividad 'que quedó sin fecha' en cada curso."""

    def test_se_excluyen_de_coincidencias_y_extras(self):
        actividades = [
            {"id": 1, "name": "Semana 5 - entrega", "unlock_at": None, "due_at": None, "lock_at": None},
            {"id": 2, "name": "Actividad sin plantilla"},
            lti("Validación de módulo", "https://academico.poligran.edu.co/encuesta/lticanvas?x=1"),
            # Se reconoce por la URL aunque el nombre esté escrito distinto.
            lti("Validación del módulo", "https://academico.poligran.edu.co/encuesta/lticanvas"),
            lti("Creación de preguntas", "https://academico.poligran.edu.co/pregunta/lticanvas"),
        ]
        df = pd.DataFrame([{"tipo": "Tarea", "nombre": "Semana 5 - entrega",
                            "fecha_inicio": "x", "fecha_fin": "y", "ajuste_receso": ""}])
        plan = f.planificar_fechas_curso(ClienteFalso(actividades), 1, df)
        self.assertEqual([c["actividad"] for c in plan.coincidencias], ["Semana 5 - entrega"])
        self.assertEqual(plan.extras, ["Actividad sin plantilla"])

    def test_otra_lti_no_se_excluye(self):
        self.assertFalse(f._es_herramienta_del_profesor(lti("Simulador", "https://plexin.example/lti")))
        self.assertFalse(f._es_herramienta_del_profesor({"name": "Validación de módulo"}))


if __name__ == "__main__":
    unittest.main()

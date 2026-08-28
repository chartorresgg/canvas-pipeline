"""Pruebas de canvas_toolkit.asignaturas y de la selección de cursos de
canvas_toolkit.cli.

Lo que se protege aquí es el emparejamiento entre el catálogo que mantiene
una persona a mano y los cursos reales de Canvas: que el filtro por código no
arrastre cursos vecinos ni aulas máster, que el archivo se deje leer venga de
Excel en español (punto y coma, Windows-1252) o de un .xlsx con varias hojas,
y que acotar la corrida a unos cursos elija exactamente esos.
"""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit import asignaturas as asig
from canvas_toolkit import cli
from canvas_toolkit.terms import PeriodoSeleccionado

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.xlsx"


def curso(sis, course_id=1, nombre="Curso"):
    return {"id": course_id, "sis_course_id": sis, "name": nombre}


class TestAcotarCursos(unittest.TestCase):
    """La selección fina de cursos: la red de seguridad antes de escribir."""

    def setUp(self):
        self.p1 = PeriodoSeleccionado(term_id="1327", etiqueta="202660-B1")
        self.p2 = PeriodoSeleccionado(term_id="1341", etiqueta="202680-FD2")
        self.plano = [
            (self.p1, {"id": 97270, "sis_course_id": "MYE-41220-202660-B1-10810"}),
            (self.p1, {"id": 101965, "sis_course_id": "MYE-41229-202660-B1-14930"}),
            (self.p2, {"id": 101996, "sis_course_id": "ECA-51094-202680-FD2-10873"}),
        ]

    def test_empareja_por_numero_de_lista(self):
        elegidos, faltan = cli.emparejar_cursos(self.plano, ["2"])
        self.assertEqual([c["id"] for _, c in elegidos], [101965])
        self.assertEqual(faltan, [])

    def test_empareja_por_id_de_canvas(self):
        elegidos, _ = cli.emparejar_cursos(self.plano, ["101996"])
        self.assertEqual([c["id"] for _, c in elegidos], [101996])

    def test_empareja_por_nrc(self):
        elegidos, _ = cli.emparejar_cursos(self.plano, ["14930"])
        self.assertEqual([c["id"] for _, c in elegidos], [101965])

    def test_reporta_lo_que_no_encuentra_sin_elegir_de_mas(self):
        elegidos, faltan = cli.emparejar_cursos(self.plano, ["97270", "99999"])
        self.assertEqual(faltan, ["99999"])
        self.assertEqual([c["id"] for _, c in elegidos], [97270])

    def test_no_repite_un_curso_pedido_dos_veces(self):
        # El mismo curso por su numero de lista y por su NRC: una sola vez.
        elegidos, _ = cli.emparejar_cursos(self.plano, ["1", "10810"])
        self.assertEqual([c["id"] for _, c in elegidos], [97270])

    def test_reagrupa_respetando_el_periodo_de_cada_curso(self):
        elegidos, _ = cli.emparejar_cursos(self.plano, ["101996", "97270"])
        seleccion = cli.reagrupar_cursos(elegidos)
        self.assertEqual([(p.term_id, [c["id"] for c in cs]) for p, cs in seleccion],
                         [("1341", [101996]), ("1327", [97270])])

    def test_nrc_de_ignora_los_sis_que_no_son_de_un_curso(self):
        self.assertEqual(asig.nrc_de({"sis_course_id": "MYE-41220-202660-B1-10810"}), "10810")
        self.assertEqual(asig.nrc_de({"sis_course_id": "AULA-MASTER-MYE-41220"}), "")
        self.assertEqual(asig.nrc_de({}), "")



class TestFiltradoDeCursos(unittest.TestCase):
    """El filtro por código: prefijo completo, nunca subcadena."""

    def test_selecciona_todos_los_nrc_de_la_asignatura(self):
        cursos = [
            curso("IPA-51176-202680-PL2-10092", 1),
            curso("IPA-51176-202680-T2-10719", 2),
            curso("DRE-41527-202660-B1-10391", 3),
        ]
        elegidos = asig.filtrar_cursos(cursos, [asig.Asignatura("IPA-51176", "")])
        self.assertEqual([c["id"] for c in elegidos], [1, 2])

    def test_no_arrastra_codigos_que_comparten_prefijo(self):
        # Con una búsqueda por subcadena, IPA-5117 se llevaría los tres.
        cursos = [
            curso("IPA-5117-202680-PL2-10001", 1),
            curso("IPA-51176-202680-PL2-10002", 2),
            curso("IPA-51170-202680-PL2-10003", 3),
        ]
        elegidos = asig.filtrar_cursos(cursos, [asig.Asignatura("IPA-5117", "")])
        self.assertEqual([c["id"] for c in elegidos], [1])

    def test_excluye_aulas_master(self):
        # IPA-51176-000000 no tiene NRC: es un aula máster sin estudiantes.
        cursos = [curso("IPA-51176-000000", 1), curso("IPA-51176-202680-PL2-10092", 2)]
        elegidos = asig.filtrar_cursos(cursos, [asig.Asignatura("IPA-51176", "")])
        self.assertEqual([c["id"] for c in elegidos], [2])

    def test_excluye_cursos_sin_sis(self):
        cursos = [{"id": 1, "name": "Sandbox"}, {"id": 2, "sis_course_id": None}]
        self.assertEqual(asig.filtrar_cursos(cursos, [asig.Asignatura("IPA-51176", "")]), [])

    def test_el_programa_es_parte_del_codigo(self):
        # 51176 existe como IPA-51176; un ECA-51176 no debe engancharlo.
        cursos = [curso("IPA-51176-202680-PL2-10092", 1)]
        self.assertEqual(asig.filtrar_cursos(cursos, [asig.Asignatura("ECA-51176", "")]), [])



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
        asignaturas = asig.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["IPA-51176"])

    def test_normaliza_mayusculas_y_espacios(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\n  ipa-51176 ,Materia,s\n")
        self.assertEqual(asig.cargar_asignaturas(path)[0].codigo, "IPA-51176")

    def test_descarta_codigos_mal_formados_sin_tumbar_el_resto(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\nIPA 51176,Mala,S\nDRE-41527,Buena,S\n")
        self.assertEqual([a.codigo for a in asig.cargar_asignaturas(path)], ["DRE-41527"])

    def test_acepta_punto_y_coma_de_excel_en_espanol(self):
        path = self._escribir("CODIGO;NOMBRE;ACTIVO\n"
                              "ECA-48801;HERRAMIENTAS PARA LA PRODUCTIVIDAD;S\n")
        asignaturas = asig.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["ECA-48801"])
        self.assertEqual(asignaturas[0].nombre, "HERRAMIENTAS PARA LA PRODUCTIVIDAD")

    def test_el_separador_se_decide_ignorando_los_comentarios(self):
        # Un comentario con comas no debe hacer creer que el archivo es CSV
        # de comas cuando los datos vienen con punto y coma.
        path = self._escribir("# ojo, aqui, hay, muchas, comas\n"
                              "CODIGO;NOMBRE;ACTIVO\nECA-48801;Materia;S\n")
        self.assertEqual([a.codigo for a in asig.cargar_asignaturas(path)], ["ECA-48801"])

    def test_acepta_windows_1252_de_excel(self):
        # "Guardar como CSV" en Excel no produce UTF-8: una tilde bastaba para
        # tumbar la carga con un UnicodeDecodeError.
        path = Path(self.tmp.name) / "latin.csv"
        path.write_bytes("CODIGO;NOMBRE;ACTIVO\nMYE-41229;MÉTODOS NUMÉRICOS;1\n"
                         .encode("cp1252"))
        asignaturas = asig.cargar_asignaturas(path)
        self.assertEqual([a.codigo for a in asignaturas], ["MYE-41229"])
        self.assertEqual(asignaturas[0].nombre, "MÉTODOS NUMÉRICOS")

    def test_utf8_con_acentos_no_se_corrompe(self):
        # El respaldo a cp1252 no debe activarse cuando el archivo sí es UTF-8:
        # cp1252 decodifica cualquier byte, así que leería "Ã‰" en vez de "É".
        path = Path(self.tmp.name) / "utf8.csv"
        path.write_bytes("CODIGO,NOMBRE,ACTIVO\nMYE-41229,MÉTODOS NUMÉRICOS,S\n"
                         .encode("utf-8"))
        self.assertEqual(asig.cargar_asignaturas(path)[0].nombre, "MÉTODOS NUMÉRICOS")

    def test_activo_admite_1_ademas_de_s(self):
        path = self._escribir("CODIGO;NOMBRE;ACTIVO\nECA-48801;Materia;1\n"
                              "DRE-41527;Otra;0\n")
        self.assertEqual([a.codigo for a in asig.cargar_asignaturas(path)], ["ECA-48801"])

    def test_falla_si_no_hay_ninguna_activa(self):
        path = self._escribir("CODIGO,NOMBRE,ACTIVO\nIPA-51176,Materia,N\n")
        with self.assertRaises(asig.AsignaturasNoEncontradas):
            asig.cargar_asignaturas(path)

    def test_falla_si_falta_el_archivo(self):
        with self.assertRaises(asig.AsignaturasNoEncontradas):
            asig.cargar_asignaturas(Path(self.tmp.name) / "no_existe.csv")


class TestCatalogoDelRepo(unittest.TestCase):
    """El archivo real, con sus dos hojas. Se salta si aún no está copiado."""

    def setUp(self):
        if not CATALOGO.is_file():
            self.skipTest(f"{CATALOGO.name} no está en esta máquina")

    def test_ambas_hojas_cargan_y_traen_codigos_validos(self):
        for hoja in ("asignaturas_subgrupos", "asignaturas_foros"):
            with self.subTest(hoja=hoja):
                lista = asig.cargar_asignaturas(CATALOGO, hoja)
                self.assertTrue(lista, f"{hoja} quedó vacía")
                self.assertTrue(all(asig.PATRON_CODIGO.match(a.codigo) for a in lista))

    def test_una_hoja_inexistente_dice_cuales_hay(self):
        with self.assertRaises(asig.AsignaturasNoEncontradas) as ctx:
            asig.cargar_asignaturas(CATALOGO, "hoja_que_no_existe")
        self.assertIn("asignaturas_foros", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

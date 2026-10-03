"""Pruebas del pipeline de provisioning contra una base DuckDB temporal.

Cubren tres fallos encontrados al revisar la carga del 18-ago-2026:

1. `--solo-cargar` elegía la "última" descarga por nombre de carpeta, y
   term_1331_… (descargada antes y vacía) ganaba a term_1328_….
2. Usuarios, períodos y cuentas llegan completos en cada descarga; cargar dos
   períodos juntos los anexaba dos veces y duplicaba las matrículas en los
   informes.
3. La carga reemplazaba tablas antes de comprobar que estuvieran todas: una
   descarga incompleta dejaba la base a medias.

Las pruebas de extremo a extremo ejecutan `main()` con el views.sql real, así
que también verifican que los informes cuentan bien después de cargar.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

import duckdb  # noqa: E402

from canvas_warehouse import provisioning  # noqa: E402
from canvas_warehouse.load import transaccion  # noqa: E402

# Cabeceras con las columnas que usa views.sql; el contenido es mínimo.
CSV = {
    "users.csv": "canvas_user_id,user_id,login_id,first_name,last_name,email,status\n"
                 "1,000101,ana,Ana,Ruiz,ana@x.co,active\n"
                 "2,000102,leo,Leo,Paz,leo@x.co,active\n"
                 "3,000103,eva,Eva,Gil,eva@x.co,active\n",
    "accounts.csv": "canvas_account_id,account_id,name,canvas_parent_id,status\n"
                    "10,FAC,Facultad,,active\n",
    "terms.csv": "canvas_term_id,term_id,name,start_date,end_date,status\n"
                 "100,T100,2026-2 PREGRADO,,,active\n"
                 "200,T200,2026-2 POSGRADO,,,active\n",
    "admins.csv": "canvas_user_id,role,status\n1,AccountAdmin,active\n",
}


def curso(curso_id, term_id):
    return ("canvas_course_id,course_id,short_name,long_name,canvas_account_id,"
            "canvas_term_id,status,start_date,end_date\n"
            f"{curso_id},C{curso_id},C{curso_id},X/Curso {curso_id},10,{term_id},active,,\n")


def matriculas(curso_id, filas):
    cuerpo = "".join(f"{curso_id},{u},{curso_id},{rol},active\n" for u, rol in filas)
    return "canvas_course_id,canvas_user_id,canvas_section_id,role,status\n" + cuerpo


def seccion(curso_id):
    return f"canvas_section_id,canvas_course_id,name,status\n{curso_id},{curso_id},S,active\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.raw = self.root / "data" / "warehouse" / "raw"
        self.db = self.root / "data" / "warehouse" / "canvas.duckdb"
        patcher = patch.object(provisioning, "find_project_root", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def descarga(self, nombre, archivos):
        carpeta = self.raw / nombre
        carpeta.mkdir(parents=True)
        for archivo, contenido in archivos.items():
            (carpeta / archivo).write_text(contenido, encoding="utf-8")
        return carpeta

    def periodo(self, nombre, curso_id, term_id, filas, globales=CSV):
        archivos = dict(globales)
        archivos["courses.csv"] = curso(curso_id, term_id)
        archivos["sections.csv"] = seccion(curso_id)
        archivos["enrollments.csv"] = matriculas(curso_id, filas)
        return self.descarga(nombre, archivos)

    def consultar(self, sql):
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()


class TestUltimaDescarga(Base):
    def test_elige_por_fecha_no_por_nombre(self):
        # 1331 se descargó a las 09:15 y 1328 a las 09:52: por nombre ganaba
        # 1331, que es justo la que estaba vacía.
        self.descarga("term_1331_20260818_091519", {})
        self.descarga("term_1328_20260818_095235", {})
        self.assertEqual(provisioning.ultima_descarga(self.root).name,
                         "term_1328_20260818_095235")

    def test_sin_descargas_devuelve_none(self):
        self.assertIsNone(provisioning.ultima_descarga(self.root))


class TestSeleccionarArchivos(Base):
    def test_tablas_globales_solo_de_la_descarga_mas_reciente(self):
        vieja = self.periodo("term_100_20260801_080000", 1, 100, [(1, "student")])
        nueva = self.periodo("term_200_20260802_080000", 2, 200, [(2, "student")])
        archivos = sorted(vieja.glob("*.csv")) + sorted(nueva.glob("*.csv"))

        elegidos = provisioning.seleccionar_archivos(archivos)
        usuarios = [a for a in elegidos if a.name == "users.csv"]
        cursos = [a for a in elegidos if a.name == "courses.csv"]

        self.assertEqual([a.parent for a in usuarios], [nueva])
        self.assertEqual(sorted(a.parent for a in cursos), sorted([vieja, nueva]))

    def test_global_ausente_en_la_nueva_se_toma_de_la_vieja(self):
        # La descarga de 1331 vino sin accounts.csv.
        vieja = self.periodo("term_100_20260801_080000", 1, 100, [(1, "student")])
        sin_cuentas = {k: v for k, v in CSV.items() if k != "accounts.csv"}
        nueva = self.periodo("term_200_20260802_080000", 2, 200, [(2, "student")],
                             globales=sin_cuentas)

        elegidos = provisioning.seleccionar_archivos(
            list(vieja.glob("*.csv")) + list(nueva.glob("*.csv")))
        cuentas = [a.parent for a in elegidos if a.name == "accounts.csv"]

        self.assertEqual(cuentas, [vieja])


class TestCargaDeExtremoAExtremo(Base):
    def test_dos_periodos_no_duplican_usuarios_ni_matriculas(self):
        self.periodo("term_100_20260801_080000", 1, 100,
                     [(1, "student"), (2, "teacher")])
        self.periodo("term_200_20260802_080000", 2, 200,
                     [(1, "student"), (3, "teacher")])

        codigo = provisioning.main(["--solo-cargar",
                                    "--carpeta", "term_100_20260801_080000",
                                    "--carpeta", "term_200_20260802_080000"])

        self.assertEqual(codigo, 0)
        self.assertEqual(self.consultar("SELECT count(*) FROM raw_users")[0][0], 3)
        self.assertEqual(self.consultar("SELECT count(*) FROM raw_terms")[0][0], 2)
        # Cuatro matrículas en total; con usuarios duplicados el join de
        # rpt_matriculas devolvía ocho.
        self.assertEqual(self.consultar("SELECT count(*) FROM rpt_matriculas")[0][0], 4)
        self.assertEqual(
            self.consultar("SELECT curso_id, estudiantes, docentes "
                           "FROM rpt_cursos_resumen ORDER BY curso_id"),
            [(1, 1, 1), (2, 1, 1)])

    def test_descarga_incompleta_no_toca_la_base(self):
        self.periodo("term_100_20260801_080000", 1, 100, [(1, "student")])
        self.assertEqual(provisioning.main(["--solo-cargar"]), 0)

        # Descarga posterior sin cursos ni cuentas: antes reemplazaba
        # raw_courses por una tabla vacía y fallaba después.
        sin_cuentas = {k: v for k, v in CSV.items() if k != "accounts.csv"}
        self.descarga("term_200_20260802_080000", sin_cuentas)

        self.assertEqual(provisioning.main(["--solo-cargar"]), 1)
        self.assertEqual(self.consultar("SELECT count(*) FROM raw_courses")[0][0], 1)

    def test_carpeta_inexistente_falla_sin_cargar(self):
        self.assertEqual(
            provisioning.main(["--solo-cargar", "--carpeta", "no_existe"]), 1)
        self.assertFalse(self.db.exists())

    def test_carpeta_sin_solo_cargar_se_rechaza(self):
        self.assertEqual(provisioning.main(["--carpeta", "x"]), 1)


class TestTransaccion(unittest.TestCase):
    def test_un_error_revierte_tablas_y_vistas(self):
        con = duckdb.connect()
        con.execute("CREATE TABLE t AS SELECT 1 AS x")

        with self.assertRaises(RuntimeError):
            with transaccion(con):
                con.execute("CREATE OR REPLACE TABLE t AS SELECT 99 AS x")
                con.execute("CREATE VIEW v AS SELECT * FROM t")
                raise RuntimeError("falla a mitad de la carga")

        self.assertEqual(con.execute("SELECT x FROM t").fetchall(), [(1,)])
        self.assertEqual(con.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name = 'v'"
        ).fetchone()[0], 0)

    def test_sin_error_confirma(self):
        con = duckdb.connect()
        with transaccion(con):
            con.execute("CREATE TABLE t AS SELECT 1 AS x")
        self.assertEqual(con.execute("SELECT x FROM t").fetchall(), [(1,)])


if __name__ == "__main__":
    unittest.main()

"""Pruebas de la capa warehouse: cliente de Reports (lanzar/esperar/descargar)
y cargador a DuckDB."""

import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_warehouse import SQL_DIR, ReporteError  # noqa: E402
from canvas_warehouse.__main__ import SUBCOMANDOS, main as cli_main  # noqa: E402
from canvas_warehouse.extract import CanvasReports  # noqa: E402
from canvas_warehouse.load import (  # noqa: E402
    cargar_csv,
    cargar_directorio,
    conectar,
    nombre_tabla,
)


class FakeClient:
    """CanvasClient mínimo: devuelve respuestas predefinidas y registra llamadas."""

    def __init__(self, get_responses=None, post_response=None):
        self._gets = list(get_responses or [])
        self._post = post_response
        self.posts = []

    def get(self, endpoint, params=None, operation=""):
        return self._gets.pop(0) if self._gets else None

    def post(self, endpoint, data=None, operation=""):
        self.posts.append((endpoint, data))
        return self._post


class TestLanzar(unittest.TestCase):
    def test_devuelve_id_y_serializa_parametros_anidados(self):
        client = FakeClient(post_response={"id": 99, "status": "created"})
        reports = CanvasReports(client=client, account_id="1")

        report_id = reports.lanzar("provisioning_csv",
                                   {"users": True, "enrollment_term_id": "1331"})

        self.assertEqual(report_id, 99)
        endpoint, data = client.posts[0]
        self.assertEqual(endpoint, "accounts/1/reports/provisioning_csv")
        # Canvas exige la forma parameters[clave] y booleanos como cadena.
        self.assertEqual(data["parameters[users]"], "true")
        self.assertEqual(data["parameters[enrollment_term_id]"], "1331")

    def test_sin_id_en_la_respuesta_lanza_error(self):
        reports = CanvasReports(client=FakeClient(post_response={"error": "nope"}),
                                account_id="1")
        with self.assertRaises(ReporteError):
            reports.lanzar("provisioning_csv")


class TestEsperar(unittest.TestCase):
    def test_devuelve_al_completarse(self):
        client = FakeClient(get_responses=[
            {"status": "running", "progress": 10},
            {"status": "complete", "progress": 100, "attachment": {"url": "u"}},
        ])
        reports = CanvasReports(client=client, account_id="1")
        with patch("canvas_warehouse.extract.time.sleep"):
            info = reports.esperar("provisioning_csv", 1, timeout=60)
        self.assertEqual(info["status"], "complete")

    def test_estado_fallido_lanza_error(self):
        client = FakeClient(get_responses=[{"status": "error", "message": "boom"}])
        reports = CanvasReports(client=client, account_id="1")
        with self.assertRaises(ReporteError) as ctx:
            reports.esperar("provisioning_csv", 1, timeout=60)
        self.assertIn("boom", str(ctx.exception))

    def test_timeout_lanza_error_en_vez_de_colgarse(self):
        # Siempre 'running': debe rendirse por timeout, nunca dar por bueno
        # un informe a medias.
        client = FakeClient(get_responses=[{"status": "running"}] * 50)
        reports = CanvasReports(client=client, account_id="1")
        with patch("canvas_warehouse.extract.time.sleep"):
            with self.assertRaises(ReporteError):
                reports.esperar("provisioning_csv", 1, timeout=0)


class TestDescargar(unittest.TestCase):
    def test_sin_adjunto_lanza_error(self):
        reports = CanvasReports(client=FakeClient(), account_id="1")
        with self.assertRaises(ReporteError):
            reports.descargar({"id": 5}, Path(tempfile.mkdtemp()))

    def test_zip_se_extrae_en_varios_csv(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as zf:
            zf.writestr("users.csv", "canvas_user_id,name\n1,Ana\n")
            zf.writestr("courses.csv", "canvas_course_id,long_name\n7,Curso\n")

        class FakeHTTP:
            status_code = 200
            content = buffer.getvalue()
            text = ""

        reports = CanvasReports(client=FakeClient(), account_id="1")
        destino = Path(tempfile.mkdtemp())
        with patch("canvas_warehouse.extract.requests.get", return_value=FakeHTTP()):
            archivos = reports.descargar(
                {"attachment": {"url": "https://files/x.zip", "filename": "x.zip"}},
                destino,
            )

        self.assertEqual([a.name for a in archivos], ["courses.csv", "users.csv"])


class TestLoader(unittest.TestCase):
    def test_nombre_tabla_recorta_sufijo_numerico(self):
        # Canvas parte las tablas grandes en enrollments_1.csv, _2.csv…:
        # todos los fragmentos deben caer en la misma tabla.
        self.assertEqual(nombre_tabla(Path("users.csv")), "raw_users")
        self.assertEqual(nombre_tabla(Path("enrollments_1.csv")), "raw_enrollments")
        self.assertEqual(nombre_tabla(Path("enrollments_12.csv")), "raw_enrollments")

    def test_carga_como_varchar_preserva_ceros_a_la_izquierda(self):
        tmp = Path(tempfile.mkdtemp())
        csv_path = tmp / "users.csv"
        csv_path.write_text("canvas_user_id,user_id\n1,000123\n", encoding="utf-8")

        con = conectar(tmp / "t.duckdb")
        try:
            cargar_csv(con, csv_path)
            valor = con.execute("SELECT user_id FROM raw_users").fetchone()[0]
        finally:
            con.close()

        # Si se infiriera como entero, "000123" se volvería 123 y dejaría de
        # casar con el mismo SIS ID en otras tablas.
        self.assertEqual(valor, "000123")

    def test_fragmentos_de_una_tabla_se_anexan(self):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "enrollments_1.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        (tmp / "enrollments_2.csv").write_text("a,b\n3,4\n", encoding="utf-8")

        con = conectar(tmp / "t.duckdb")
        try:
            resumen = cargar_directorio(con, sorted(tmp.glob("*.csv")))
        finally:
            con.close()

        self.assertEqual(resumen["raw_enrollments"], 2)


class TestPaquete(unittest.TestCase):
    """La estructura del paquete: que los .sql viajen con él y que cada
    subcomando apunte a un módulo con main(argv)."""

    def test_los_sql_estan_dentro_del_paquete(self):
        for nombre in ("views.sql", "sistema_evaluacion.sql"):
            self.assertTrue((SQL_DIR / nombre).is_file(), nombre)

    def test_cada_subcomando_tiene_main(self):
        from importlib import import_module
        for sub, (modulo, _) in SUBCOMANDOS.items():
            mod = import_module(f"canvas_warehouse.{modulo}")
            self.assertTrue(callable(getattr(mod, "main", None)), sub)

    def test_subcomando_desconocido_sale_con_error(self):
        with self.assertRaises(SystemExit):
            cli_main(["no-existe"])

    def test_help_del_subcomando_llega_al_modulo(self):
        # El --help debe ser el del subcomando, no el del despachador.
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            with self.assertRaises(SystemExit):
                cli_main(["provisioning", "--help"])
        self.assertIn("--solo-cargar", out.getvalue())


if __name__ == "__main__":
    unittest.main()

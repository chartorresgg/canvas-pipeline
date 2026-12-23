"""Pruebas de canvas_toolkit.docencia: profesor, correo y estudiantes activos.

Lo que se protege: que los estudiantes se cuenten por persona y solo los
activos (el `total_students` de Canvas suma invitados), y que el correo de
cada profesor quede en el mismo orden que su nombre.
"""

import os
import unittest

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit import docencia


class ClienteFalso:
    def __init__(self, profesores, estudiantes):
        self.profesores = profesores
        self.estudiantes = estudiantes
        self.params = []

    def paginate(self, endpoint, params=None, operation="", strict=True):
        self.params.append(params)
        if "TeacherEnrollment" in params["type[]"]:
            return list(self.profesores)
        return list(self.estudiantes)


class TestConsultarDocencia(unittest.TestCase):
    def test_profesores_con_correo_y_sin_repetir(self):
        cliente = ClienteFalso(
            profesores=[
                {"user_id": 1, "user": {"id": 1, "name": "Ana Ruiz", "email": "ana@poligran.edu.co"}},
                # La misma profesora en otra sección: una sola vez.
                {"user_id": 1, "user": {"id": 1, "name": "Ana Ruiz", "email": "ana@poligran.edu.co"}},
                {"user_id": 2, "user": {"id": 2, "name": "Luis Paz", "login_id": "lpaz"}},
            ],
            estudiantes=[])
        d = docencia.consultar_docencia(cliente, 10)
        self.assertEqual(d.profesor, "Ana Ruiz | Luis Paz")
        self.assertEqual(d.correo, "ana@poligran.edu.co | lpaz")

    def test_estudiantes_por_persona_y_solo_activos(self):
        cliente = ClienteFalso(profesores=[], estudiantes=[
            {"user_id": 5}, {"user_id": 5}, {"user_id": 6}])
        d = docencia.consultar_docencia(cliente, 10)
        self.assertEqual(d.estudiantes_activos, 2)
        estudiantes = [p for p in cliente.params if "StudentEnrollment" in p["type[]"]][0]
        self.assertEqual(estudiantes["state[]"], ["active"])

    def test_sin_profesor(self):
        d = docencia.consultar_docencia(ClienteFalso([], []), 10)
        self.assertEqual(d.como_columnas(), {"profesor": "Sin profesor asignado",
                                             "correo_profesor": "",
                                             "estudiantes_activos": 0})


if __name__ == "__main__":
    unittest.main()

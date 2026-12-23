"""Quién dicta un curso y cuántos estudiantes tiene.

Lo usan el censo de simuladores (inventario_aulas_master) y el script que
completa cualquier Excel con un ID de curso
(scripts/02_courses/03_aulas_master/agregar_profesores_estudiantes.py).

Por qué no basta con el include[] de la lista de cursos:
  - `teachers` trae el nombre pero NO el correo.
  - `total_students` cuenta matrículas activas E INVITADAS, así que no es
    el número de estudiantes que de verdad están dentro del curso.

Aquí se piden las matrículas: una llamada para los profesores (con el
correo) y una o más, paginadas, para los estudiantes activos.

Este módulo es solo datos: no imprime ni pregunta nada.
"""

from dataclasses import dataclass
from typing import Any, Dict, List

# Activas e invitadas: un profesor invitado que no ha aceptado sigue siendo el
# profesor asignado, y es a quien hay que escribirle.
ESTADOS_PROFESOR = ("active", "invited")

SIN_PROFESOR = "Sin profesor asignado"
SEPARADOR = " | "


@dataclass(frozen=True)
class Docencia:
    """Profesores y estudiantes de un curso."""
    profesores: List[str]
    correos: List[str]
    estudiantes_activos: int

    @property
    def profesor(self) -> str:
        return SEPARADOR.join(self.profesores) or SIN_PROFESOR

    @property
    def correo(self) -> str:
        return SEPARADOR.join(c for c in self.correos if c)

    def como_columnas(self) -> Dict[str, Any]:
        return {"profesor": self.profesor, "correo_profesor": self.correo,
                "estudiantes_activos": self.estudiantes_activos}


def consultar_docencia(client: Any, course_id: Any) -> Docencia:
    """Profesores (nombre y correo) y estudiantes activos de un curso.

    Los estudiantes se cuentan por usuario y no por matrícula: alguien
    matriculado en dos secciones del mismo curso es UN estudiante. Solo
    cuentan los activos: ni invitados, ni inactivos, ni finalizados.

    Los errores de la API se dejan subir: quien llama decide si un curso que
    no se pudo consultar se anota o detiene todo.
    """
    matriculas_profesor = client.paginate(
        f"courses/{course_id}/enrollments",
        params={"type[]": ["TeacherEnrollment"], "state[]": list(ESTADOS_PROFESOR),
                "include[]": ["email"], "per_page": 100},
        operation=f"Profesores del curso {course_id}")
    vistos, nombres, correos = set(), [], []
    for matricula in matriculas_profesor:
        usuario = matricula.get("user") or {}
        clave = usuario.get("id") or matricula.get("user_id")
        if clave in vistos:
            continue
        vistos.add(clave)
        nombres.append(str(usuario.get("name") or usuario.get("sortable_name")
                           or "(sin nombre)").strip())
        correos.append(str(usuario.get("email") or usuario.get("login_id") or "").strip())

    matriculas_estudiante = client.paginate(
        f"courses/{course_id}/enrollments",
        params={"type[]": ["StudentEnrollment"], "state[]": ["active"], "per_page": 100},
        operation=f"Estudiantes del curso {course_id}")
    estudiantes = {m.get("user_id") for m in matriculas_estudiante if m.get("user_id")}

    return Docencia(profesores=nombres, correos=correos,
                    estudiantes_activos=len(estudiantes))

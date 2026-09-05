"""Matrícula temporal con el rol Operador, para operaciones que el token no
puede hacer por sí solo.

El token de la cuenta puede leer casi todo, pero varias operaciones de
edición dentro de un curso están cerradas a nivel de cuenta y solo se abren
con una matrícula en el curso. Verificado contra la API:

    permiso                     sin matrícula   con Operador activo
    manage_groups_add           True            True
    manage_groups_delete        False           True
    read_rubrics                False           True
    manage_rubrics              False           True
    manage_course_content_edit  True            True

La matrícula tiene que quedar en estado `active`: una invitación sin aceptar
(`invited`) no concede los permisos, cosa que se comprobó en un curso donde
la matrícula quedó a medias.

El patrón de uso es siempre el mismo: leer y planificar sin matrícula, y
abrir la matrícula solo alrededor de la escritura de cada curso, en un
try/finally, para que la ventana dure segundos. Lo que se crea se anota en un
diario en disco ANTES de llamar a la API, así que un corte a mitad deja
rastro para limpiarlo después.

CONCURRENCIA ENTRE PROCESOS: el diario lo pueden compartir dos corridas del
mismo script a la vez. Un lock de hilos no basta —son procesos distintos—,
así que cada escritura toma un lock de archivo (un .lock creado en exclusiva)
y RELEE el diario antes de reescribirlo, fusionando lo que la otra corrida
haya anotado entretanto. Sin eso, la segunda corrida guardaba su copia en
memoria encima de la del disco y borraba del diario las matrículas de la
primera, que quedaban activas sin rastro de en qué cursos.

Esto es un apaño mientras Ilumno concede los permisos a nivel de cuenta.
"""

import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from .client import CanvasAPIError, CanvasClient

# Espera máxima por el candado del diario antes de continuar sin él, y pausa
# entre reintentos. Una escritura del diario dura milisegundos: 10s solo se
# agotan si el proceso que lo tenía murió y dejó el .lock huérfano.
ESPERA_LOCK_MAX = 10.0
ESPERA_LOCK_REINTENTO = 0.05

# Rol personalizado de la cuenta, derivado de TeacherEnrollment. El id va
# fijo porque el token no puede leer accounts/{id}/roles (403) y no hay forma
# de resolverlo por nombre; se descubrió mirando users/self/enrollments.
ROLE_OPERADOR_ID = 35
ROLE_OPERADOR_NOMBRE = "Operador"


class DiarioMatriculas:
    """Registro en disco de las matrículas de Operador creadas por un script.

    Se escribe ANTES de llamar a la API (con enrollment_id en null) y se
    completa con el id al volver. Ese orden es el que hace útil el diario: si
    el proceso muere entre el POST y la respuesta, la entrada ya existe y la
    limpieza puede ir a buscar la matrícula al curso.

    El archivo se reescribe entero en cada cambio (son decenas de entradas,
    no miles) y de forma atómica, para que un corte no lo deje truncado.
    """

    def __init__(self, path: Path, avisar=None):
        self.path = Path(path)
        self.avisar = avisar or (lambda mensaje: None)
        self._lock = threading.Lock()
        self.pendientes: List[dict] = self._leer()

    def _leer(self) -> List[dict]:
        if not self.path.is_file():
            return []
        try:
            datos = json.loads(self.path.read_text(encoding="utf-8"))
            return list(datos.get("pendientes", []))
        except (json.JSONDecodeError, OSError, AttributeError):
            self.avisar(f"El diario de matrículas ({self.path.name}) está ilegible; "
                        "se empieza uno nuevo.")
            return []

    @staticmethod
    def _clave(entrada: dict) -> tuple:
        """Identidad de una entrada entre procesos.

        No se puede usar `entrada in lista`: la otra corrida tiene otro objeto,
        y si ya confirmó su enrollment_id el dict tampoco es igual. El curso
        más el instante de creación sí identifican la anotación."""
        return (entrada.get("course_id"), entrada.get("creado"))

    @contextmanager
    def _lock_archivo(self):
        """Exclusión entre PROCESOS mientras se relee y reescribe el diario.

        El candado es un archivo creado con O_EXCL, que es atómico en Windows
        y en POSIX. Si el proceso que lo tenía murió, el .lock queda huérfano y
        bloquearía a todos para siempre; por eso se ignora pasado
        ESPERA_LOCK_MAX y se continúa: perder la exclusión un instante es mucho
        menos grave que dejar el proceso colgado sin poder anotar nada.
        """
        candado = self.path.with_suffix(".json.lock")
        candado.parent.mkdir(parents=True, exist_ok=True)
        limite = time.monotonic() + ESPERA_LOCK_MAX
        adquirido = False
        while time.monotonic() < limite:
            try:
                descriptor = os.open(str(candado), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(descriptor)
                adquirido = True
                break
            except FileExistsError:
                time.sleep(ESPERA_LOCK_REINTENTO)
        if not adquirido:
            self.avisar(f"El candado del diario ({candado.name}) lleva más de "
                        f"{ESPERA_LOCK_MAX:g}s ocupado; se continúa sin él.")
        try:
            yield
        finally:
            if adquirido:
                try:
                    candado.unlink()
                except OSError:
                    pass

    def _guardar_fusionando(self, aplicar) -> None:
        """Relee el diario del disco, aplica `aplicar` sobre él y lo reescribe.

        Releer es lo que evita pisar a la otra corrida: entre que este proceso
        arrancó y guarda ahora, la otra pudo anotar matrículas suyas, y
        volcar la copia en memoria las borraría del archivo.
        """
        with self._lock, self._lock_archivo():
            en_disco = self._leer()
            mias = {self._clave(e) for e in self.pendientes}
            ajenas = [e for e in en_disco if self._clave(e) not in mias]

            aplicar()

            self.path.parent.mkdir(parents=True, exist_ok=True)
            parcial = self.path.with_suffix(".json.parcial")
            parcial.write_text(
                json.dumps({"actualizado": datetime.now().isoformat(timespec="seconds"),
                            "pendientes": ajenas + self.pendientes},
                           indent=2, ensure_ascii=False),
                encoding="utf-8")
            parcial.replace(self.path)

    def anotar(self, course_id: int, sis: str) -> dict:
        entrada = {"course_id": int(course_id), "sis": sis, "enrollment_id": None,
                   "creado": datetime.now().isoformat(timespec="seconds")}
        self._guardar_fusionando(lambda: self.pendientes.append(entrada))
        return entrada

    def confirmar_id(self, entrada: dict, enrollment_id: Optional[int]) -> None:
        def aplicar():
            entrada["enrollment_id"] = enrollment_id
        self._guardar_fusionando(aplicar)

    def cerrar(self, entrada: dict) -> None:
        def aplicar():
            if entrada in self.pendientes:
                self.pendientes.remove(entrada)
        self._guardar_fusionando(aplicar)


class Matriculador:
    """Alta y baja del rol Operador en un curso, con diario y sin efectos
    colaterales sobre matrículas ajenas al script."""

    def __init__(self, client: CanvasClient, user_id: int, diario: DiarioMatriculas,
                 dry_run: bool = False, activo: bool = True):
        self.client = client
        self.user_id = user_id
        self.diario = diario
        self.dry_run = dry_run
        # Interruptor para el día que los permisos lleguen a nivel de cuenta:
        # con activo=False el script funciona igual y no toca ninguna matrícula.
        self.activo = activo

    def matricula_previa(self, course_id: int) -> Optional[dict]:
        """La matrícula que el usuario YA tenía en el curso, si la hay.

        Es la comprobación que impide que el script retire al final algo que
        no creó: el usuario tiene más de cien matrículas activas, alguna como
        Operador, y desmatricularlo de un curso donde trabaja de verdad sería
        un daño silencioso."""
        matriculas = self.client.get(
            f"courses/{course_id}/enrollments",
            params={"user_id": self.user_id, "state[]": "active"},
            operation=f"Consultar matrícula propia en el curso {course_id}",
        ) or []
        return matriculas[0] if matriculas else None

    def entrar(self, course_id: int, sis: str = "",
               forzar: bool = False) -> Tuple[Optional[dict], str]:
        """Matricula como Operador si hace falta.

        Devuelve (entrada del diario, motivo). La entrada es None cuando no se
        creó nada — porque ya estaba matriculado o porque es simulación — y en
        ese caso `salir` no tiene nada que retirar.

        `forzar` salta el interruptor `activo` para las operaciones que no
        funcionan sin matrícula: el token crea grupos sin estar matriculado,
        pero BORRARLOS devuelve 403 (ver la tabla de permisos de arriba). No
        salta ninguna otra salvaguarda: el diario, la comprobación de matrícula
        previa y el retiro siguen igual.
        """
        if not self.activo and not forzar:
            return None, "matrícula de Operador desactivada"

        previa = self.matricula_previa(course_id)
        if previa is not None:
            return None, f"ya estaba matriculado (rol {previa.get('role', '?')}), no se toca"

        if self.dry_run:
            return None, "simulación: no se matricula"

        entrada = self.diario.anotar(course_id, sis)
        respuesta = self.client.post(
            f"courses/{course_id}/enrollments",
            data={
                "enrollment[user_id]": self.user_id,
                "enrollment[role_id]": ROLE_OPERADOR_ID,
                # Tiene que ser 'active': una invitación sin aceptar no
                # concede los permisos que se vienen a buscar.
                "enrollment[enrollment_state]": "active",
                # Sin esto Canvas manda un correo de "te han añadido a un
                # curso" por cada curso del lote.
                "enrollment[notify]": "false",
            },
            operation=f"Matricular Operador en el curso {course_id}",
        )
        if not respuesta or not respuesta.get("id"):
            self.diario.cerrar(entrada)
            raise CanvasAPIError(endpoint=f"courses/{course_id}/enrollments",
                                 operation="Matricular Operador",
                                 body="Canvas no devolvió la matrícula creada")

        self.diario.confirmar_id(entrada, int(respuesta["id"]))
        return entrada, f"matriculado como {ROLE_OPERADOR_NOMBRE} (id {respuesta['id']})"

    def salir(self, course_id: int, entrada: Optional[dict]) -> str:
        """Retira la matrícula creada por `entrar`. Nunca toca otra cosa.

        Se usa task=delete y no task=conclude: una matrícula técnica de un
        robot no debe dejar un rastro "concluido" en la lista de Personas del
        curso, y no hay calificaciones que preservar.
        """
        if entrada is None:
            return ""
        enrollment_id = entrada.get("enrollment_id")
        if enrollment_id is None:
            return "no se pudo retirar: la matrícula quedó sin id (revisa el diario)"

        respuesta = self.client.delete(
            f"courses/{course_id}/enrollments/{enrollment_id}",
            params={"task": "delete"},
            operation=f"Retirar Operador del curso {course_id}",
        )
        if respuesta and respuesta.get("success"):
            self.diario.cerrar(entrada)
            return "matrícula retirada"
        return (f"⚠️ NO se pudo retirar la matrícula {enrollment_id}; "
                "queda anotada en el diario para limpiarla luego")

    def sesion(self, course_id: int, sis: str = ""):
        """Contexto que matricula al entrar y retira siempre al salir.

        Pensado para envolver la escritura de UN curso:

            with matriculador.sesion(course_id, sis) as nota:
                ...escrituras...

        El retiro va en el finally porque el peor final posible no es que
        falle una escritura, sino que el script se caiga a mitad y deje al
        usuario matriculado en un curso de producción.
        """
        return _SesionOperador(self, course_id, sis)


class _SesionOperador:
    def __init__(self, matriculador: Matriculador, course_id: int, sis: str):
        self.matriculador = matriculador
        self.course_id = course_id
        self.sis = sis
        self.entrada: Optional[dict] = None
        self.nota = ""

    def __enter__(self) -> "_SesionOperador":
        self.entrada, self.nota = self.matriculador.entrar(self.course_id, self.sis)
        return self

    def __exit__(self, *excepcion) -> bool:
        nota = self.matriculador.salir(self.course_id, self.entrada)
        if nota:
            self.nota = f"{self.nota}; {nota}"
        return False


def limpiar_matriculas_pendientes(client: CanvasClient, user_id: int,
                                  diario: DiarioMatriculas,
                                  confirmar_con=None, imprimir=print) -> None:
    """Retira las matrículas que quedaron abiertas por una corrida anterior.

    Las entradas sin enrollment_id (el proceso murió entre el POST y la
    respuesta) se resuelven preguntándole al curso qué matrícula de Operador
    tiene ese usuario, en vez de darlas por perdidas.
    """
    if not diario.pendientes:
        imprimir("  ✅ No hay ninguna pendiente: no quedaste matriculado en ningún "
                 "curso por este script.")
        return

    imprimir(f"  Hay {len(diario.pendientes)} matrícula(s) sin retirar:")
    for entrada in diario.pendientes:
        imprimir(f"    curso {entrada['course_id']} ({entrada.get('sis') or 's/ SIS'}) "
                 f"· matrícula {entrada.get('enrollment_id') or 'sin id'} "
                 f"· desde {entrada.get('creado', '?')}")

    if confirmar_con and not confirmar_con("\n¿Retirarlas todas ahora?"):
        imprimir("  Se dejan como están.")
        return

    retiradas, fallidas = 0, 0
    for entrada in list(diario.pendientes):
        course_id = entrada["course_id"]
        enrollment_id = entrada.get("enrollment_id")

        if enrollment_id is None:
            matriculas = client.get(
                f"courses/{course_id}/enrollments",
                params={"user_id": user_id, "state[]": "active"},
                operation=f"Buscar matrícula huérfana en el curso {course_id}",
            ) or []
            propias = [m for m in matriculas if m.get("role_id") == ROLE_OPERADOR_ID]
            if not propias:
                imprimir(f"  ℹ️  Curso {course_id}: no hay matrícula de Operador; "
                         "la entrada se cierra.")
                diario.cerrar(entrada)
                continue
            enrollment_id = propias[0]["id"]

        respuesta = client.delete(
            f"courses/{course_id}/enrollments/{enrollment_id}", params={"task": "delete"},
            operation=f"Retirar Operador del curso {course_id}",
        )
        if respuesta and respuesta.get("success"):
            diario.cerrar(entrada)
            retiradas += 1
            imprimir(f"  ✅ Curso {course_id}: matrícula retirada.")
        else:
            fallidas += 1
            imprimir(f"  ❌ Curso {course_id}: no se pudo retirar la matrícula "
                     f"{enrollment_id}.")

    imprimir(f"\n  {retiradas} retirada(s), {fallidas} con error.")

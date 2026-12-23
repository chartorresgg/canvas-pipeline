#!/usr/bin/env python3
"""
Creación y mantenimiento de SUBGRUPOS de trabajo en los cursos de Canvas.

Lo que en la página de Personas se ve como una PESTAÑA es un group_category
de Canvas, y los subgrupos que viven dentro son groups:

    Curso ── group_category "SUBGRUPOS"      <- la pestaña
              ├── group "SUBGRUPOS 1"        <- el subgrupo
              │     └── memberships: user_id, user_id, ...
              └── group "SUBGRUPOS 2"

El script escribe en Canvas mediante cuatro operaciones, que son cuatro
opciones distintas del menú (las demás solo leen e informan):

  1. CREAR      Crea la pestaña SUBGRUPOS y reparte a TODOS los estudiantes
                matriculados en ese momento. Solo actúa si la pestaña no
                existe todavía; si ya está, manda a la fase 2 en vez de
                duplicarla.
  2. DISTRIBUIR Toma a los estudiantes que se matricularon DESPUÉS y los
                acomoda sin mover a nadie de su subgrupo actual.
  3. RENOMBRAR  Lleva una pestaña que ya existe —la que armó el docente con
                sus propios nombres— y sus grupos a la nomenclatura
                SUBGRUPOS / SUBGRUPOS 1, 2, 3... CONSERVANDO la distribución:
                los mismos grupos, la misma gente dentro, otro nombre. Es la
                operación más barata (N+1 PUT, sin mover membresías) y la
                única reversible, pero solo si se guardaron los nombres
                originales: por eso también escribe un respaldo previo,
                con el nombre viejo y el nuevo de cada subgrupo.
  4. ELIMINAR   Borra pestañas enteras con sus grupos y sus membresías. Es la
                ÚNICA operación irreversible del script, y la única que además
                del respaldo exige una confirmación escrita; ver el bloque de
                `ejecutar_borrado`.

El reparto lo ejecutan los coordinadores de facultad, no este equipo, así que
la opción 6 exporta el pendiente en el formato que ellos reciben: URL del
curso, NRC, código de materia, facultad y nombre del estudiante, con una hoja
por facultad para reenviarlo sin filtrar a mano. La facultad sale de la
columna FACULTAD del catálogo de asignaturas.

La opción 7 arma el cuerpo del correo con el que se les envía ese informe: el
texto es fijo y solo cambian el ingreso y la tabla de conteos. Se deja en un
.html junto al Excel para abrirlo, copiarlo y pegarlo en Outlook con la tabla
intacta. El script no envía correos: el "nuevo Outlook" no admite
automatización, y el envío queda en manos de quien revisa el mensaje.

Un curso puede tener VARIAS pestañas de grupos, y el estado las lee todas
(ver `Pestana`). Las fases 1 y 2 solo miran la que se llama SUBGRUPOS —a la
que el estado llama "canónica"—, mientras que renombrar, eliminar e informar
trabajan sobre cualquiera: son justamente las pestañas ajenas las que hay que
poder listar, estandarizar o quitar.

Reglas de reparto (ver `repartir` y `planificar_distribucion`):

  - Máximo 5 por subgrupo, mínimo 3, tope duro de 6 al recibir nuevos.
  - El reparto inicial usa techo(N/5) subgrupos repartidos parejo: con 13
    estudiantes salen 5-4-4, no 5-5-3. La forma pareja tiene una propiedad
    que ahorra casos especiales: para N>=6 NUNCA produce un subgrupo por
    debajo de 3.
  - Un curso con 1 o 2 estudiantes recibe igualmente su SUBGRUPOS 1; no hay
    reparto posible que cumpla el mínimo y dejarlo sin pestaña sería peor.
  - Al distribuir nuevos: primero se rellenan las vacantes de los subgrupos
    existentes (hasta 5, del más pequeño hacia arriba); con lo que sobre, si
    son 3 o más se abren subgrupos nuevos, y si son 1 o 2 entran en los
    existentes hasta dejarlos en 6.

El reparto es ALEATORIO pero reproducible: la semilla sale del course_id y
la lista se ordena por user_id antes de mezclar. Sin ese orden previo, dos
corridas podrían recibir a los estudiantes en distinto orden desde Canvas y
la simulación dejaría de predecir la ejecución real, que es justamente para
lo que sirve.

PERMISOS — matrícula temporal como Operador
-------------------------------------------
Lo comprobado contra la API con el token actual (curso 96855, sin matrícula):

    GET  cursos / estudiantes / grupos      200   lee sin matrícula
    POST group_categories                   200   CREA sin matrícula
    PUT  group_categories/{id}              200   renombra sin matrícula
    POST group_categories/{id}/groups       200   crea subgrupos sin matrícula
    DELETE group_categories/{id}            403   sin matrícula
    DELETE groups/{id}                      403   sin matrícula

O sea: el token ya puede crear todo lo que este script necesita sin
matricularse, pero no puede borrar. El permiso que falta es
manage_groups_delete, y CON UNA MATRÍCULA ACTIVA DE OPERADOR sí lo tiene
(comprobado consultando courses/{id}/permissions en cursos donde el usuario
ya es Operador: manage_groups_delete pasa a true). La primera medición dijo
lo contrario porque se hizo en un curso donde la matrícula quedó en estado
'invited', y una invitación sin aceptar no concede permisos.

Se mantiene el ciclo de matriculación porque así se pidió y porque no estorba
(verificado de punta a punta: alta con role_id 35, operación, baja con
task=delete). Para desactivarlo basta poner MATRICULAR_OPERADOR = False.

Consecuencia práctica: crear y renombrar funcionan con o sin matrícula, pero
BORRAR exige la de Operador (DELETE devuelve 403 sin ella). Por eso la opción
de eliminar la fuerza con `entrar(..., forzar=True)` aunque MATRICULAR_OPERADOR
esté en False: es la única operación que no puede prescindir de ella. Si aun
matriculado siguiera dando 403, el permiso manage_groups_delete no está en el
rol y hay que pedirlo; el informe de borrado lo dice con esas palabras.

La simulación no es un adorno: para crear es la oportunidad de ver el reparto
antes de aplicarlo, y para borrar es la de comprobar QUÉ pestañas entran en la
lista antes de que desaparezcan.

Cada curso se procesa así:

    leer y planificar (sin matrícula) -> matricular -> escribir -> retirar

La ventana en la que el usuario aparece dentro del curso dura lo que tardan
sus escrituras, no toda la corrida. La simulación no matricula en nada.

Dos salvaguardas que no son opcionales:

  - Solo se retira lo que este script matriculó, identificado por su
    enrollment_id. Una matrícula previa (el usuario ya tiene más de cien) no
    se toca ni al entrar ni al salir.
  - Cada matrícula queda anotada en un diario en disco ANTES de crearse. Si
    el proceso muere a mitad de lote, la opción "Limpiar matrículas" del menú
    sabe exactamente en qué cursos quedó dentro. Sin ese diario, un corte de
    red deja al usuario matriculado en decenas de cursos sin rastro de
    cuáles.

Los cursos se eligen por una de tres vías (opción 7 del menú), y lo que venga
después —leer, planificar, escribir, informar— no distingue de cuál salieron:

  a) POR CATÁLOGO. Por PERIODO (contra data/00_terms/terms_power_bi.csv,
     igual que 03_informe_actividades.py) y por ASIGNATURA (contra
     data/00_asignaturas/asignaturas_subgrupos.xlsx, hoja
     'asignaturas_subgrupos'; se admite el .csv heredado). Un código de
     asignatura como IPA-51176 selecciona todos los cursos del periodo cuyo
     sis_course_id sea IPA-51176-<INGRESO>-<NRC>: cada NRC es un curso
     independiente en Canvas y lleva su propia pestaña con su propia
     numeración desde 1. Las aulas máster (sis_course_id sin NRC, como
     IPA-51176-000000) quedan fuera por construcción.

  b) POR ID DE CURSO, pegando los ID separados por coma. Es el número que
     sale en la URL (.../courses/96855/...) y también se acepta la URL
     entera, que es lo que se copia del navegador.

  c) DESDE UN ARCHIVO CON ID SIS (.xlsx o .csv), una fila por curso. La
     columna se reconoce como ID_SIS, SIS_ID, sis_course_id o CANVAS, y si
     no hay encabezado se toma la primera columna.

Las vías (b) y (c) existen para el encargo suelto —"crea los subgrupos en
estos tres cursos"— que no pasa por el catálogo de asignaturas: un curso
pedido a mano no tiene por qué estar en él. Ninguna de las dos pregunta el
periodo: se toma del enrollment_term_id que devuelve Canvas para cada curso
(en (c) además va dentro del propio ID SIS), y se traduce a su INGRESO
contra el CSV de periodos solo para que los informes salgan con la etiqueta
legible. Un ID que no resuelve se avisa y se descarta; los demás siguen, que
es lo contrario de perder nueve cursos buenos por un dígito de más.

Cada corrida escribe un Excel consolidado en data/03_users/subgrupos/.
"""

import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from math import ceil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit.io_utils import find_project_root
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.io_utils import generate_timestamp
from canvas_toolkit.terms import PeriodoSeleccionado, cargar_terms
from canvas_toolkit.asignaturas import (
    Asignatura, AsignaturasNoEncontradas, cargar_asignaturas, codigo_de,
    nrc_de,
)
from canvas_toolkit.cli import (
    Seleccion, confirmar, preguntar_modo, seleccionar_cursos_libre,
)
from canvas_toolkit.operador import (
    DiarioMatriculas, Matriculador,
    limpiar_matriculas_pendientes as _limpiar,
)

init(autoreset=True)

BAR = "─" * 62
RAIZ = find_project_root(__file__)
OUTPUT_DIR = RAIZ / "data" / "03_users" / "subgrupos"
CATALOGO = RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.xlsx"
CATALOGO_CSV = RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.csv"
HOJA_ASIGNATURAS = "asignaturas_subgrupos"
DIARIO_MATRICULAS = OUTPUT_DIR / "matriculas_pendientes.json"

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID

# Interruptor del ciclo matricular -> escribir -> retirar. Está en True porque
# es lo pedido mientras Ilumno no amplíe los permisos de la cuenta, aunque el
# diagnóstico (opción 7) mostró que el token ya crea grupos sin matricularse.
# En False, el script solo lee y escribe con los permisos que ya tiene: ahorra
# dos llamadas por curso y elimina de raíz el riesgo de matrículas huérfanas.
MATRICULAR_OPERADOR = True

# El nombre de la pestaña va en plural y el de cada subgrupo también
# ("SUBGRUPOS 1"), tal como se pidió. Canvas ordena los grupos
# alfabéticamente, así que a partir de 10 subgrupos la pestaña los muestra
# como 1, 10, 11, 2...; la numeración interna es correcta igual.
NOMBRE_CATEGORIA = "SUBGRUPOS"
PREFIJO_GRUPO = "SUBGRUPOS"

TAMANO_MAXIMO = 5   # tope normal de un subgrupo
TAMANO_MINIMO = 3   # por debajo de esto no se abre un subgrupo nuevo
TAMANO_TOPE = 6     # tope duro al absorber estudiantes sueltos

HILOS_LECTURA = 6   # el pool HTTP de CanvasClient es de 20 conexiones


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def repartir(cantidad: int, maximo: int = TAMANO_MAXIMO) -> List[int]:
    """Tamaños de los subgrupos para `cantidad` estudiantes, repartidos parejo.

    Se abren techo(cantidad/maximo) subgrupos y se reparte lo más equitativo
    posible: 13 estudiantes dan 5-4-4, no 5-5-3.

    Lo pareja que sale la partición es lo que hace innecesario un caso
    especial para el mínimo de 3: como el número de subgrupos es el menor
    posible, para cantidad>=6 el subgrupo más chico nunca baja de 3. Con 1 o
    2 estudiantes sale un único subgrupo de ese tamaño, que es lo acordado.
    """
    if cantidad <= 0:
        return []
    grupos = ceil(cantidad / maximo)
    base, resto = divmod(cantidad, grupos)
    # Los `resto` primeros llevan uno más: así los tamaños quedan ordenados de
    # mayor a menor y SUBGRUPOS 1 es siempre el más grande.
    return [base + 1] * resto + [base] * (grupos - resto)


def _rellenar(tamanos: Sequence[int], pendientes: int, tope: int) -> Tuple[List[int], int]:
    """Reparte `pendientes` de uno en uno sobre los subgrupos con vacante,
    empezando siempre por el más pequeño. Devuelve (añadidos, sobrante).

    De uno en uno y no llenando el primero hasta el tope a propósito: así los
    tamaños se emparejan en vez de dejar un subgrupo en 5 y otro en 3.
    """
    anadidos = [0] * len(tamanos)
    while pendientes > 0:
        candidatos = [i for i in range(len(tamanos)) if tamanos[i] + anadidos[i] < tope]
        if not candidatos:
            break
        # El desempate por índice mantiene el resultado reproducible cuando
        # varios subgrupos tienen el mismo tamaño.
        elegido = min(candidatos, key=lambda i: (tamanos[i] + anadidos[i], i))
        anadidos[elegido] += 1
        pendientes -= 1
    return anadidos, pendientes


@dataclass
class PlanReparto:
    """Qué hacer con los estudiantes nuevos, en número de cupos."""
    anadidos: List[int] = field(default_factory=list)      # por subgrupo existente
    nuevos: List[int] = field(default_factory=list)        # tamaños de los subgrupos a crear
    excepcion: str = ""                                    # subgrupo fuera de regla

    @property
    def total(self) -> int:
        return sum(self.anadidos) + sum(self.nuevos)


def planificar_distribucion(tamanos: Sequence[int], nuevos: int) -> PlanReparto:
    """Acomoda `nuevos` estudiantes sobre unos subgrupos ya existentes.

    El orden de las reglas importa:

      1. Rellenar vacantes hasta 5, del subgrupo más pequeño hacia arriba.
      2. Si sobran 3 o más, abrir subgrupos nuevos con reparto parejo.
      3. Si sobran 1 o 2, meterlos en los existentes hasta dejarlos en 6.
      4. Si aun así sobran (todos en el tope de 6), abrir un subgrupo por
         debajo del mínimo y marcarlo como excepción para revisión manual.

    Ejemplos: [3,3] + 4 -> 4-4 (solo vacantes); [5,3] + 4 -> 6-6;
    [5,5,5] + 7 -> 5-5-5 más dos nuevos de 4 y 3.
    """
    if nuevos <= 0:
        return PlanReparto(anadidos=[0] * len(tamanos))

    anadidos, sobrante = _rellenar(tamanos, nuevos, TAMANO_MAXIMO)

    if sobrante >= TAMANO_MINIMO:
        return PlanReparto(anadidos=anadidos, nuevos=repartir(sobrante))

    if sobrante:
        efectivos = [t + a for t, a in zip(tamanos, anadidos)]
        extra, sobrante = _rellenar(efectivos, sobrante, TAMANO_TOPE)
        anadidos = [a + e for a, e in zip(anadidos, extra)]

    if sobrante:
        # Sin subgrupos previos esto no es una anomalía sino la creación
        # inicial de un curso con uno o dos estudiantes (regla acordada).
        excepcion = ""
        if tamanos:
            excepcion = (f"{sobrante} estudiante(s) en un subgrupo nuevo por debajo del "
                         f"mínimo: todos los subgrupos ya estaban en el tope de {TAMANO_TOPE}")
        return PlanReparto(anadidos=anadidos, nuevos=[sobrante], excepcion=excepcion)

    return PlanReparto(anadidos=anadidos)


PATRON_NOMBRE_GRUPO = re.compile(rf"^{PREFIJO_GRUPO}\s+(\d+)$", re.IGNORECASE)


def numero_de_grupo(nombre: str) -> Optional[int]:
    """El número de un subgrupo a partir de su nombre, o None si no sigue la
    convención (un grupo creado a mano con otro nombre)."""
    coincidencia = PATRON_NOMBRE_GRUPO.match(str(nombre or "").strip())
    return int(coincidencia.group(1)) if coincidencia else None


def siguiente_numero(nombres: Sequence[str]) -> int:
    """El número con el que sigue la numeración de subgrupos.

    Sale del máximo ya usado y no de la cantidad de subgrupos: si alguien
    borró el SUBGRUPOS 3 a mano, reutilizar ese número dejaría dos subgrupos
    distintos con el mismo nombre en cursos futuros.
    """
    numeros = [n for n in (numero_de_grupo(x) for x in nombres) if n is not None]
    return max(numeros, default=0) + 1


def mezclar(estudiantes: Sequence[dict], semilla: int) -> List[dict]:
    """Baraja a los estudiantes de forma reproducible.

    El sorted() previo no es decorativo: Canvas no garantiza un orden estable
    entre llamadas, y sin él la misma semilla produciría repartos distintos en
    la simulación y en la ejecución real — que es justo lo que la vista previa
    promete que no pasa.
    """
    lista = sorted(estudiantes, key=lambda e: int(e["id"]))
    random.Random(semilla).shuffle(lista)
    return lista


def _trocear(estudiantes: Sequence[dict], tamanos: Sequence[int]) -> List[List[dict]]:
    bloques, inicio = [], 0
    for tamano in tamanos:
        bloques.append(list(estudiantes[inicio:inicio + tamano]))
        inicio += tamano
    return bloques


# ── Lectura del estado de un curso ───────────────────────────────────────────

@dataclass
class Pestana:
    """Una pestaña de grupos del curso (group_category) con su contenido.

    El script nació mirando solo la pestaña llamada SUBGRUPOS, porque es la
    única que crea. Pero borrar, renombrar e informar necesitan ver las demás:
    un curso puede traer 'Grupos de trabajo' de un docente, o dos pestañas
    duplicadas de un intento anterior, y esas son justamente las que hay que
    poder listar.
    """
    categoria: dict
    grupos: List[dict] = field(default_factory=list)
    # group_id -> estudiantes que lo integran, ya cruzados con la matrícula
    miembros: Dict[int, List[dict]] = field(default_factory=dict)

    @property
    def id(self) -> int:
        return int(self.categoria["id"])

    @property
    def nombre(self) -> str:
        return str(self.categoria.get("name") or "")

    @property
    def es_canonica(self) -> bool:
        """Si es LA pestaña que este script gestiona (se llama SUBGRUPOS)."""
        return self.nombre.strip().upper() == NOMBRE_CATEGORIA

    @property
    def integrantes(self) -> int:
        return sum(len(m) for m in self.miembros.values())

    @property
    def ya_es_estandar(self) -> bool:
        """Si la pestaña y todos sus grupos ya cumplen la nomenclatura.

        Sirve para no gastar llamadas renombrando lo que ya está bien: se
        exige el nombre exacto, incluido el orden, porque 'SUBGRUPOS 2' en la
        primera posición sí hay que corregirlo.
        """
        if self.nombre != NOMBRE_CATEGORIA:
            return False
        esperados = [f"{PREFIJO_GRUPO} {i}" for i in range(1, len(self.grupos) + 1)]
        return [str(g.get("name") or "") for g in self.grupos] == esperados


@dataclass
class EstadoCurso:
    """Foto del curso antes de tocar nada."""
    periodo: PeriodoSeleccionado
    curso: dict
    estudiantes: List[dict] = field(default_factory=list)
    # TODAS las pestañas de grupos del curso, en el orden que las da Canvas.
    pestanas: List[Pestana] = field(default_factory=list)

    @classmethod
    def con_pestana_canonica(cls, periodo, curso: dict, estudiantes: List[dict],
                             categoria: Optional[dict] = None,
                             grupos: Optional[List[dict]] = None,
                             miembros: Optional[Dict[int, List[dict]]] = None
                             ) -> "EstadoCurso":
        """Un estado con una sola pestaña, la SUBGRUPOS. Para las pruebas y
        para cualquier código que solo se ocupe de la pestaña canónica."""
        estado = cls(periodo=periodo, curso=curso, estudiantes=list(estudiantes))
        if categoria is not None:
            estado.pestanas.append(Pestana(categoria=categoria,
                                           grupos=list(grupos or []),
                                           miembros=dict(miembros or {})))
        return estado

    @property
    def canonica(self) -> Optional[Pestana]:
        """La pestaña SUBGRUPOS, que es la que gestionan las fases 1 y 2.

        Si hubiera más de una con ese nombre (Canvas lo permite) se toma la
        primera: es lo que hacía el código anterior, y las opciones que
        pueden dejar el curso así ya avisan por su cuenta.
        """
        return next((p for p in self.pestanas if p.es_canonica), None)

    @property
    def categoria(self) -> Optional[dict]:
        """La pestaña SUBGRUPOS cruda, como la devuelve Canvas.

        Se conserva como propiedad —y no como campo— para que las fases 1 y 2
        y sus informes sigan leyéndose igual que antes de que el estado
        guardara todas las pestañas.
        """
        pestana = self.canonica
        return pestana.categoria if pestana else None

    @property
    def grupos(self) -> List[dict]:
        pestana = self.canonica
        return pestana.grupos if pestana else []

    @property
    def miembros(self) -> Dict[int, List[dict]]:
        pestana = self.canonica
        return pestana.miembros if pestana else {}

    @property
    def course_id(self) -> int:
        return int(self.curso["id"])

    @property
    def sis(self) -> str:
        return str(self.curso.get("sis_course_id") or "")

    @property
    def nombre(self) -> str:
        return str(self.curso.get("name") or "")

    @property
    def asignados(self) -> set:
        return {e["id"] for miembros in self.miembros.values() for e in miembros}

    @property
    def sin_asignar(self) -> List[dict]:
        """Estudiantes activos que no están en ningún subgrupo de la pestaña.

        Se calcula cruzando la matrícula con las membresías en vez de pedirle
        la lista a Canvas (group_categories/{id}/users?unassigned=true), que
        también funciona: así el resultado es coherente con el filtro de
        matrículas que ya aplicamos (nada de invited, nada de Test Student) y
        no hace falta una llamada más."""
        ya = self.asignados
        return [e for e in self.estudiantes if e["id"] not in ya]

    @property
    def tamanos(self) -> List[int]:
        return [len(self.miembros.get(int(g["id"]), [])) for g in self.grupos]


def _es_estudiante_real(usuario: dict) -> bool:
    """Descarta al Test Student y a quien no tenga matrícula activa.

    El Test Student (StudentViewEnrollment) aparece en courses/{id}/users
    junto a los demás y metido en un subgrupo lo dejaría con un integrante
    fantasma que ningún docente puede quitar."""
    matriculas = usuario.get("enrollments") or []
    return any(m.get("type") == "StudentEnrollment" and m.get("enrollment_state") == "active"
               for m in matriculas)


def leer_estado(client: CanvasClient, periodo: PeriodoSeleccionado,
                curso: dict) -> EstadoCurso:
    """Descarga estudiantes, pestaña SUBGRUPOS y membresías de un curso.

    Todo esto es de solo lectura y NO requiere estar matriculado en el curso
    (comprobado contra la API), así que la planificación completa —incluida la
    simulación— se hace sin tocar la matrícula de nadie.
    """
    estado = EstadoCurso(periodo=periodo, curso=curso)
    course_id = estado.course_id

    usuarios = list(client.paginate(
        f"courses/{course_id}/users",
        params={"enrollment_type[]": "student", "enrollment_state[]": "active",
                "include[]": "enrollments", "per_page": 100},
        operation=f"Listar estudiantes del curso {course_id}",
    ))
    estado.estudiantes = [u for u in usuarios if _es_estudiante_real(u)]

    categorias = list(client.paginate(
        f"courses/{course_id}/group_categories", params={"per_page": 100},
        operation=f"Listar pestañas de grupos del curso {course_id}",
    ))

    # Se leen TODAS las pestañas, no solo la llamada SUBGRUPOS: borrar,
    # renombrar e informar trabajan sobre las que ya existían en el curso.
    # Cuesta una llamada por subgrupo ajeno, y a cambio el estado sirve para
    # las cinco operaciones en vez de para dos.
    por_id = {e["id"]: e for e in estado.estudiantes}
    for categoria in categorias:
        pestana = Pestana(categoria=categoria)
        cat_id = categoria["id"]
        # Se ordenan por su número y no por el nombre: alfabéticamente,
        # "SUBGRUPOS 10" va antes que "SUBGRUPOS 2" y el informe saldría
        # desordenado. Los que no sigan la convención van al final, en el
        # orden que los dio Canvas: para una pestaña ajena ese es el orden
        # que ve el docente, y es el que hay que conservar al renombrar.
        pestana.grupos = sorted(
            client.paginate(f"group_categories/{cat_id}/groups", params={"per_page": 100},
                            operation=f"Listar subgrupos de la pestaña {cat_id}"),
            key=lambda g: (numero_de_grupo(g.get("name", "")) or 10 ** 6,),
        )

        # Se piden los integrantes reales de cada subgrupo en vez de fiarse de
        # members_count: ese contador incluye a cualquiera que esté en el grupo
        # (incluidos docentes añadidos a mano) y no dice QUIÉN está, que es lo que
        # necesita el informe.
        for grupo in pestana.grupos:
            integrantes = list(client.paginate(
                f"groups/{grupo['id']}/users", params={"per_page": 100},
                operation=f"Listar integrantes del subgrupo {grupo['id']}",
            ))
            pestana.miembros[int(grupo["id"])] = [por_id.get(u["id"], u) for u in integrantes]

        estado.pestanas.append(pestana)

    return estado


# ── Planificación por curso ──────────────────────────────────────────────────

@dataclass
class PlanCurso:
    """Lo que se va a escribir en un curso. Vacío = no hay nada que hacer."""
    estado: EstadoCurso
    crear_categoria: bool = False
    # (nombre del subgrupo, estudiantes que lo estrenan)
    grupos_nuevos: List[Tuple[str, List[dict]]] = field(default_factory=list)
    # (subgrupo existente, estudiantes que se le suman)
    adiciones: List[Tuple[dict, List[dict]]] = field(default_factory=list)
    excepcion: str = ""
    omitido: str = ""

    @property
    def hay_trabajo(self) -> bool:
        return bool(self.grupos_nuevos or self.adiciones)

    @property
    def total_estudiantes(self) -> int:
        return (sum(len(e) for _, e in self.grupos_nuevos)
                + sum(len(e) for _, e in self.adiciones))


def planificar_creacion(estado: EstadoCurso) -> PlanCurso:
    """Fase 1: pestaña SUBGRUPOS desde cero con todos los matriculados."""
    if estado.categoria is not None:
        return PlanCurso(estado=estado, omitido=(
            f"ya tiene la pestaña {NOMBRE_CATEGORIA} con "
            f"{len(estado.grupos)} subgrupo(s); usa la opción de distribuir nuevos"))
    if not estado.estudiantes:
        return PlanCurso(estado=estado, omitido="no tiene estudiantes activos matriculados")

    mezclados = mezclar(estado.estudiantes, semilla=estado.course_id)
    tamanos = repartir(len(mezclados))
    bloques = _trocear(mezclados, tamanos)

    excepcion = ""
    if len(mezclados) < TAMANO_MINIMO:
        excepcion = (f"curso con solo {len(mezclados)} estudiante(s): su único subgrupo "
                     f"queda por debajo del mínimo de {TAMANO_MINIMO}")

    return PlanCurso(
        estado=estado,
        crear_categoria=True,
        grupos_nuevos=[(f"{PREFIJO_GRUPO} {i}", bloque)
                       for i, bloque in enumerate(bloques, start=1)],
        excepcion=excepcion,
    )


def planificar_nuevos(estado: EstadoCurso) -> PlanCurso:
    """Fase 2: acomodar a quienes se matricularon después de la creación."""
    if estado.categoria is None:
        return PlanCurso(estado=estado, omitido=(
            f"no tiene la pestaña {NOMBRE_CATEGORIA}; primero hay que crearla"))

    pendientes = estado.sin_asignar
    if not pendientes:
        return PlanCurso(estado=estado, omitido="no tiene estudiantes sin subgrupo")

    plan = planificar_distribucion(estado.tamanos, len(pendientes))
    mezclados = mezclar(pendientes, semilla=estado.course_id + len(estado.asignados))

    adiciones = []
    indice = 0
    for grupo, cupos in zip(estado.grupos, plan.anadidos):
        if cupos:
            adiciones.append((grupo, mezclados[indice:indice + cupos]))
            indice += cupos

    numero = siguiente_numero([g.get("name", "") for g in estado.grupos])
    grupos_nuevos = []
    for tamano in plan.nuevos:
        grupos_nuevos.append((f"{PREFIJO_GRUPO} {numero}", mezclados[indice:indice + tamano]))
        indice += tamano
        numero += 1

    return PlanCurso(estado=estado, grupos_nuevos=grupos_nuevos,
                     adiciones=adiciones, excepcion=plan.excepcion)


# ── Matrícula temporal como Operador ─────────────────────────────────────────

def limpiar_matriculas_pendientes(client: CanvasClient, user_id: int,
                                  diario: DiarioMatriculas) -> None:
    """Retira las matrículas que quedaron abiertas por una corrida anterior."""
    titulo("🧹 Matrículas de Operador pendientes")
    _limpiar(client, user_id, diario, confirmar_con=confirmar,
             imprimir=lambda m: print(Fore.WHITE + m))


# ── Ejecución de un plan ─────────────────────────────────────────────────────

@dataclass
class ResultadoCurso:
    plan: PlanCurso
    categoria_id: Optional[int] = None
    grupos_creados: int = 0
    asignaciones: List[dict] = field(default_factory=list)
    errores: List[str] = field(default_factory=list)
    nota_matricula: str = ""

    @property
    def ok(self) -> bool:
        return not self.errores


def _detalle_error(respuesta) -> str:
    if respuesta is None:
        return "sin respuesta de la API"
    return f"status {respuesta.status_code}: {(respuesta.text or '')[:200]}"


def _escribir(client: CanvasClient, metodo: str, endpoint: str, data: dict,
              operacion: str) -> Tuple[Optional[dict], str]:
    """POST/PUT que devuelve (json, error legible).

    Se usa client.request en vez de client.post porque este script necesita el
    motivo del fallo para el informe: client.post lo registra en el log y
    devuelve None, y "no se pudo" sin el código de estado no le sirve a quien
    tenga que arreglarlo."""
    respuesta = client.request(metodo, endpoint, data=data)
    if 200 <= respuesta.status_code < 300:
        try:
            return respuesta.json(), ""
        except ValueError:
            return {}, ""
    return None, f"{operacion} falló — {_detalle_error(respuesta)}"


def ejecutar_plan(client: CanvasClient, matriculador: Matriculador,
                  plan: PlanCurso) -> ResultadoCurso:
    """Aplica un plan en Canvas: matricula, escribe y retira siempre.

    El retiro va en un finally porque el peor final posible no es que falle
    una membresía, sino que el script se caiga a mitad y deje al usuario
    matriculado como Operador en un curso de producción.
    """
    resultado = ResultadoCurso(plan=plan)
    estado = plan.estado
    course_id = estado.course_id

    if not plan.hay_trabajo:
        return resultado

    if matriculador.dry_run:
        resultado.categoria_id = (estado.categoria or {}).get("id")
        resultado.grupos_creados = len(plan.grupos_nuevos)
        resultado.nota_matricula = "simulación: no se matricula ni se escribe"
        for nombre, estudiantes in plan.grupos_nuevos:
            for e in estudiantes:
                resultado.asignaciones.append(_fila_asignacion(estado, nombre, e, "nuevo"))
        for grupo, estudiantes in plan.adiciones:
            for e in estudiantes:
                resultado.asignaciones.append(
                    _fila_asignacion(estado, grupo.get("name", ""), e, "existente"))
        return resultado

    # Fuera del try/finally de las escrituras: si la matrícula no llegó a
    # crearse no hay nada que retirar, y llamar a salir() con una entrada a
    # medias solo enturbiaría el diario.
    try:
        entrada, resultado.nota_matricula = matriculador.entrar(course_id, estado.sis)
    except Exception as e:
        resultado.errores.append(f"No se pudo matricular como Operador: {e}")
        return resultado

    try:
        categoria_id = (estado.categoria or {}).get("id")
        if plan.crear_categoria:
            datos, error = _escribir(
                client, "POST", f"courses/{course_id}/group_categories",
                {"name": NOMBRE_CATEGORIA},
                f"Crear la pestaña {NOMBRE_CATEGORIA}")
            if error:
                resultado.errores.append(error)
                return resultado
            categoria_id = datos.get("id")
        resultado.categoria_id = categoria_id

        for nombre, estudiantes in plan.grupos_nuevos:
            datos, error = _escribir(
                client, "POST", f"group_categories/{categoria_id}/groups",
                {"name": nombre}, f"Crear el subgrupo '{nombre}'")
            if error:
                resultado.errores.append(error)
                continue
            resultado.grupos_creados += 1
            _asignar(client, resultado, estado, datos["id"], nombre, estudiantes, "nuevo")

        for grupo, estudiantes in plan.adiciones:
            _asignar(client, resultado, estado, grupo["id"], grupo.get("name", ""),
                     estudiantes, "existente")
    finally:
        nota = matriculador.salir(course_id, entrada)
        if nota:
            resultado.nota_matricula = f"{resultado.nota_matricula}; {nota}"

    return resultado


def _asignar(client: CanvasClient, resultado: ResultadoCurso, estado: EstadoCurso,
             group_id: int, nombre_grupo: str, estudiantes: Sequence[dict],
             origen: str) -> None:
    """Añade estudiantes a un subgrupo, uno a uno y sin abortar por un fallo.

    Que un estudiante no entre no invalida a los otros cuatro del subgrupo:
    el que falle queda anotado con su motivo y el informe dice exactamente
    quién quedó sin asignar."""
    for estudiante in estudiantes:
        _, error = _escribir(
            client, "POST", f"groups/{group_id}/memberships",
            {"user_id": estudiante["id"]},
            f"Añadir a {estudiante.get('name', estudiante['id'])} a '{nombre_grupo}'")
        fila = _fila_asignacion(estado, nombre_grupo, estudiante, origen)
        if error:
            resultado.errores.append(error)
            fila["Resultado"] = "Error"
            fila["Error"] = error
        resultado.asignaciones.append(fila)


# ── Renombrar una pestaña al estándar ────────────────────────────────────────
#
# Un curso puede traer sus grupos de trabajo ya armados por el docente, con
# la pestaña llamada "Grupos de trabajo" y los grupos "Equipo A", "Equipo B".
# La distribución de estudiantes está bien; lo que no encaja es el nombre.
#
# Renombrar es la operación más barata y más segura de este script: son N+1
# llamadas PUT, no mueve a ningún estudiante y se puede deshacer volviendo a
# renombrar. Además PUT group_categories/{id} funciona SIN matrícula (está
# medido en la cabecera de este archivo), así que ni siquiera abre la ventana
# de Operador cuando el ciclo está desactivado.


@dataclass
class PlanRenombrado:
    """Los renombrados a aplicar en una pestaña."""
    estado: EstadoCurso
    pestana: Optional[Pestana] = None
    nombre_pestana: str = ""              # "" = la pestaña ya se llama bien
    # (grupo, nombre nuevo) solo para los que cambian
    grupos: List[Tuple[dict, str]] = field(default_factory=list)
    omitido: str = ""

    @property
    def hay_trabajo(self) -> bool:
        return bool(self.nombre_pestana or self.grupos)


@dataclass
class ResultadoRenombrado:
    """Lo que se renombró en un curso."""
    plan: PlanRenombrado
    pestana_renombrada: bool = False
    grupos_renombrados: int = 0
    cambios: List[dict] = field(default_factory=list)
    errores: List[str] = field(default_factory=list)
    nota_matricula: str = ""

    @property
    def ok(self) -> bool:
        return not self.errores


def planificar_renombrado(estado: EstadoCurso, pestana: Pestana) -> PlanRenombrado:
    """Lleva una pestaña y sus grupos a SUBGRUPOS / SUBGRUPOS 1, 2, 3...

    Conserva la distribución tal cual: el orden de los grupos es el que ya
    tenían, así que quien estaba junto sigue junto y solo cambia la etiqueta.
    Los grupos vacíos cuentan y se numeran igual, porque son parte de la
    distribución que el docente armó.
    """
    if pestana.ya_es_estandar:
        return PlanRenombrado(estado=estado, pestana=pestana,
                              omitido="la pestaña y sus subgrupos ya usan la nomenclatura")

    # Renombrar una pestaña a SUBGRUPOS cuando ya hay otra con ese nombre
    # dejaría el curso con dos, y ni la fase 1 ni la 2 sabrían cuál es la
    # buena: la fase 1 la daría por existente y la 2 repartiría sobre la que
    # Canvas devuelva primero. Es preferible no tocarlo y decirlo.
    otra = next((p for p in estado.pestanas
                 if p.es_canonica and p.id != pestana.id), None)
    if otra is not None:
        return PlanRenombrado(estado=estado, pestana=pestana, omitido=(
            f"el curso ya tiene otra pestaña {NOMBRE_CATEGORIA} "
            f"(id {otra.id}); renombrar esta dejaría dos y las opciones 1 y 2 "
            "no sabrían cuál usar"))

    nombre_pestana = "" if pestana.nombre == NOMBRE_CATEGORIA else NOMBRE_CATEGORIA
    grupos = []
    for numero, grupo in enumerate(pestana.grupos, start=1):
        esperado = f"{PREFIJO_GRUPO} {numero}"
        if str(grupo.get("name") or "") != esperado:
            grupos.append((grupo, esperado))

    return PlanRenombrado(estado=estado, pestana=pestana,
                          nombre_pestana=nombre_pestana, grupos=grupos)


def ejecutar_renombrado(client: CanvasClient, matriculador: Matriculador,
                        plan: PlanRenombrado) -> ResultadoRenombrado:
    """Aplica un plan de renombrado. La pestaña primero, luego los grupos."""
    resultado = ResultadoRenombrado(plan=plan)
    if not plan.hay_trabajo:
        return resultado

    estado, pestana = plan.estado, plan.pestana
    if matriculador.dry_run:
        resultado.nota_matricula = "simulación: no se matricula ni se escribe"
        resultado.pestana_renombrada = bool(plan.nombre_pestana)
        resultado.grupos_renombrados = len(plan.grupos)
        return resultado

    try:
        entrada, resultado.nota_matricula = matriculador.entrar(
            estado.course_id, estado.sis)
    except Exception as e:
        resultado.errores.append(f"No se pudo matricular como Operador: {e}")
        return resultado

    try:
        if plan.nombre_pestana:
            _, error = _escribir(
                client, "PUT", f"group_categories/{pestana.id}",
                {"name": plan.nombre_pestana},
                f"Renombrar la pestaña '{pestana.nombre}'")
            if error:
                # Si la pestaña no se pudo renombrar se sigue con los grupos:
                # dejarlos a medias sería peor que dejar solo el título mal, y
                # el informe recoge las dos cosas por separado.
                resultado.errores.append(error)
            else:
                resultado.pestana_renombrada = True

        for grupo, nombre_nuevo in plan.grupos:
            _, error = _escribir(
                client, "PUT", f"groups/{grupo['id']}", {"name": nombre_nuevo},
                f"Renombrar el subgrupo '{grupo.get('name')}' a '{nombre_nuevo}'")
            if error:
                resultado.errores.append(error)
                continue
            resultado.grupos_renombrados += 1
            resultado.cambios.append({
                "Periodo": estado.periodo.etiqueta,
                "Curso_ID": estado.course_id,
                "Curso_SIS_ID": estado.sis,
                "Curso_Nombre": estado.nombre,
                "Pestana_Antes": pestana.nombre,
                "Pestana_Despues": plan.nombre_pestana or pestana.nombre,
                "Subgrupo_Antes": grupo.get("name", ""),
                "Subgrupo_Despues": nombre_nuevo,
                "Integrantes": len(pestana.miembros.get(int(grupo["id"]), [])),
            })
    finally:
        nota = matriculador.salir(estado.course_id, entrada)
        if nota:
            resultado.nota_matricula = f"{resultado.nota_matricula}; {nota}"

    return resultado


# ── Eliminar pestañas de grupos ──────────────────────────────────────────────
#
# La ÚNICA operación irreversible del script. DELETE group_categories/{id}
# borra la pestaña, sus grupos y todas sus membresías de una vez, y Canvas no
# ofrece papelera: lo borrado se reconstruye a mano o no se reconstruye.
#
# De ahí las tres salvaguardas, que no son opcionales:
#   1. Antes de borrar nada se escribe un Excel con la distribución completa
#      (quién estaba en qué grupo de qué pestaña). Es lo que permite rehacer
#      el reparto si se borró lo que no era.
#   2. La confirmación no es s/n: hay que teclear BORRAR. Una tecla de más no
#      puede vaciar los grupos de un curso en producción.
#   3. Requiere matrícula de Operador (DELETE da 403 sin ella), así que el
#      ciclo matricular → borrar → retirar se aplica aunque MATRICULAR_OPERADOR
#      esté en False para las demás operaciones.


@dataclass
class PlanBorrado:
    """Las pestañas que se van a eliminar de un curso."""
    estado: EstadoCurso
    pestanas: List[Pestana] = field(default_factory=list)

    @property
    def hay_trabajo(self) -> bool:
        return bool(self.pestanas)

    @property
    def integrantes(self) -> int:
        return sum(p.integrantes for p in self.pestanas)


@dataclass
class ResultadoBorrado:
    """Lo que se eliminó en un curso."""
    plan: PlanBorrado
    borradas: int = 0
    errores: List[str] = field(default_factory=list)
    nota_matricula: str = ""

    @property
    def ok(self) -> bool:
        return not self.errores


def ejecutar_borrado(client: CanvasClient, matriculador: Matriculador,
                     plan: PlanBorrado) -> ResultadoBorrado:
    """Elimina las pestañas del plan. Irreversible."""
    resultado = ResultadoBorrado(plan=plan)
    if not plan.hay_trabajo:
        return resultado

    estado = plan.estado
    if matriculador.dry_run:
        resultado.nota_matricula = "simulación: no se matricula ni se borra"
        resultado.borradas = len(plan.pestanas)
        return resultado

    # El borrado necesita la matrícula sí o sí: sin ella Canvas responde 403
    # (medido). Por eso se fuerza aunque el interruptor global esté apagado.
    try:
        entrada, resultado.nota_matricula = matriculador.entrar(
            estado.course_id, estado.sis, forzar=True)
    except Exception as e:
        resultado.errores.append(f"No se pudo matricular como Operador: {e}")
        return resultado

    try:
        for pestana in plan.pestanas:
            respuesta = client.request("DELETE", f"group_categories/{pestana.id}")
            if 200 <= respuesta.status_code < 300:
                resultado.borradas += 1
                continue
            detalle = _detalle_error(respuesta)
            if respuesta is not None and respuesta.status_code == 403:
                detalle += (" — falta el permiso manage_groups_delete; "
                            "revísalo con el diagnóstico del menú")
            resultado.errores.append(
                f"Borrar la pestaña '{pestana.nombre}' falló — {detalle}")
    finally:
        nota = matriculador.salir(estado.course_id, entrada)
        if nota:
            resultado.nota_matricula = f"{resultado.nota_matricula}; {nota}"

    return resultado


def _fila_asignacion(estado: EstadoCurso, nombre_grupo: str, estudiante: dict,
                     origen: str) -> dict:
    return {
        "Periodo": estado.periodo.etiqueta,
        "Curso_ID": estado.course_id,
        "Curso_SIS_ID": estado.sis,
        "Curso_Nombre": estado.nombre,
        "Subgrupo": nombre_grupo,
        "Tipo_Subgrupo": "Nuevo" if origen == "nuevo" else "Existente",
        "Estudiante_ID": estudiante.get("id"),
        "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
        "Estudiante_Nombre": estudiante.get("name") or estudiante.get("sortable_name") or "",
        "Resultado": "OK",
        "Error": "",
    }


# ── Informes ─────────────────────────────────────────────────────────────────

COLUMNAS_CURSO = [
    "Periodo", "Codigo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Estudiantes_Activos",
    "Subgrupos_Antes", "Subgrupos_Creados", "Subgrupos_Despues", "Estudiantes_Asignados",
    "Sin_Asignar_Despues", "Estado", "Matricula_Operador", "Observacion",
]
COLUMNAS_SUBGRUPO = [
    "Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Subgrupo", "Tipo_Subgrupo",
    "Integrantes_Antes", "Integrantes_Agregados", "Integrantes_Despues",
]
COLUMNAS_ASIGNACION = [
    "Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Subgrupo", "Tipo_Subgrupo",
    "Estudiante_ID", "Estudiante_SIS_ID", "Estudiante_Nombre", "Resultado", "Error",
]
COLUMNAS_EXCEPCION = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Motivo"]
COLUMNAS_ERROR = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Error"]


def _a_dataframe(filas: List[dict], columnas: List[str]) -> pd.DataFrame:
    """DataFrame que conserva sus columnas aunque no haya filas: una hoja sin
    encabezados rompe cualquier consumo automático del Excel."""
    return pd.DataFrame(filas) if filas else pd.DataFrame(columns=columnas)


@contextmanager
def _excel(path: Path):
    """ExcelWriter que no deja informes a medias: se escribe en un temporal y
    solo se renombra cuando todas las hojas están dentro."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    parcial = path.with_name(path.name + ".parcial")
    try:
        with pd.ExcelWriter(parcial, engine="openpyxl") as writer:
            yield writer
        parcial.replace(path)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise


def generar_informe(resultados: List[ResultadoCurso], operacion: str,
                    dry_run: bool) -> Path:
    """Un Excel consolidado por corrida, con una hoja por granularidad."""
    filas_curso, filas_subgrupo, filas_asignacion = [], [], []
    filas_excepcion, filas_error = [], []

    for resultado in resultados:
        plan = resultado.plan
        estado = plan.estado
        base = {
            "Periodo": estado.periodo.etiqueta,
            "Curso_ID": estado.course_id,
            "Curso_SIS_ID": estado.sis,
            "Curso_Nombre": estado.nombre,
        }
        asignados = sum(1 for a in resultado.asignaciones if a["Resultado"] == "OK")
        subgrupos_antes = len(estado.grupos)

        filas_curso.append({
            **base,
            "Codigo": codigo_de(estado.curso) or "",
            "Estudiantes_Activos": len(estado.estudiantes),
            "Subgrupos_Antes": subgrupos_antes,
            "Subgrupos_Creados": resultado.grupos_creados,
            "Subgrupos_Despues": subgrupos_antes + resultado.grupos_creados,
            "Estudiantes_Asignados": asignados,
            "Sin_Asignar_Despues": len(estado.sin_asignar) - asignados,
            "Estado": _estado_texto(resultado),
            "Matricula_Operador": resultado.nota_matricula,
            "Observacion": plan.omitido or plan.excepcion,
        })

        for grupo in estado.grupos:
            antes = len(estado.miembros.get(int(grupo["id"]), []))
            agregados = sum(len(e) for g, e in plan.adiciones if g["id"] == grupo["id"])
            filas_subgrupo.append({
                **base, "Subgrupo": grupo.get("name", ""), "Tipo_Subgrupo": "Existente",
                "Integrantes_Antes": antes, "Integrantes_Agregados": agregados,
                "Integrantes_Despues": antes + agregados,
            })
        for nombre, estudiantes in plan.grupos_nuevos:
            filas_subgrupo.append({
                **base, "Subgrupo": nombre, "Tipo_Subgrupo": "Nuevo",
                "Integrantes_Antes": 0, "Integrantes_Agregados": len(estudiantes),
                "Integrantes_Despues": len(estudiantes),
            })

        filas_asignacion.extend(resultado.asignaciones)
        if plan.excepcion:
            filas_excepcion.append({**base, "Motivo": plan.excepcion})
        for error in resultado.errores:
            filas_error.append({**base, "Error": error})

    sufijo = "_simulado" if dry_run else ""
    path = OUTPUT_DIR / f"subgrupos_{operacion}_{generate_timestamp()}{sufijo}.xlsx"

    df_cursos = _a_dataframe(filas_curso, COLUMNAS_CURSO)
    with _excel(path) as writer:
        pd.DataFrame({
            "Métrica": [
                "Operación", "Modo", "Fecha", "Cursos evaluados", "Cursos con cambios",
                "Subgrupos creados", "Estudiantes asignados", "Estudiantes sin asignar",
                "Cursos omitidos", "Excepciones", "Errores",
            ],
            "Valor": [
                operacion,
                "Simulación (no se escribió nada en Canvas)" if dry_run else "Ejecución real",
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                len(resultados),
                sum(1 for r in resultados if r.grupos_creados or r.asignaciones),
                sum(r.grupos_creados for r in resultados),
                len(filas_asignacion),
                int(df_cursos["Sin_Asignar_Despues"].sum()) if not df_cursos.empty else 0,
                sum(1 for r in resultados if r.plan.omitido),
                len(filas_excepcion),
                len(filas_error),
            ],
        }).to_excel(writer, sheet_name="Resumen", index=False)

        df_cursos.to_excel(writer, sheet_name="Cursos", index=False)
        _a_dataframe(filas_subgrupo, COLUMNAS_SUBGRUPO).to_excel(
            writer, sheet_name="Subgrupos", index=False)
        _a_dataframe(filas_asignacion, COLUMNAS_ASIGNACION).to_excel(
            writer, sheet_name="Asignaciones", index=False)
        _a_dataframe(filas_excepcion, COLUMNAS_EXCEPCION).to_excel(
            writer, sheet_name="Excepciones", index=False)
        _a_dataframe(filas_error, COLUMNAS_ERROR).to_excel(
            writer, sheet_name="Errores", index=False)

    print(Fore.GREEN + f"\n✅ Informe: {path}")
    return path


COLUMNAS_RESPALDO = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                     "Pestana", "Pestana_ID", "Subgrupo", "Subgrupo_ID",
                     "Subgrupo_Despues", "Estudiante_ID", "Estudiante_SIS_ID",
                     "Estudiante_Nombre"]


def generar_respaldo(pares: Sequence[Tuple[EstadoCurso, Sequence[Pestana]]],
                     operacion: str,
                     nombres_nuevos: Optional[Dict[int, str]] = None) -> Path:
    """Vuelca la distribución tal como está ANTES de tocarla.

    Es la red de seguridad de las dos operaciones que no se pueden deshacer
    solas:

      - BORRAR: Canvas no tiene papelera para las categorías de grupos, así
        que este Excel es lo único que permite rehacer el reparto si se borró
        la pestaña equivocada.
      - RENOMBRAR: técnicamente se revierte volviendo a renombrar, pero solo
        si alguien anotó los nombres originales. Después de pasar quince
        grupos a "SUBGRUPOS 1..15" ya nadie recuerda cuál era "Equipo Delta",
        y sin este archivo la vuelta atrás es imposible.

    `nombres_nuevos` (group_id -> nombre nuevo) rellena la columna
    Subgrupo_Despues, que convierte el respaldo en un mapa de ida y vuelta:
    cada fila dice cómo se llamaba el grupo y cómo se va a llamar, que es
    exactamente lo que hace falta para revertir.
    """
    nombres_nuevos = nombres_nuevos or {}
    filas = []
    for estado, pestanas in pares:
        base = {
            "Periodo": estado.periodo.etiqueta,
            "Curso_ID": estado.course_id,
            "Curso_SIS_ID": estado.sis,
            "Curso_Nombre": estado.nombre,
        }
        for pestana in pestanas:
            for grupo in pestana.grupos:
                comun = {**base, "Pestana": pestana.nombre,
                         "Pestana_ID": pestana.id,
                         "Subgrupo": grupo.get("name", ""),
                         "Subgrupo_ID": grupo.get("id"),
                         "Subgrupo_Despues": nombres_nuevos.get(int(grupo["id"]), "")}
                integrantes = pestana.miembros.get(int(grupo["id"]), [])
                if not integrantes:
                    # Un subgrupo vacío también se anota: forma parte de la
                    # distribución que habría que reconstruir.
                    filas.append({**comun, "Estudiante_ID": "",
                                  "Estudiante_SIS_ID": "",
                                  "Estudiante_Nombre": "(subgrupo vacío)"})
                for estudiante in integrantes:
                    filas.append({**comun,
                                  "Estudiante_ID": estudiante.get("id"),
                                  "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
                                  "Estudiante_Nombre": estudiante.get("name") or ""})

    path = OUTPUT_DIR / f"subgrupos_respaldo_previo_{operacion}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _a_dataframe(filas, COLUMNAS_RESPALDO).to_excel(
            writer, sheet_name="Distribucion", index=False)
    return path


COLUMNAS_BORRADO = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                    "Pestana", "Pestana_ID", "Subgrupos", "Integrantes",
                    "Resultado", "Detalle", "Matricula"]


def generar_informe_borrado(resultados: List[ResultadoBorrado], dry_run: bool,
                            respaldo: Optional[Path]) -> Path:
    """Qué pestañas se eliminaron y cuáles no."""
    filas = []
    for resultado in resultados:
        estado = resultado.plan.estado
        for pestana in resultado.plan.pestanas:
            filas.append({
                "Periodo": estado.periodo.etiqueta,
                "Curso_ID": estado.course_id,
                "Curso_SIS_ID": estado.sis,
                "Curso_Nombre": estado.nombre,
                "Pestana": pestana.nombre,
                "Pestana_ID": pestana.id,
                "Subgrupos": len(pestana.grupos),
                "Integrantes": pestana.integrantes,
                "Resultado": ("Simulado" if dry_run
                              else ("Con errores" if resultado.errores else "Borrada")),
                "Detalle": "; ".join(resultado.errores),
                "Matricula": resultado.nota_matricula,
            })

    sufijo = "simulacion" if dry_run else "aplicado"
    path = OUTPUT_DIR / f"subgrupos_borrado_{sufijo}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _a_dataframe(filas, COLUMNAS_BORRADO).to_excel(
            writer, sheet_name="Pestanas", index=False)
        if respaldo:
            _a_dataframe([{"Respaldo": str(respaldo)}], ["Respaldo"]).to_excel(
                writer, sheet_name="Respaldo", index=False)

    print(Fore.GREEN + f"\n✅ Informe: {path}")
    return path


COLUMNAS_RENOMBRADO = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                       "Pestana_Antes", "Pestana_Despues", "Subgrupo_Antes",
                       "Subgrupo_Despues", "Integrantes"]
COLUMNAS_RENOMBRADO_CURSO = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                             "Pestana", "Subgrupos_Renombrados", "Resultado",
                             "Detalle", "Matricula"]


def generar_informe_renombrado(resultados: List[ResultadoRenombrado],
                               dry_run: bool,
                               respaldo: Optional[Path] = None) -> Path:
    """Qué se renombró, con el antes y el después de cada subgrupo."""
    filas_curso, filas_cambio = [], []
    for resultado in resultados:
        plan = resultado.plan
        estado = plan.estado
        if dry_run and plan.hay_trabajo:
            # En simulación no hay escrituras, así que los cambios se derivan
            # del plan para que la vista previa del Excel sea la misma que se
            # aplicaría de verdad.
            for grupo, nombre_nuevo in plan.grupos:
                filas_cambio.append({
                    "Periodo": estado.periodo.etiqueta,
                    "Curso_ID": estado.course_id,
                    "Curso_SIS_ID": estado.sis,
                    "Curso_Nombre": estado.nombre,
                    "Pestana_Antes": plan.pestana.nombre,
                    "Pestana_Despues": plan.nombre_pestana or plan.pestana.nombre,
                    "Subgrupo_Antes": grupo.get("name", ""),
                    "Subgrupo_Despues": nombre_nuevo,
                    "Integrantes": len(plan.pestana.miembros.get(int(grupo["id"]), [])),
                })
        else:
            filas_cambio.extend(resultado.cambios)

        if plan.omitido:
            estado_texto, detalle = "Omitido", plan.omitido
        elif resultado.errores:
            estado_texto, detalle = "Con errores", "; ".join(resultado.errores)
        elif not plan.hay_trabajo:
            estado_texto, detalle = "Sin cambios", ""
        else:
            estado_texto, detalle = ("Simulado" if dry_run else "OK"), ""

        filas_curso.append({
            "Periodo": estado.periodo.etiqueta,
            "Curso_ID": estado.course_id,
            "Curso_SIS_ID": estado.sis,
            "Curso_Nombre": estado.nombre,
            "Pestana": plan.pestana.nombre if plan.pestana else "",
            "Subgrupos_Renombrados": (len(plan.grupos) if dry_run
                                      else resultado.grupos_renombrados),
            "Resultado": estado_texto,
            "Detalle": detalle,
            "Matricula": resultado.nota_matricula,
        })

    sufijo = "simulacion" if dry_run else "aplicado"
    path = OUTPUT_DIR / f"subgrupos_renombrado_{sufijo}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _a_dataframe(filas_curso, COLUMNAS_RENOMBRADO_CURSO).to_excel(
            writer, sheet_name="Cursos", index=False)
        _a_dataframe(filas_cambio, COLUMNAS_RENOMBRADO).to_excel(
            writer, sheet_name="Cambios", index=False)
        if respaldo:
            _a_dataframe([{"Respaldo": str(respaldo)}], ["Respaldo"]).to_excel(
                writer, sheet_name="Respaldo", index=False)

    print(Fore.GREEN + f"\n✅ Informe: {path}")
    return path


def _estado_texto(resultado: ResultadoCurso) -> str:
    if resultado.plan.omitido:
        return "Omitido"
    if resultado.errores:
        return "Con errores"
    if not resultado.plan.hay_trabajo:
        return "Sin cambios"
    return "OK"


def generar_informe_estado(estados: List[EstadoCurso]) -> Path:
    """Informe de solo lectura: qué subgrupos hay y quién los integra ahora.

    Cubre TODAS las pestañas de grupos del curso, no solo la SUBGRUPOS: para
    decidir qué renombrar o qué borrar primero hay que poder verlo, y un curso
    cuyos grupos armó el docente bajo otro nombre saldría vacío si solo se
    mirase la canónica. La columna Pestana distingue unas de otras y
    Es_SUBGRUPOS permite filtrar por la que gestiona el script.
    """
    filas_subgrupo, filas_integrante, filas_curso = [], [], []
    for estado in estados:
        base = {
            "Periodo": estado.periodo.etiqueta,
            "Curso_ID": estado.course_id,
            "Curso_SIS_ID": estado.sis,
            "Curso_Nombre": estado.nombre,
        }
        filas_curso.append({
            **base,
            "Codigo": codigo_de(estado.curso) or "",
            "Estudiantes_Activos": len(estado.estudiantes),
            "Pestanas": len(estado.pestanas),
            "Nombres_Pestanas": ", ".join(p.nombre for p in estado.pestanas),
            "Tiene_Pestana": "Sí" if estado.categoria else "No",
            "Subgrupos": len(estado.grupos),
            "Asignados": len(estado.asignados),
            "Sin_Asignar": len(estado.sin_asignar),
        })
        for pestana in estado.pestanas:
            marca = {"Pestana": pestana.nombre,
                     "Es_SUBGRUPOS": "Sí" if pestana.es_canonica else "No"}
            for grupo in pestana.grupos:
                integrantes = pestana.miembros.get(int(grupo["id"]), [])
                filas_subgrupo.append({
                    **base, **marca, "Subgrupo": grupo.get("name", ""),
                    "Integrantes": len(integrantes),
                })
                for estudiante in integrantes:
                    filas_integrante.append({
                        **base, **marca, "Subgrupo": grupo.get("name", ""),
                        "Estudiante_ID": estudiante.get("id"),
                        "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
                        "Estudiante_Nombre": estudiante.get("name") or "",
                    })
        # "Sin asignar" se mide contra la pestaña SUBGRUPOS, que es la que este
        # script reparte: quedar fuera de una pestaña ajena del docente no es
        # un pendiente para nadie.
        for estudiante in estado.sin_asignar:
            filas_integrante.append({
                **base, "Pestana": NOMBRE_CATEGORIA, "Es_SUBGRUPOS": "Sí",
                "Subgrupo": "(sin asignar)",
                "Estudiante_ID": estudiante.get("id"),
                "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
                "Estudiante_Nombre": estudiante.get("name") or "",
            })

    path = OUTPUT_DIR / f"subgrupos_estado_{generate_timestamp()}.xlsx"
    columnas_curso = ["Periodo", "Codigo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                      "Estudiantes_Activos", "Pestanas", "Nombres_Pestanas",
                      "Tiene_Pestana", "Subgrupos", "Asignados", "Sin_Asignar"]
    columnas_integrante = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                           "Pestana", "Es_SUBGRUPOS", "Subgrupo",
                           "Estudiante_ID", "Estudiante_SIS_ID", "Estudiante_Nombre"]
    with _excel(path) as writer:
        _a_dataframe(filas_curso, columnas_curso).to_excel(
            writer, sheet_name="Cursos", index=False)
        _a_dataframe(filas_subgrupo, ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                                      "Pestana", "Es_SUBGRUPOS", "Subgrupo",
                                      "Integrantes"]).to_excel(
            writer, sheet_name="Subgrupos", index=False)
        _a_dataframe(filas_integrante, columnas_integrante).to_excel(
            writer, sheet_name="Integrantes", index=False)

    print(Fore.GREEN + f"\n✅ Informe: {path}")
    return path



# Etiqueta para los cursos cuyo codigo no esta en el catalogo (por ejemplo,
# una materia que se dejo de ofertar). No es lo mismo que una FACULTAD vacia
# en el archivo, que el arranque ya avisa.
SIN_FACULTAD = "SIN FACULTAD"


def _url_curso(course_id: int) -> str:
    """URL web del curso a partir de la de la API.

    config solo trae CANVAS_API_URL (.../api/v1/); el enlace que abre un
    coordinador es el del host sin ese sufijo. Se recorta en vez de guardar
    una segunda constante para que un cambio de dominio siga teniendo un
    único lugar donde tocar.
    """
    base = str(config.CANVAS_API_URL).split("/api/")[0].rstrip("/")
    return f"{base}/courses/{course_id}"


def generar_informe_pendientes(estados: List[EstadoCurso],
                               facultades: Dict[str, str]) -> Optional[Path]:
    """Informe para los coordinadores: quién falta por asignar a un subgrupo.

    Es el insumo que se les envía por correo, así que lleva solo lo que ellos
    necesitan para actuar: el enlace del curso, como identificarlo (NRC,
    código de materia, facultad) y el nombre del estudiante. Nada de IDs
    internos de Canvas ni de conteos del proceso, que viven en la opción 3.

    Un curso SIN pestaña SUBGRUPOS tiene a todos sus estudiantes sin asignar,
    y así aparece: para el coordinador es el mismo trabajo pendiente.

    Devuelve None si no hay nadie pendiente; un Excel vacío envíado por correo
    se lee como un error del proceso y no como una buena noticia.
    """
    filas = []
    for estado in estados:
        pendientes = estado.sin_asignar
        if not pendientes:
            continue
        codigo = codigo_de(estado.curso) or ""
        base = {
            "URL_Curso": _url_curso(estado.course_id),
            "NRC": nrc_de(estado.curso),
            "ID_Materia": codigo,
            "Facultad": facultades.get(codigo) or SIN_FACULTAD,
            "Periodo": estado.periodo.etiqueta,
            "Curso": estado.nombre,
            "Tiene_Pestana": "Sí" if estado.categoria else "No",
        }
        for estudiante in pendientes:
            filas.append({**base, "Estudiante": estudiante.get("name") or ""})

    if not filas:
        print(Fore.GREEN + "\n✅ No hay estudiantes pendientes por asignar.")
        return None

    columnas = ["URL_Curso", "NRC", "ID_Materia", "Facultad", "Periodo",
                "Curso", "Tiene_Pestana", "Estudiante"]
    df = _a_dataframe(filas, columnas)

    path = OUTPUT_DIR / f"subgrupos_pendientes_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        df.to_excel(writer, sheet_name="Pendientes", index=False)
        # Una hoja por facultad además del consolidado: el informe se reparte
        # por facultad y así no hay que filtrar a mano antes de reenvíarlo.
        for facultad, grupo in df.groupby("Facultad", dropna=False):
            grupo.to_excel(writer, sheet_name=str(facultad)[:31], index=False)

    cursos = df["URL_Curso"].nunique()
    print(Fore.GREEN + f"\n✅ Informe: {path}")
    print(Fore.WHITE + f"   {len(df)} estudiante(s) pendiente(s) en {cursos} curso(s).")
    for facultad, grupo in df.groupby("Facultad", dropna=False):
        print(Fore.WHITE + f"     • {facultad}: {len(grupo)} en "
                           f"{grupo['URL_Curso'].nunique()} curso(s)")
    return path



# El correo a los coordinadores es el mismo texto todas las semanas; lo único
# que cambia es el periodo y la tabla de conteos. Por eso el script no envía
# nada (el Outlook nuevo no admite automatización): deja el mensaje armado en
# un .html que se abre en el navegador y se copia con Ctrl+A, Ctrl+C. Pegado
# en Outlook, la tabla conserva su formato — que es justo lo que se pierde si
# el mensaje se deja en la consola o en un .md.
PLANTILLA_CORREO = """<div style="font-family:Calibri,sans-serif;font-size:11pt;color:#000">
<p>Buenos días para todos, cordial saludo.</p>

<p>Pregrado Virtual: Les envío un nuevo informe de estudiantes sin subgrupo,
que han sido matriculados hasta la fecha en el Ingreso <b>{periodo}</b>, y que
aún no cuentan con un subgrupo de trabajo asignado:</p>

{tabla}

<p><b>Nota:</b> Debido a la dinámica de matriculación de estudiantes, es
posible que alguno de los estudiantes anteriormente citados ya se encuentre en
un subgrupo de trabajo.</p>

<p>En cuanto a los Foros, a la fecha no se ha reportado ninguna novedad al
respecto por lo que el proceso se ha ejecutado de manera correcta. Un saludo
para todos.</p>
</div>"""


def _periodo_legible(estados: List[EstadoCurso]) -> str:
    """El ingreso como se escribe en el correo: '202610-B2' -> '202610 – B2'.

    Con varios periodos en la misma corrida se listan todos separados por
    coma; el texto del correo los nombra en singular, pero es preferible que
    diga la verdad a que oculte que el informe cubre dos ingresos.
    """
    etiquetas = sorted({e.periodo.etiqueta for e in estados})
    return ", ".join(t.replace("-", " – ", 1) for t in etiquetas)


def _tabla_html(df: pd.DataFrame) -> str:
    """La tabla FACULTAD / NÚMERO DE ESTUDIANTES, con su total.

    Los estilos van en línea (no en una hoja de estilos) porque el destino es
    el portapapeles: Outlook descarta las reglas CSS externas al pegar, y la
    tabla llegaría sin bordes ni relleno.
    """
    borde = "1px solid #7f7f7f"
    celda = f"border:{borde};padding:5px 14px"
    filas = []
    for facultad, grupo in df.groupby("Facultad", dropna=False):
        filas.append(
            f'<tr><td style="{celda}">{facultad}</td>'
            f'<td style="{celda};text-align:center">{len(grupo)}</td></tr>')

    return (
        f'<table style="border-collapse:collapse;font-family:Calibri,sans-serif;'
        f'font-size:11pt">\n'
        f'<tr style="background:#d9d9d9;font-weight:bold">'
        f'<td style="{celda}">FACULTAD</td>'
        f'<td style="{celda};text-align:center">NÚMERO DE ESTUDIANTES</td></tr>\n'
        + "\n".join(filas)
        + f'\n<tr style="font-weight:bold">'
        f'<td style="{celda}">TOTAL</td>'
        f'<td style="{celda};text-align:center">{len(df)}</td></tr>\n'
        f'</table>')


def generar_cuerpo_correo(estados: List[EstadoCurso],
                          facultades: Dict[str, str]) -> Optional[Path]:
    """Genera el informe y, junto a él, el cuerpo del correo listo para copiar.

    Devuelve la ruta del .html, o None si no hay pendientes que reportar.
    """
    path_informe = generar_informe_pendientes(estados, facultades)
    if path_informe is None:
        # Sin pendientes no hay correo que enviar, y el informe ya lo dijo.
        return None

    df = pd.read_excel(path_informe, sheet_name="Pendientes")
    html = PLANTILLA_CORREO.format(periodo=_periodo_legible(estados),
                                   tabla=_tabla_html(df))

    path = path_informe.with_name(path_informe.stem + "_correo.html")
    path.write_text(html, encoding="utf-8")

    print(Fore.GREEN + f"\n✅ Cuerpo del correo: {path}")
    print(Fore.WHITE + "   Ábrelo en el navegador, selecciona todo (Ctrl+A), copia")
    print(Fore.WHITE + "   (Ctrl+C) y pega en Outlook: la tabla conserva el formato.")
    print(Fore.WHITE + f"   Adjunta el informe: {path_informe.name}")
    return path


# ── Recorrido de cursos ──────────────────────────────────────────────────────



def _en_paralelo(accion: Callable, tareas: List[Tuple[PeriodoSeleccionado, dict]],
                 descripcion: str) -> Tuple[List[Any], List[Tuple[Any, dict, Exception]]]:
    """Ejecuta `accion(periodo, curso)` en varios hilos, en orden de entrada.

    El orden de salida es el de entrada y no el de finalización: dos corridas
    sobre los mismos datos tienen que producir el mismo informe.
    """
    exitos: Dict[int, Any] = {}
    fallos: Dict[int, Tuple[Any, dict, Exception]] = {}
    barra = tqdm(total=len(tareas), desc=descripcion, unit="curso",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")
    with ThreadPoolExecutor(max_workers=HILOS_LECTURA) as pool:
        futuros = {pool.submit(accion, p, c): i for i, (p, c) in enumerate(tareas)}
        try:
            for futuro in as_completed(futuros):
                indice = futuros[futuro]
                periodo, curso = tareas[indice]
                try:
                    exitos[indice] = futuro.result()
                except Exception as e:
                    fallos[indice] = (periodo, curso, e)
                barra.update(1)
        except KeyboardInterrupt:
            # Sin cancelar la cola, salir del `with` esperaría a que terminen
            # todos los cursos ya encolados.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            barra.close()
    return [exitos[i] for i in sorted(exitos)], [fallos[i] for i in sorted(fallos)]


def leer_cursos(client: CanvasClient, seleccion: Seleccion
                ) -> Tuple[List[EstadoCurso], List[ResultadoCurso]]:
    """Lee el estado de todos los cursos seleccionados. Solo lectura."""
    titulo(f"📥 Leyendo estudiantes y subgrupos ({HILOS_LECTURA} cursos en paralelo)")
    tareas = [(periodo, curso) for periodo, cursos in seleccion for curso in cursos]
    estados, fallos = _en_paralelo(
        lambda p, c: leer_estado(client, p, c), tareas, "  Leyendo")

    errores = []
    for periodo, curso, error in fallos:
        estado = EstadoCurso(periodo=periodo, curso=curso)
        resultado = ResultadoCurso(plan=PlanCurso(estado=estado, omitido="no se pudo leer"))
        resultado.errores.append(f"Error leyendo el curso: {error}")
        errores.append(resultado)
    if errores:
        print(Fore.RED + f"  ❌ {len(errores)} curso(s) no se pudieron leer; van en la hoja "
                         "'Errores' y quedan fuera del proceso.")
    return estados, errores


def mostrar_vista_previa(planes: List[PlanCurso]) -> bool:
    """Resumen de lo que se va a escribir. Devuelve False si no hay nada."""
    con_trabajo = [p for p in planes if p.hay_trabajo]
    omitidos = [p for p in planes if p.omitido]

    titulo("🔍 Vista previa")
    if omitidos:
        print(Fore.YELLOW + f"  {len(omitidos)} curso(s) se omiten:")
        for plan in omitidos[:10]:
            print(Fore.WHITE + f"    · {plan.estado.sis or plan.estado.course_id}: {plan.omitido}")
        if len(omitidos) > 10:
            print(Fore.WHITE + f"    ... y {len(omitidos) - 10} más (todos en el informe)")

    if not con_trabajo:
        print(Fore.YELLOW + "\n  No hay nada que hacer en los cursos seleccionados.")
        return False

    print(Fore.CYAN + f"\n  {len(con_trabajo)} curso(s) con cambios:\n")
    print(Fore.CYAN + f"  {'CURSO SIS':<28} {'EST.':>5} {'PESTAÑA':>8} {'SUBGR.':>7} {'ASIGNA':>7}")
    for plan in con_trabajo[:25]:
        estado = plan.estado
        print(Fore.WHITE + f"  {estado.sis[:28]:<28} {len(estado.estudiantes):>5} "
                           f"{('crear' if plan.crear_categoria else 'existe'):>8} "
                           f"{len(plan.grupos_nuevos):>7} {plan.total_estudiantes:>7}")
    if len(con_trabajo) > 25:
        print(Fore.WHITE + f"  ... y {len(con_trabajo) - 25} curso(s) más")

    excepciones = [p for p in con_trabajo if p.excepcion]
    if excepciones:
        print(Fore.YELLOW + f"\n  ⚠️  {len(excepciones)} curso(s) con subgrupos fuera de la regla:")
        for plan in excepciones[:5]:
            print(Fore.WHITE + f"    · {plan.estado.sis}: {plan.excepcion}")

    print(Fore.CYAN + f"\n  TOTAL: {sum(len(p.grupos_nuevos) for p in con_trabajo)} subgrupos "
                      f"a crear · {sum(p.total_estudiantes for p in con_trabajo)} asignaciones")
    return True


def ejecutar(client: CanvasClient, matriculador: Matriculador,
             planes: List[PlanCurso]) -> List[ResultadoCurso]:
    """Aplica los planes curso por curso, en secuencia.

    Deliberadamente sin hilos: cada curso abre y cierra una matrícula de
    Operador, y paralelizar eso multiplica las ventanas abiertas a la vez y
    vuelve mucho más difícil saber en qué estado quedó cada curso si algo se
    tuerce. La lectura, que es la parte lenta, sí va en paralelo.
    """
    con_trabajo = [p for p in planes if p.hay_trabajo]
    modo = "🧪 SIMULACIÓN" if matriculador.dry_run else "🚀 EJECUCIÓN REAL"
    titulo(f"{modo} — {len(con_trabajo)} curso(s)")

    resultados = [ResultadoCurso(plan=p) for p in planes if not p.hay_trabajo]
    barra = tqdm(con_trabajo, desc="  Aplicando", unit="curso",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="green")
    try:
        for plan in barra:
            # Un curso que reviente (red caída, curso concluido) se anota y el
            # lote sigue: abortar dejaría los demás sin procesar y obligaría a
            # volver a leerlo todo. La matrícula de ese curso ya la retiró el
            # finally de ejecutar_plan.
            try:
                resultado = ejecutar_plan(client, matriculador, plan)
            except KeyboardInterrupt:
                raise
            except Exception as e:
                resultado = ResultadoCurso(plan=plan)
                resultado.errores.append(f"{type(e).__name__}: {e}")
            resultados.append(resultado)
            if resultado.errores:
                tqdm.write(Fore.RED + f"  ❌ {plan.estado.sis}: {resultado.errores[0]}")
    except KeyboardInterrupt:
        barra.close()
        print(Fore.YELLOW + "\n⏹️  Cancelado. Los cursos ya procesados quedaron aplicados; "
                            "el resto no se tocó.")
        print(Fore.WHITE + "   Revisa la opción 'Limpiar matrículas' por si quedó alguna abierta.")
    finally:
        barra.close()
    return resultados


# ── Catálogo de asignaturas ──────────────────────────────────────────────────

def _catalogo() -> Path:
    """El archivo de asignaturas a usar.

    El catálogo pasó de .csv a .xlsx con una hoja por proceso. Se prefiere el
    .xlsx cuando existe y se cae al .csv en las máquinas donde todavía no se
    copió, para que actualizar el repo no obligue a migrar el archivo el mismo
    día.
    """
    return CATALOGO if CATALOGO.is_file() else CATALOGO_CSV


def _cargar_asignaturas() -> List[Asignatura]:
    path = _catalogo()
    hoja = HOJA_ASIGNATURAS if path.suffix.lower() == ".xlsx" else None
    return cargar_asignaturas(path, hoja,
                              avisar=lambda m: print(Fore.YELLOW + f"⚠️  {m}"))


# ── Diagnóstico de permisos ──────────────────────────────────────────────────

# Permisos de Canvas que gobiernan lo que este script hace. El nombre
# "manage_groups" a secas es el permiso antiguo, que Canvas dividió en tres;
# se consulta igual porque en cuentas sin la división es el único que existe.
PERMISOS_GRUPOS = ("manage_groups", "manage_groups_add", "manage_groups_manage",
                   "manage_groups_delete", "read_roster")


def diagnosticar_permisos(client: CanvasClient, matriculador: Matriculador) -> None:
    """Qué puede hacer el token en un curso, con y sin la matrícula de Operador.

    Se le pregunta a Canvas por el endpoint de permisos en vez de intentar la
    escritura y ver si falla. La primera versión de esta función hacía justo
    eso —crear una pestaña de prueba y borrarla— y resultó ser una trampa:
    manage_groups_delete está en False, así que la pestaña se creaba y ya no
    había forma de borrarla por API. Preguntar no deja residuo.
    """
    titulo("🔬 Diagnóstico de permisos de escritura")
    respuesta = input(Fore.YELLOW + "ID del curso a consultar [96855]: " + Style.RESET_ALL).strip()
    course_id = respuesta or "96855"
    if not str(course_id).isdigit():
        print(Fore.RED + "❌ Debe ser un ID numérico de curso.")
        return

    previa = matriculador.matricula_previa(int(course_id))
    estado = (f"matriculado como '{previa.get('role')}'" if previa
              else "SIN matrícula en el curso")
    print(Fore.WHITE + f"\n  Ahora mismo estás {estado}.\n")

    permisos = client.get(f"courses/{course_id}/permissions",
                          params={"permissions[]": list(PERMISOS_GRUPOS)},
                          operation=f"Consultar permisos en el curso {course_id}")
    if not permisos:
        print(Fore.RED + "❌ Canvas no devolvió los permisos del curso.")
        return

    for nombre in PERMISOS_GRUPOS:
        concedido = bool(permisos.get(nombre))
        icono = "✅" if concedido else "❌"
        color = Fore.GREEN if concedido else Fore.RED
        print(color + f"    {icono} {nombre:<24} {concedido}")

    puede_crear = permisos.get("manage_groups_add") or permisos.get("manage_groups")
    puede_borrar = permisos.get("manage_groups_delete") or permisos.get("manage_groups")

    print("")
    if puede_crear and not previa:
        print(Fore.YELLOW + "  ℹ️  Puedes crear subgrupos SIN matricularte: el ciclo de "
                            "matriculación\n     es prescindible en este curso "
                            "(MATRICULAR_OPERADOR = False lo desactiva).")
    elif not puede_crear:
        print(Fore.WHITE + "  La creación de subgrupos requiere la matrícula de Operador; "
                           "el ciclo\n  matricular → escribir → retirar es necesario.")
    if not puede_borrar:
        print(Fore.RED + "  ⚠️  NO tienes permiso para BORRAR pestañas ni subgrupos por API.\n"
                         "     Lo que este script cree no se puede deshacer salvo a mano en "
                         "Canvas.\n     Usa siempre la simulación antes de la ejecución real.")


# ── Menú ─────────────────────────────────────────────────────────────────────

class Sesion:
    """Periodos, asignaturas y cursos elegidos, con su estado ya leído."""

    def __init__(self, client: CanvasClient, seleccion: Seleccion):
        self.client = client
        self.seleccion = seleccion
        self._estados: Optional[List[EstadoCurso]] = None
        self._errores: List[ResultadoCurso] = []

    @property
    def total_cursos(self) -> int:
        return sum(len(c) for _, c in self.seleccion)

    @property
    def leido(self) -> bool:
        return self._estados is not None

    def estados(self) -> Tuple[List[EstadoCurso], List[ResultadoCurso]]:
        if self._estados is None:
            self._estados, self._errores = leer_cursos(self.client, self.seleccion)
        return self._estados, self._errores

    def refrescar(self) -> None:
        self._estados = None
        self._errores = []


def _operacion(sesion: Sesion, matriculador: Matriculador,
               planificador: Callable[[EstadoCurso], PlanCurso], nombre: str) -> None:
    """Ciclo común de las dos fases: leer, planificar, previsualizar,
    confirmar, ejecutar e informar."""
    estados, errores = sesion.estados()
    if not estados and not errores:
        print(Fore.YELLOW + "\n  No hay cursos que procesar.")
        return

    planes = [planificador(estado) for estado in estados]
    if not mostrar_vista_previa(planes):
        generar_informe([ResultadoCurso(plan=p) for p in planes] + errores,
                        nombre, matriculador.dry_run)
        return

    aviso = ("Se aplicará en Canvas: matrícula temporal como Operador, creación de "
             "subgrupos y asignación de estudiantes.")
    if matriculador.dry_run:
        aviso = "Modo simulación: NO se escribirá nada en Canvas."
    print(Fore.YELLOW + f"\n  {aviso}")
    if not confirmar("\n¿Continuar?"):
        print(Fore.YELLOW + "  Cancelado.")
        return

    resultados = ejecutar(sesion.client, matriculador, planes) + errores
    generar_informe(resultados, nombre, matriculador.dry_run)
    _imprimir_resumen(resultados)
    # Lo escrito deja obsoleta la foto en memoria: el siguiente informe debe
    # volver a leer de Canvas y no describir el estado anterior.
    if not matriculador.dry_run:
        sesion.refrescar()


# ── Elegir pestañas sobre las que operar ─────────────────────────────────────

def _listar_pestanas(estados: List[EstadoCurso]) -> List[Tuple[EstadoCurso, Pestana]]:
    """Todas las pestañas de los cursos leídos, aplanadas y numerables."""
    return [(estado, pestana) for estado in estados for pestana in estado.pestanas]


def _mostrar_pestanas(pares: Sequence[Tuple[EstadoCurso, Pestana]]) -> None:
    print(Fore.CYAN + f"\n  {'#':>4}  {'CURSO SIS':<30} {'PESTAÑA':<26} "
                      f"{'SUBGR.':>7} {'EST.':>6}")
    for numero, (estado, pestana) in enumerate(pares, start=1):
        marca = "*" if pestana.es_canonica else " "
        print(Fore.WHITE + f"  {numero:>4}{marca} {estado.sis[:30]:<30} "
                           f"{pestana.nombre[:26]:<26} {len(pestana.grupos):>7} "
                           f"{pestana.integrantes:>6}")
    print(Fore.WHITE + f"\n  (*) es la pestaña {NOMBRE_CATEGORIA} que gestiona este script")


def elegir_pestanas(pares: Sequence[Tuple[EstadoCurso, Pestana]], verbo: str
                    ) -> List[Tuple[EstadoCurso, Pestana]]:
    """Pide qué pestañas de la lista se van a tocar. Vacío = cancelar.

    Se eligen por número y no por nombre para que lo que se teclea apunte a
    una fila que se está viendo, con su curso y su número de integrantes al
    lado: en un lote, dos cursos distintos tienen pestañas con el mismo
    nombre y solo el número las distingue.
    """
    _mostrar_pestanas(pares)
    print(Fore.WHITE + f"\n  Escribe los números a {verbo} separados por coma, "
                       f"'todas', o ENTER para cancelar.")

    validos = {str(i) for i in range(1, len(pares) + 1)}
    while True:
        respuesta = input(Fore.YELLOW + f"\nPestañas a {verbo}: " + Style.RESET_ALL).strip()
        if not respuesta:
            return []
        if respuesta.lower() in ("todas", "todos", "*"):
            return list(pares)
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        invalidos = [p for p in pedidos if p not in validos]
        if invalidos:
            print(Fore.RED + f"❌ Fuera de rango: {', '.join(invalidos)}")
            continue
        # dict.fromkeys conserva el orden tecleado y quita los repetidos.
        return [pares[int(p) - 1] for p in dict.fromkeys(pedidos)]


def _agrupar_por_curso(elegidas: Sequence[Tuple[EstadoCurso, Pestana]]
                       ) -> List[PlanBorrado]:
    """Un PlanBorrado por curso, con las pestañas que le tocan."""
    planes: Dict[int, PlanBorrado] = {}
    for estado, pestana in elegidas:
        plan = planes.setdefault(estado.course_id, PlanBorrado(estado=estado))
        plan.pestanas.append(pestana)
    return list(planes.values())


# ── Opción: eliminar pestañas ────────────────────────────────────────────────

def operacion_borrado(sesion: Sesion, matriculador: Matriculador) -> None:
    """Elimina pestañas de grupos. Irreversible: respalda y pide confirmación
    escrita antes de tocar nada."""
    estados, _ = sesion.estados()
    pares = _listar_pestanas(estados)
    if not pares:
        print(Fore.YELLOW + "\n  Los cursos seleccionados no tienen ninguna pestaña "
                            "de grupos.")
        return

    titulo("🗑️  Eliminar pestañas de grupos")
    print(Fore.RED + "  ⚠️  Esto BORRA la pestaña, sus subgrupos y todas sus membresías.")
    print(Fore.RED + "     Canvas no tiene papelera: lo borrado no se recupera.")

    elegidas = elegir_pestanas(pares, "eliminar")
    if not elegidas:
        print(Fore.YELLOW + "  Cancelado.")
        return

    planes = _agrupar_por_curso(elegidas)
    subgrupos = sum(len(p.grupos) for _, p in elegidas)
    integrantes = sum(p.integrantes for _, p in elegidas)

    titulo("🔍 Lo que se va a eliminar")
    _mostrar_pestanas(elegidas)
    print(Fore.RED + f"\n  TOTAL: {len(elegidas)} pestaña(s) · {subgrupos} subgrupo(s) · "
                     f"{integrantes} membresía(s) de estudiante")

    # El respaldo se escribe SIEMPRE, incluso en simulación: cuesta un Excel y
    # es lo único que permite reconstruir la distribución si el borrado se
    # aplica sobre lo que no era.
    respaldo = None
    try:
        respaldo = generar_respaldo([(p.estado, p.pestanas) for p in planes], "borrado")
        print(Fore.GREEN + f"\n  💾 Respaldo de la distribución actual: {respaldo}")
    except Exception as e:
        print(Fore.RED + f"\n  ❌ No se pudo escribir el respaldo: {type(e).__name__}: {e}")
        if not confirmar("¿Seguir SIN respaldo?"):
            print(Fore.YELLOW + "  Cancelado.")
            return

    if matriculador.dry_run:
        print(Fore.YELLOW + "\n  Modo simulación: NO se borrará nada en Canvas.")
        if not confirmar("\n¿Simular el borrado?"):
            print(Fore.YELLOW + "  Cancelado.")
            return
    else:
        print(Fore.RED + "\n  Esta acción es DEFINITIVA y no se puede deshacer.")
        # No es un s/n: una tecla de más no puede vaciar los grupos de un
        # curso en producción.
        escrito = input(Fore.YELLOW + "  Escribe BORRAR en mayúsculas para confirmar: "
                        + Style.RESET_ALL).strip()
        if escrito != "BORRAR":
            print(Fore.YELLOW + "  Cancelado: no se escribió BORRAR.")
            return

    titulo(f"{'🧪 SIMULACIÓN' if matriculador.dry_run else '🗑️  BORRADO REAL'} — "
           f"{len(planes)} curso(s)")
    resultados = []
    barra = tqdm(planes, desc="  Borrando", unit="curso",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="red")
    try:
        for plan in barra:
            try:
                resultado = ejecutar_borrado(sesion.client, matriculador, plan)
            except KeyboardInterrupt:
                raise
            except Exception as e:
                resultado = ResultadoBorrado(plan=plan)
                resultado.errores.append(f"{type(e).__name__}: {e}")
            resultados.append(resultado)
            if resultado.errores:
                tqdm.write(Fore.RED + f"  ❌ {plan.estado.sis}: {resultado.errores[0]}")
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n⏹️  Cancelado. Lo ya borrado no se recupera; "
                            "el resto no se tocó.")
    finally:
        barra.close()

    generar_informe_borrado(resultados, matriculador.dry_run, respaldo)
    borradas = sum(r.borradas for r in resultados)
    con_error = [r for r in resultados if r.errores]
    print(Fore.WHITE + f"   Pestañas eliminadas:     {borradas}")
    if con_error:
        print(Fore.RED + f"   ❌ Cursos con error:      {len(con_error)}")
    if not matriculador.dry_run and borradas:
        sesion.refrescar()


# ── Opción: renombrar al estándar ────────────────────────────────────────────

def operacion_renombrado(sesion: Sesion, matriculador: Matriculador) -> None:
    """Lleva una pestaña existente y sus grupos a SUBGRUPOS / SUBGRUPOS N,
    conservando intacta la distribución de estudiantes."""
    estados, _ = sesion.estados()
    pares = _listar_pestanas(estados)
    if not pares:
        print(Fore.YELLOW + "\n  Los cursos seleccionados no tienen ninguna pestaña "
                            "de grupos.")
        return

    titulo("🏷️  Renombrar una pestaña al estándar SUBGRUPOS")
    print(Fore.WHITE + f"  La pestaña pasa a llamarse {NOMBRE_CATEGORIA} y sus grupos "
                       f"{PREFIJO_GRUPO} 1, {PREFIJO_GRUPO} 2...")
    print(Fore.WHITE + "  NO se mueve a ningún estudiante: solo cambian los nombres.")

    elegidas = elegir_pestanas(pares, "renombrar")
    if not elegidas:
        print(Fore.YELLOW + "  Cancelado.")
        return

    planes = [planificar_renombrado(estado, pestana) for estado, pestana in elegidas]
    con_trabajo = [p for p in planes if p.hay_trabajo]
    omitidos = [p for p in planes if p.omitido]

    titulo("🔍 Vista previa")
    if omitidos:
        print(Fore.YELLOW + f"  {len(omitidos)} pestaña(s) se omiten:")
        for plan in omitidos[:10]:
            print(Fore.WHITE + f"    · {plan.estado.sis} / {plan.pestana.nombre}: "
                               f"{plan.omitido}")
        if len(omitidos) > 10:
            print(Fore.WHITE + f"    ... y {len(omitidos) - 10} más (todas en el informe)")

    if not con_trabajo:
        print(Fore.YELLOW + "\n  No hay nada que renombrar.")
        generar_informe_renombrado([ResultadoRenombrado(plan=p) for p in planes],
                                   matriculador.dry_run)
        return

    for plan in con_trabajo[:15]:
        cabecera = (f"{plan.pestana.nombre} → {plan.nombre_pestana}"
                    if plan.nombre_pestana else f"{plan.pestana.nombre} (ya se llama bien)")
        print(Fore.CYAN + f"\n  {plan.estado.sis} · {cabecera}")
        for grupo, nombre_nuevo in plan.grupos[:6]:
            integrantes = len(plan.pestana.miembros.get(int(grupo["id"]), []))
            print(Fore.WHITE + f"    · {str(grupo.get('name'))[:28]:<28} → "
                               f"{nombre_nuevo:<16} ({integrantes} est.)")
        if len(plan.grupos) > 6:
            print(Fore.WHITE + f"    ... y {len(plan.grupos) - 6} subgrupo(s) más")
    if len(con_trabajo) > 15:
        print(Fore.WHITE + f"\n  ... y {len(con_trabajo) - 15} pestaña(s) más")

    print(Fore.CYAN + f"\n  TOTAL: {len(con_trabajo)} pestaña(s) · "
                      f"{sum(len(p.grupos) for p in con_trabajo)} subgrupo(s) a renombrar")

    # El respaldo se escribe ANTES de confirmar y también en simulación: es lo
    # único que guarda los nombres originales. Renombrar se deshace volviendo a
    # renombrar, pero solo si alguien anotó cómo se llamaba cada grupo; después
    # de pasar quince a "SUBGRUPOS 1..15" nadie recuerda cuál era "Equipo
    # Delta". Lleva además el nombre nuevo de cada uno, así que sirve de mapa
    # de ida y vuelta.
    respaldo = None
    try:
        nombres_nuevos = {int(g["id"]): nuevo
                          for plan in con_trabajo for g, nuevo in plan.grupos}
        respaldo = generar_respaldo(
            [(plan.estado, [plan.pestana]) for plan in con_trabajo],
            "renombrado", nombres_nuevos)
        print(Fore.GREEN + f"\n  💾 Respaldo de los nombres y la distribución actual: {respaldo}")
    except Exception as e:
        print(Fore.RED + f"\n  ❌ No se pudo escribir el respaldo: {type(e).__name__}: {e}")
        if not confirmar("¿Seguir SIN respaldo?"):
            print(Fore.YELLOW + "  Cancelado.")
            return

    aviso = "Se renombrará en Canvas. No se mueve ningún estudiante."
    if matriculador.dry_run:
        aviso = "Modo simulación: NO se escribirá nada en Canvas."
    print(Fore.YELLOW + f"\n  {aviso}")
    if not confirmar("\n¿Continuar?"):
        print(Fore.YELLOW + "  Cancelado.")
        return

    titulo(f"{'🧪 SIMULACIÓN' if matriculador.dry_run else '🚀 EJECUCIÓN REAL'} — "
           f"{len(con_trabajo)} pestaña(s)")
    resultados = [ResultadoRenombrado(plan=p) for p in planes if not p.hay_trabajo]
    barra = tqdm(con_trabajo, desc="  Renombrando", unit="pestaña",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="green")
    try:
        for plan in barra:
            try:
                resultado = ejecutar_renombrado(sesion.client, matriculador, plan)
            except KeyboardInterrupt:
                raise
            except Exception as e:
                resultado = ResultadoRenombrado(plan=plan)
                resultado.errores.append(f"{type(e).__name__}: {e}")
            resultados.append(resultado)
            if resultado.errores:
                tqdm.write(Fore.RED + f"  ❌ {plan.estado.sis}: {resultado.errores[0]}")
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n⏹️  Cancelado. Lo ya renombrado quedó aplicado.")
    finally:
        barra.close()

    generar_informe_renombrado(resultados, matriculador.dry_run, respaldo)
    renombrados = sum(r.grupos_renombrados for r in resultados)
    pestanas = sum(1 for r in resultados if r.pestana_renombrada)
    con_error = [r for r in resultados if r.errores]
    print(Fore.WHITE + f"   Pestañas renombradas:    {pestanas}")
    print(Fore.WHITE + f"   Subgrupos renombrados:   {renombrados}")
    if con_error:
        print(Fore.RED + f"   ❌ Con error:             {len(con_error)}")
    if not matriculador.dry_run and (renombrados or pestanas):
        sesion.refrescar()


def _imprimir_resumen(resultados: List[ResultadoCurso]) -> None:
    creados = sum(r.grupos_creados for r in resultados)
    asignados = sum(1 for r in resultados for a in r.asignaciones if a["Resultado"] == "OK")
    con_error = [r for r in resultados if r.errores]
    print(Fore.WHITE + f"   Subgrupos creados:       {creados}")
    print(Fore.WHITE + f"   Estudiantes asignados:   {asignados}")
    if con_error:
        print(Fore.RED + f"   ❌ Cursos con error:      {len(con_error)}")


def _seleccionar_todo(client: CanvasClient, df_terms: pd.DataFrame,
                      asignaturas: List[Asignatura]) -> Optional[Seleccion]:
    """Los cursos con los que se va a trabajar, por cualquiera de las tres
    vías (catálogo, ID de la URL, archivo de ID SIS). None si el usuario
    decide salir."""
    return seleccionar_cursos_libre(client, df_terms, asignaturas, _catalogo().name)


def main():
    if not config.validate():
        sys.exit(1)

    titulo("👥 Canvas LMS — SUBGRUPOS de trabajo por curso")

    try:
        df_terms = cargar_terms()
    except (FileNotFoundError, ValueError) as e:
        print(Fore.RED + f"\n❌ No se pudo leer el archivo de periodos:\n{e}")
        sys.exit(1)
    try:
        asignaturas = _cargar_asignaturas()
    except AsignaturasNoEncontradas as e:
        print(Fore.RED + f"\n❌ {e}")
        sys.exit(1)

    client = CanvasClient()
    yo = client.get("users/self", operation="Identificar al usuario del token")
    if not yo:
        print(Fore.RED + "\n❌ No se pudo identificar al usuario del token.")
        sys.exit(1)
    print(Fore.WHITE + f"\n  Usuario del token: {yo.get('name')} ({yo.get('login_id')}) "
                       f"· id {yo.get('id')}")
    print(Fore.WHITE + f"  Asignaturas activas: {len(asignaturas)}")
    # El informe de pendientes necesita la facultad de cada codigo. Se arma
    # aqui, con el catalogo ya cargado, y no dentro del informe: asi una fila
    # sin FACULTAD se nota al arrancar y no al enviar el correo.
    facultades = {a.codigo: a.facultad for a in asignaturas}
    sin_facultad = [c for c, f in facultades.items() if not f]
    if sin_facultad:
        print(Fore.YELLOW + f"  ⚠️  {len(sin_facultad)} asignatura(s) sin FACULTAD en el "
                            f"catálogo: {', '.join(sin_facultad[:5])}"
                            + (" …" if len(sin_facultad) > 5 else ""))
        print(Fore.YELLOW + "      Saldrán en la hoja 'SIN FACULTAD' del informe.")

    diario = DiarioMatriculas(DIARIO_MATRICULAS,
                              avisar=lambda m: print(Fore.YELLOW + f"⚠️  {m}"))
    if diario.pendientes:
        print(Fore.YELLOW + f"\n  ⚠️  Hay {len(diario.pendientes)} matrícula(s) de Operador sin "
                            "retirar de una corrida anterior.")
        limpiar_matriculas_pendientes(client, int(yo["id"]), diario)

    dry_run = preguntar_modo()
    matriculador = Matriculador(client, int(yo["id"]), diario, dry_run=dry_run,
                                activo=MATRICULAR_OPERADOR)

    seleccion = _seleccionar_todo(client, df_terms, asignaturas)
    if not seleccion:
        print(Fore.YELLOW + "\n👋 Hasta pronto.")
        return
    sesion = Sesion(client, seleccion)

    while True:
        modo = "🧪 simulación" if dry_run else "🚀 ejecución real"
        titulo(f"🧭 Menú — {sesion.total_cursos} curso(s) · {modo}")
        print(Fore.WHITE + "  1) 🆕 Crear la pestaña SUBGRUPOS y distribuir a los matriculados")
        print(Fore.WHITE + "  2) ➕ Distribuir a los estudiantes nuevos (sin mover a nadie)")
        print(Fore.WHITE + "  3) 🏷️  Renombrar una pestaña existente al estándar SUBGRUPOS")
        print(Fore.RED   + "  4) 🗑️  Eliminar pestañas de grupos (irreversible)")
        print(Fore.WHITE + "  5) 📋 Informe del estado actual (solo lectura)")
        print(Fore.WHITE + "  6) 📤 Informe de pendientes por asignar (para coordinadores)")
        print(Fore.WHITE + "  7) 📧 Cuerpo del correo para los coordinadores (listo para copiar)")
        print(Fore.WHITE + "  8) 🔄 Releer los cursos desde Canvas")
        print(Fore.WHITE + "  9) 📆 Cambiar los cursos (periodo/asignatura, ID de URL o archivo SIS)")
        print(Fore.WHITE + " 10) 🧹 Limpiar matrículas de Operador pendientes")
        print(Fore.WHITE + " 11) 🔬 Diagnóstico de permisos de escritura")
        print(Fore.WHITE + " 12) 🚪 Salir")

        opcion = input(Fore.YELLOW + "\nElige una opción [1-12]: " + Style.RESET_ALL).strip()

        if opcion == "1":
            _protegido(lambda: _operacion(sesion, matriculador, planificar_creacion, "creacion"))
        elif opcion == "2":
            _protegido(lambda: _operacion(sesion, matriculador, planificar_nuevos, "distribucion"))
        elif opcion == "3":
            _protegido(lambda: operacion_renombrado(sesion, matriculador))
        elif opcion == "4":
            _protegido(lambda: operacion_borrado(sesion, matriculador))
        elif opcion == "5":
            _protegido(lambda: generar_informe_estado(sesion.estados()[0]))
        elif opcion == "6":
            _protegido(lambda: generar_informe_pendientes(
                sesion.estados()[0], facultades))
        elif opcion == "7":
            _protegido(lambda: generar_cuerpo_correo(
                sesion.estados()[0], facultades))
        elif opcion == "8":
            sesion.refrescar()
            print(Fore.GREEN + "\n✅ Datos descartados: la próxima acción vuelve a leer de Canvas.")
        elif opcion == "9":
            nueva = _seleccionar_todo(client, df_terms, asignaturas)
            if nueva:
                sesion = Sesion(client, nueva)
        elif opcion == "10":
            _protegido(lambda: limpiar_matriculas_pendientes(client, int(yo["id"]), diario))
        elif opcion == "11":
            _protegido(lambda: diagnosticar_permisos(client, matriculador))
        elif opcion == "12":
            if diario.pendientes:
                print(Fore.RED + f"\n⚠️  Quedan {len(diario.pendientes)} matrícula(s) de Operador "
                                 "sin retirar. Usa la opción 10 antes de salir.")
                if not confirmar("¿Salir de todas formas?"):
                    continue
            print(Fore.YELLOW + "\n👋 Hasta pronto.")
            break
        else:
            print(Fore.RED + "❌ Opción inválida, elige entre 1 y 12.")


def _protegido(accion: Callable[[], object]) -> None:
    """Ejecuta una opción del menú sin que un fallo se lleve la sesión.

    Volver al menú importa más aquí que en un script de solo lectura: si una
    excepción terminara el proceso, se perderían los periodos elegidos y —peor—
    el acceso a la opción de limpiar matrículas.
    """
    try:
        accion()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n⏹️  Cancelado; vuelves al menú.")
    except CanvasAPIError as e:
        print(Fore.RED + f"\n❌ La API de Canvas falló: {e}")
    except PermissionError as e:
        print(Fore.RED + f"\n❌ No se pudo escribir el Excel: {e}")
        print(Fore.WHITE + "   ¿Lo tienes abierto? Ciérralo y vuelve a intentar.")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado: {type(e).__name__}: {e}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

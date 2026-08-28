#!/usr/bin/env python3
"""
Creación y mantenimiento de SUBGRUPOS de trabajo en los cursos de Canvas.

Lo que en la página de Personas se ve como una PESTAÑA es un group_category
de Canvas, y los subgrupos que viven dentro son groups:

    Curso ── group_category "SUBGRUPOS"      <- la pestaña
              ├── group "SUBGRUPOS 1"        <- el subgrupo
              │     └── memberships: user_id, user_id, ...
              └── group "SUBGRUPOS 2"

El script trabaja en dos fases, que son dos opciones distintas del menú:

  1. CREAR      Crea la pestaña SUBGRUPOS y reparte a TODOS los estudiantes
                matriculados en ese momento. Solo actúa si la pestaña no
                existe todavía; si ya está, manda a la fase 2 en vez de
                duplicarla.
  2. DISTRIBUIR Toma a los estudiantes que se matricularon DESPUÉS y los
                acomoda sin mover a nadie de su subgrupo actual.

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
    DELETE group_categories/{id}            403   NI SIQUIERA como Operador
    DELETE groups/{id}                      403   NI SIQUIERA como Operador

O sea: el token ya puede crear todo lo que este script necesita sin
matricularse, y en cambio NO puede borrar nada ni con el rol Operador puesto.
Se mantiene el ciclo de matriculación porque así se pidió y porque no estorba
(está verificado de punta a punta: alta con role_id 35, operación, baja con
task=delete). Para desactivarlo basta poner MATRICULAR_OPERADOR = False.

Consecuencia que sí cambia cómo hay que usar el script: NO HAY DESHACER. Una
pestaña o un subgrupo creados por error solo se borran a mano desde la
interfaz de Canvas. Por eso la simulación no es un adorno: es la única
oportunidad de ver el reparto antes de que sea permanente.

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

Los cursos se eligen por PERIODO (contra data/00_terms/terms_power_bi.csv,
igual que 03_informe_actividades.py) y por ASIGNATURA (contra
data/00_asignaturas/asignaturas_subgrupos.csv). Un código de asignatura como
IPA-51176 selecciona todos los cursos del periodo cuyo sis_course_id sea
IPA-51176-<INGRESO>-<NRC>: cada NRC es un curso independiente en Canvas y
lleva su propia pestaña con su propia numeración desde 1. Las aulas máster
(sis_course_id sin NRC, como IPA-51176-000000) quedan fuera por construcción.

Cada corrida escribe un Excel consolidado en data/03_users/subgrupos/.
"""

import json
import random
import re
import sys
import threading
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
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.io_utils import generate_timestamp
from canvas_toolkit.terms import PeriodoSeleccionado, cargar_terms
from canvas_toolkit.cli import (
    confirmar, elegir_opcion, menu_nivel, pedir_periodos,
    pedir_periodos_vigentes, pedir_term_ids, preguntar_modo,
)

init(autoreset=True)

BAR = "─" * 62
RAIZ = Path(__file__).resolve().parents[3]
OUTPUT_DIR = RAIZ / "data" / "03_users" / "subgrupos"
ASIGNATURAS_CSV = RAIZ / "data" / "00_asignaturas" / "asignaturas_subgrupos.csv"
DIARIO_MATRICULAS = OUTPUT_DIR / "matriculas_pendientes.json"

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID

# Rol con permisos para gestionar grupos dentro de un curso. Verificado
# contra la API: es un rol personalizado de la cuenta, derivado de
# TeacherEnrollment. El token no puede leer accounts/{id}/roles (403), así
# que el id va fijo aquí en vez de resolverse por nombre en caliente.
ROLE_OPERADOR_ID = 35
ROLE_OPERADOR_NOMBRE = "Operador"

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


# ── Asignaturas ──────────────────────────────────────────────────────────────

# IPA-51176-202680-PL2-10092
#  └─ código ─┘ └ingreso┘ └NRC
# El NRC final es lo que distingue un curso real de un aula máster
# (IPA-51176-000000), que no tiene estudiantes y no debe recibir subgrupos.
PATRON_SIS_CURSO = re.compile(
    r"^(?P<codigo>[A-Za-z]+-\d+)-(?P<ingreso>\d{6}-[A-Za-z0-9]+)-(?P<nrc>\d+)$"
)

PATRON_CODIGO = re.compile(r"^[A-Za-z]+-\d+$")


@dataclass(frozen=True)
class Asignatura:
    codigo: str
    nombre: str

    def __str__(self) -> str:
        return f"{self.codigo} — {self.nombre}" if self.nombre else self.codigo


class AsignaturasNoEncontradas(Exception):
    pass


def _codificacion(path: Path) -> str:
    """La codificación con la que el archivo se deja leer.

    "Guardar como CSV" en Excel produce Windows-1252, no UTF-8, así que una
    tilde en el nombre de una asignatura bastaba para tumbar la carga con un
    UnicodeDecodeError que no decía nada útil. cp1252 nunca falla al decodificar
    (todo byte es un carácter válido), por eso va de último: si el archivo sí
    era UTF-8, ya se resolvió antes y no se corrompen los acentos.
    """
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            path.read_text(encoding=codificacion)
            return codificacion
        except UnicodeDecodeError:
            continue
    return "cp1252"


def _separador(path: Path, codificacion: str) -> str:
    """El separador real del CSV: coma o punto y coma.

    Excel en configuración regional española guarda los .csv con punto y coma,
    así que el archivo cambia de separador según quién lo haya tocado por
    última vez. Se decide mirando la primera línea con contenido en vez de
    imponer uno.
    """
    with path.open(encoding=codificacion) as f:
        for linea in f:
            linea = linea.strip()
            if linea and not linea.startswith("#"):
                return ";" if linea.count(";") > linea.count(",") else ","
    return ","


def cargar_asignaturas(path: Path = ASIGNATURAS_CSV) -> List[Asignatura]:
    """Lee el CSV de asignaturas y devuelve las marcadas como activas.

    Los códigos mal formados se descartan con un aviso en vez de tumbar la
    carga: el archivo lo mantiene una persona a mano y una fila con un dedazo
    no debe impedir procesar las otras veinte.
    """
    if not path.is_file():
        raise AsignaturasNoEncontradas(
            f"No se encontró el archivo de asignaturas en {path}.\n"
            "Debe tener las columnas CODIGO,NOMBRE,ACTIVO (ver la plantilla del repo)."
        )

    codificacion = _codificacion(path)
    df = pd.read_csv(path, comment="#", encoding=codificacion, dtype=str,
                     sep=_separador(path, codificacion))
    df.columns = [str(c).strip().upper() for c in df.columns]
    faltantes = [c for c in ("CODIGO", "NOMBRE", "ACTIVO") if c not in df.columns]
    if faltantes:
        raise AsignaturasNoEncontradas(
            f"A {path.name} le faltan columnas: {', '.join(faltantes)}"
        )

    asignaturas: List[Asignatura] = []
    vistos: set = set()
    for _, fila in df.iterrows():
        codigo = str(fila.get("CODIGO") or "").strip().upper()
        if not codigo:
            continue
        # Ausente o vacío se interpreta como activa: lo natural al agregar una
        # fila a mano es escribir el código y olvidar la última columna.
        activo = str(fila.get("ACTIVO") or "S").strip().upper()
        if activo not in ("S", "SI", "SÍ", "1", "TRUE"):
            continue
        if not PATRON_CODIGO.match(codigo):
            print(Fore.YELLOW + f"⚠️  Código ignorado por formato inválido: '{codigo}' "
                                "(se espera algo como IPA-51176)")
            continue
        if codigo in vistos:
            print(Fore.YELLOW + f"⚠️  Código repetido, se usa una sola vez: {codigo}")
            continue
        vistos.add(codigo)
        nombre = str(fila.get("NOMBRE") or "").strip()
        asignaturas.append(Asignatura(codigo=codigo, nombre="" if nombre == "nan" else nombre))

    if not asignaturas:
        raise AsignaturasNoEncontradas(
            f"{path.name} no tiene ninguna asignatura activa (columna ACTIVO en 'S')."
        )
    return asignaturas


def codigo_de(curso: dict) -> Optional[str]:
    """El código <PROGRAMA>-<MATERIA> de un curso, o None si su sis_course_id
    no es el de un curso real (aula máster, curso sin SIS, formato raro)."""
    coincidencia = PATRON_SIS_CURSO.match(str(curso.get("sis_course_id") or "").strip())
    return coincidencia.group("codigo").upper() if coincidencia else None


def filtrar_cursos(cursos: Sequence[dict], asignaturas: Sequence[Asignatura]) -> List[dict]:
    """Los cursos del periodo que pertenecen a alguna de las asignaturas.

    El emparejamiento es por el código completo del sis_course_id y no por
    'contiene': con una búsqueda de subcadena, el código IPA-5117 arrastraría
    también IPA-51176 y IPA-51170.
    """
    codigos = {a.codigo for a in asignaturas}
    return [c for c in cursos if codigo_de(c) in codigos]


# ── Reparto (lógica pura, sin Canvas) ────────────────────────────────────────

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
class EstadoCurso:
    """Foto del curso antes de tocar nada."""
    periodo: PeriodoSeleccionado
    curso: dict
    estudiantes: List[dict] = field(default_factory=list)
    categoria: Optional[dict] = None
    grupos: List[dict] = field(default_factory=list)
    # group_id -> estudiantes que lo integran, ya cruzados con la matrícula
    miembros: Dict[int, List[dict]] = field(default_factory=dict)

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
    for categoria in categorias:
        if str(categoria.get("name") or "").strip().upper() == NOMBRE_CATEGORIA:
            estado.categoria = categoria
            break

    if estado.categoria is None:
        return estado

    cat_id = estado.categoria["id"]
    # Se ordenan por su número y no por el nombre: alfabéticamente,
    # "SUBGRUPOS 10" va antes que "SUBGRUPOS 2" y el informe saldría
    # desordenado. Los que no sigan la convención van al final.
    estado.grupos = sorted(
        client.paginate(f"group_categories/{cat_id}/groups", params={"per_page": 100},
                        operation=f"Listar subgrupos de la pestaña {cat_id}"),
        key=lambda g: (numero_de_grupo(g.get("name", "")) or 10 ** 6, str(g.get("name", ""))),
    )

    # Se piden los integrantes reales de cada subgrupo en vez de fiarse de
    # members_count: ese contador incluye a cualquiera que esté en el grupo
    # (incluidos docentes añadidos a mano) y no dice QUIÉN está, que es lo que
    # necesita el informe.
    por_id = {e["id"]: e for e in estado.estudiantes}
    for grupo in estado.grupos:
        integrantes = list(client.paginate(
            f"groups/{grupo['id']}/users", params={"per_page": 100},
            operation=f"Listar integrantes del subgrupo {grupo['id']}",
        ))
        estado.miembros[int(grupo["id"])] = [por_id.get(u["id"], u) for u in integrantes]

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

class DiarioMatriculas:
    """Registro en disco de las matrículas de Operador creadas por el script.

    Se escribe ANTES de llamar a la API (con enrollment_id en null) y se
    completa con el id al volver. Ese orden es el que hace útil el diario: si
    el proceso muere entre el POST y la respuesta, la entrada ya existe y la
    limpieza puede ir a buscar la matrícula al curso.

    El archivo se reescribe entero en cada cambio (son decenas de entradas,
    no miles) y de forma atómica, para que un corte no lo deje truncado.
    """

    def __init__(self, path: Path = DIARIO_MATRICULAS):
        self.path = path
        self._lock = threading.Lock()
        self.pendientes: List[dict] = self._leer()

    def _leer(self) -> List[dict]:
        if not self.path.is_file():
            return []
        try:
            datos = json.loads(self.path.read_text(encoding="utf-8"))
            return list(datos.get("pendientes", []))
        except (json.JSONDecodeError, OSError, AttributeError):
            print(Fore.YELLOW + f"⚠️  El diario de matrículas ({self.path.name}) está ilegible; "
                                "se empieza uno nuevo.")
            return []

    def _guardar(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        parcial = self.path.with_suffix(".json.parcial")
        parcial.write_text(
            json.dumps({"actualizado": datetime.now().isoformat(timespec="seconds"),
                        "pendientes": self.pendientes}, indent=2, ensure_ascii=False),
            encoding="utf-8")
        parcial.replace(self.path)

    def anotar(self, course_id: int, sis: str) -> dict:
        entrada = {"course_id": int(course_id), "sis": sis, "enrollment_id": None,
                   "creado": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            self.pendientes.append(entrada)
            self._guardar()
        return entrada

    def confirmar_id(self, entrada: dict, enrollment_id: Optional[int]) -> None:
        with self._lock:
            entrada["enrollment_id"] = enrollment_id
            self._guardar()

    def cerrar(self, entrada: dict) -> None:
        with self._lock:
            if entrada in self.pendientes:
                self.pendientes.remove(entrada)
            self._guardar()


class Matriculador:
    """Alta y baja del rol Operador en un curso, con diario y sin efectos
    colaterales sobre matrículas ajenas al script."""

    def __init__(self, client: CanvasClient, user_id: int, diario: DiarioMatriculas,
                 dry_run: bool = False):
        self.client = client
        self.user_id = user_id
        self.diario = diario
        self.dry_run = dry_run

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

    def entrar(self, course_id: int, sis: str = "") -> Tuple[Optional[dict], str]:
        """Matricula como Operador si hace falta.

        Devuelve (entrada del diario, motivo). La entrada es None cuando no se
        creó nada — porque ya estaba matriculado o porque es simulación — y en
        ese caso `salir` no tiene nada que retirar.
        """
        if not MATRICULAR_OPERADOR:
            return None, "matrícula desactivada (MATRICULAR_OPERADOR = False)"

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


def limpiar_matriculas_pendientes(client: CanvasClient, user_id: int,
                                   diario: DiarioMatriculas) -> None:
    """Retira las matrículas que quedaron abiertas por una corrida anterior.

    Las entradas sin enrollment_id (el proceso murió entre el POST y la
    respuesta) se resuelven preguntándole al curso qué matrícula de Operador
    tiene ese usuario, en vez de darlas por perdidas.
    """
    titulo("🧹 Matrículas de Operador pendientes")
    if not diario.pendientes:
        print(Fore.GREEN + "  ✅ No hay ninguna pendiente: no quedaste matriculado en ningún "
                           "curso por este script.")
        return

    print(Fore.YELLOW + f"  Hay {len(diario.pendientes)} matrícula(s) sin retirar:")
    for entrada in diario.pendientes:
        print(Fore.WHITE + f"    curso {entrada['course_id']} ({entrada.get('sis') or 's/ SIS'}) "
                           f"· matrícula {entrada.get('enrollment_id') or 'sin id'} "
                           f"· desde {entrada.get('creado', '?')}")

    if not confirmar("\n¿Retirarlas todas ahora?"):
        print(Fore.YELLOW + "  Se dejan como están.")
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
                print(Fore.WHITE + f"  ℹ️  Curso {course_id}: no hay matrícula de Operador; "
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
            print(Fore.GREEN + f"  ✅ Curso {course_id}: matrícula retirada.")
        else:
            fallidas += 1
            print(Fore.RED + f"  ❌ Curso {course_id}: no se pudo retirar la matrícula "
                             f"{enrollment_id}.")

    print(Fore.WHITE + f"\n  {retiradas} retirada(s), {fallidas} con error.")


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


def _estado_texto(resultado: ResultadoCurso) -> str:
    if resultado.plan.omitido:
        return "Omitido"
    if resultado.errores:
        return "Con errores"
    if not resultado.plan.hay_trabajo:
        return "Sin cambios"
    return "OK"


def generar_informe_estado(estados: List[EstadoCurso]) -> Path:
    """Informe de solo lectura: qué subgrupos hay y quién los integra ahora."""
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
            "Tiene_Pestana": "Sí" if estado.categoria else "No",
            "Subgrupos": len(estado.grupos),
            "Asignados": len(estado.asignados),
            "Sin_Asignar": len(estado.sin_asignar),
        })
        for grupo in estado.grupos:
            integrantes = estado.miembros.get(int(grupo["id"]), [])
            filas_subgrupo.append({
                **base, "Subgrupo": grupo.get("name", ""), "Integrantes": len(integrantes),
            })
            for estudiante in integrantes:
                filas_integrante.append({
                    **base, "Subgrupo": grupo.get("name", ""),
                    "Estudiante_ID": estudiante.get("id"),
                    "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
                    "Estudiante_Nombre": estudiante.get("name") or "",
                })
        for estudiante in estado.sin_asignar:
            filas_integrante.append({
                **base, "Subgrupo": "(sin asignar)",
                "Estudiante_ID": estudiante.get("id"),
                "Estudiante_SIS_ID": estudiante.get("sis_user_id") or "",
                "Estudiante_Nombre": estudiante.get("name") or "",
            })

    path = OUTPUT_DIR / f"subgrupos_estado_{generate_timestamp()}.xlsx"
    columnas_curso = ["Periodo", "Codigo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                      "Estudiantes_Activos", "Tiene_Pestana", "Subgrupos", "Asignados",
                      "Sin_Asignar"]
    columnas_integrante = ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre", "Subgrupo",
                           "Estudiante_ID", "Estudiante_SIS_ID", "Estudiante_Nombre"]
    with _excel(path) as writer:
        _a_dataframe(filas_curso, columnas_curso).to_excel(
            writer, sheet_name="Cursos", index=False)
        _a_dataframe(filas_subgrupo, ["Periodo", "Curso_ID", "Curso_SIS_ID", "Curso_Nombre",
                                      "Subgrupo", "Integrantes"]).to_excel(
            writer, sheet_name="Subgrupos", index=False)
        _a_dataframe(filas_integrante, columnas_integrante).to_excel(
            writer, sheet_name="Integrantes", index=False)

    print(Fore.GREEN + f"\n✅ Informe: {path}")
    return path


# ── Recorrido de cursos ──────────────────────────────────────────────────────

Seleccion = List[Tuple[PeriodoSeleccionado, List[dict]]]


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


# ── Selección de periodos y asignaturas ──────────────────────────────────────

def _listar_cursos(client: CanvasClient, term_id: str) -> List[dict]:
    return list(client.paginate(
        f"accounts/{ACCOUNT_ID}/courses",
        params={"enrollment_term_id": term_id, "per_page": 100},
        operation=f"Listar cursos del periodo {term_id}",
    ))


def seleccionar_periodos(df_terms: pd.DataFrame) -> List[PeriodoSeleccionado]:
    """Elige nivel de estudio y periodos. Lista vacía si el usuario sale."""
    while True:
        continuar, nivel = menu_nivel(incluir_todos=True)
        if not continuar:
            return []

        opcion = elegir_opcion(
            f"{nivel or 'Todos los niveles'} — ¿en qué periodos vas a trabajar?", [
                "Periodos vigentes y futuros (lote)",
                "Uno o varios periodos por INGRESO",
                "IDs de término de Canvas (periodos que aún no están en el CSV)",
                "Volver al nivel de estudio",
            ])
        if opcion == "4":
            continue
        if opcion == "1":
            periodos = [PeriodoSeleccionado.desde_periodo(p)
                        for p in pedir_periodos_vigentes(df_terms, nivel)]
        elif opcion == "2":
            periodos = [PeriodoSeleccionado.desde_periodo(p)
                        for p in pedir_periodos(df_terms, nivel)]
        else:
            periodos = [PeriodoSeleccionado.desde_term_id(i, df_terms)
                        for i in pedir_term_ids()]
        if periodos:
            return periodos


def seleccionar_asignaturas(asignaturas: List[Asignatura]) -> List[Asignatura]:
    """Todas las asignaturas activas, o un subconjunto elegido a mano."""
    opcion = elegir_opcion(
        f"Asignaturas ({len(asignaturas)} activas en {ASIGNATURAS_CSV.name})", [
            "Todas las asignaturas activas",
            "Elegir asignaturas específicas",
        ])
    if opcion == "1":
        return asignaturas

    print(Fore.CYAN + "\nAsignaturas disponibles:")
    for numero, asignatura in enumerate(asignaturas, start=1):
        print(Fore.WHITE + f"  {numero:>3}. {asignatura}")
    print(Fore.WHITE + "\n  Escribe los números separados por coma (ej. 1,3,7).")

    validos = {str(i) for i in range(1, len(asignaturas) + 1)}
    while True:
        respuesta = input(Fore.YELLOW + "\nAsignaturas: " + Style.RESET_ALL).strip()
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        invalidos = [p for p in pedidos if p not in validos]
        if invalidos:
            print(Fore.RED + f"❌ Fuera de rango: {', '.join(invalidos)}")
            continue
        if not pedidos:
            print(Fore.RED + "❌ No elegiste ninguna.")
            continue
        # dict.fromkeys y no set: conserva el orden en que se tecleó y quita
        # los repetidos.
        return [asignaturas[int(p) - 1] for p in dict.fromkeys(pedidos)]


def resolver_cursos(client: CanvasClient, periodos: List[PeriodoSeleccionado],
                    asignaturas: List[Asignatura]) -> Seleccion:
    """Cursos de cada periodo que pertenecen a las asignaturas elegidas."""
    titulo("📥 Buscando cursos de las asignaturas seleccionadas")
    seleccion: Seleccion = []
    for periodo in periodos:
        try:
            cursos = _listar_cursos(client, periodo.term_id)
        except CanvasAPIError as e:
            print(Fore.RED + f"  ❌ {periodo.etiqueta} (término {periodo.term_id}): {e}")
            continue
        filtrados = filtrar_cursos(cursos, asignaturas)
        icono = "✅" if filtrados else "⚠️ "
        print(Fore.WHITE + f"  {icono} {periodo.etiqueta}: {len(filtrados)} curso(s) "
                           f"de {len(cursos)} en el periodo")
        if filtrados:
            seleccion.append((periodo, filtrados))
    return seleccion


def nrc_de(curso: dict) -> str:
    """El NRC (último tramo del sis_course_id), o cadena vacía si no lo tiene."""
    coincidencia = PATRON_SIS_CURSO.match(str(curso.get("sis_course_id") or "").strip())
    return coincidencia.group("nrc") if coincidencia else ""


def _emparejar_cursos(plano: List[Tuple[PeriodoSeleccionado, dict]],
                      pedidos: Sequence[str]
                      ) -> Tuple[List[Tuple[PeriodoSeleccionado, dict]], List[str]]:
    """Resuelve lo tecleado contra la lista mostrada.

    Cada token puede ser el número de la lista, el ID de Canvas o el NRC:
    quien opera tiene a mano el NRC (es lo que aparece en el SIS) y el ID de
    Canvas (es lo que sale en la URL), y obligar a traducir uno al otro solo
    invita a equivocarse de curso.
    """
    elegidos: List[Tuple[PeriodoSeleccionado, dict]] = []
    sin_encontrar: List[str] = []
    vistos: set = set()
    for pedido in pedidos:
        encontrados = [(periodo, curso)
                       for indice, (periodo, curso) in enumerate(plano, start=1)
                       if pedido in (str(indice), str(curso.get("id")), nrc_de(curso))]
        if not encontrados:
            sin_encontrar.append(pedido)
            continue
        if len(encontrados) > 1:
            print(Fore.YELLOW + f"  ⚠️  '{pedido}' coincide con {len(encontrados)} cursos; "
                                "se incluyen todos.")
        for periodo, curso in encontrados:
            if curso["id"] not in vistos:
                vistos.add(curso["id"])
                elegidos.append((periodo, curso))
    return elegidos, sin_encontrar


def acotar_cursos(seleccion: Seleccion) -> Seleccion:
    """Opcionalmente reduce la selección a unos cursos concretos.

    Existe porque no hay deshacer por API: la primera ejecución real conviene
    hacerla sobre un curso pequeño y verificarla en Canvas antes de soltar el
    lote entero. Sin esto, la única granularidad era periodo + asignatura, que
    en la práctica son cientos de cursos y miles de escrituras irreversibles.
    """
    plano = [(periodo, curso) for periodo, cursos in seleccion for curso in cursos]
    if len(plano) <= 1:
        return seleccion

    opcion = elegir_opcion(f"Cursos encontrados ({len(plano)})", [
        "Trabajar con todos",
        "Elegir cursos específicos (prueba acotada)",
    ])
    if opcion == "1":
        return seleccion

    print(Fore.CYAN + "\nCursos disponibles:")
    for numero, (periodo, curso) in enumerate(plano, start=1):
        print(Fore.WHITE + f"  {numero:>4}. {str(curso.get('id')):<8} "
                           f"{str(curso.get('sis_course_id') or ''):<34} {periodo.etiqueta}")
    print(Fore.WHITE + "\n  Escribe números de la lista, IDs de Canvas o NRCs, "
                       "separados por coma.")

    while True:
        respuesta = input(Fore.YELLOW + "\nCursos: " + Style.RESET_ALL).strip()
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        if not pedidos:
            print(Fore.RED + "❌ No elegiste ninguno.")
            continue
        elegidos, sin_encontrar = _emparejar_cursos(plano, pedidos)
        if sin_encontrar:
            print(Fore.RED + f"❌ Sin coincidencia: {', '.join(sin_encontrar)}")
            continue
        print(Fore.GREEN + f"\n✅ {len(elegidos)} curso(s) seleccionado(s).")
        return _reagrupar(elegidos)


def _reagrupar(elegidos: Sequence[Tuple[PeriodoSeleccionado, dict]]) -> Seleccion:
    """Devuelve los pares (periodo, curso) a la forma agrupada de Seleccion,
    conservando el orden en que aparecieron los periodos."""
    por_periodo: Dict[str, Tuple[PeriodoSeleccionado, List[dict]]] = {}
    for periodo, curso in elegidos:
        por_periodo.setdefault(periodo.term_id, (periodo, []))[1].append(curso)
    return list(por_periodo.values())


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
    """Periodos + asignaturas + cursos. None si el usuario decide salir."""
    while True:
        periodos = seleccionar_periodos(df_terms)
        if not periodos:
            return None
        elegidas = seleccionar_asignaturas(asignaturas)
        seleccion = resolver_cursos(client, periodos, elegidas)
        if seleccion:
            return acotar_cursos(seleccion)
        print(Fore.RED + "\n❌ Ningún curso coincide con las asignaturas en esos periodos.")
        if not confirmar("¿Elegir otros periodos o asignaturas?"):
            return None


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
        asignaturas = cargar_asignaturas()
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

    diario = DiarioMatriculas()
    if diario.pendientes:
        print(Fore.YELLOW + f"\n  ⚠️  Hay {len(diario.pendientes)} matrícula(s) de Operador sin "
                            "retirar de una corrida anterior.")
        limpiar_matriculas_pendientes(client, int(yo["id"]), diario)

    dry_run = preguntar_modo()
    matriculador = Matriculador(client, int(yo["id"]), diario, dry_run=dry_run)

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
        print(Fore.WHITE + "  3) 📋 Informe del estado actual (solo lectura)")
        print(Fore.WHITE + "  4) 🔄 Releer los cursos desde Canvas")
        print(Fore.WHITE + "  5) 📆 Cambiar periodos / asignaturas")
        print(Fore.WHITE + "  6) 🧹 Limpiar matrículas de Operador pendientes")
        print(Fore.WHITE + "  7) 🔬 Diagnóstico de permisos de escritura")
        print(Fore.WHITE + "  8) 🚪 Salir")

        opcion = input(Fore.YELLOW + "\nElige una opción [1-8]: " + Style.RESET_ALL).strip()

        if opcion == "1":
            _protegido(lambda: _operacion(sesion, matriculador, planificar_creacion, "creacion"))
        elif opcion == "2":
            _protegido(lambda: _operacion(sesion, matriculador, planificar_nuevos, "distribucion"))
        elif opcion == "3":
            _protegido(lambda: generar_informe_estado(sesion.estados()[0]))
        elif opcion == "4":
            sesion.refrescar()
            print(Fore.GREEN + "\n✅ Datos descartados: la próxima acción vuelve a leer de Canvas.")
        elif opcion == "5":
            nueva = _seleccionar_todo(client, df_terms, asignaturas)
            if nueva:
                sesion = Sesion(client, nueva)
        elif opcion == "6":
            _protegido(lambda: limpiar_matriculas_pendientes(client, int(yo["id"]), diario))
        elif opcion == "7":
            _protegido(lambda: diagnosticar_permisos(client, matriculador))
        elif opcion == "8":
            if diario.pendientes:
                print(Fore.RED + f"\n⚠️  Quedan {len(diario.pendientes)} matrícula(s) de Operador "
                                 "sin retirar. Usa la opción 6 antes de salir.")
                if not confirmar("¿Salir de todas formas?"):
                    continue
            print(Fore.YELLOW + "\n👋 Hasta pronto.")
            break
        else:
            print(Fore.RED + "❌ Opción inválida, elige entre 1 y 8.")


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

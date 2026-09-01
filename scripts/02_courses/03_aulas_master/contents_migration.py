#!/usr/bin/env python3
"""
Migración de contenidos de un Aula Máster (Aula Semilla) a sus NRC hijos.

NO CONFUNDIR con script_cargue_contenidos.py, en esta misma carpeta: aquel
construye un aula nueva a partir del ZIP del proveedor. Este parte de un aula
máster que ya existe en Canvas y la reparte. Ver README.md.

El script parte del ID de Canvas del aula máster (el de la URL, p. ej. 18418),
lee su sis_course_id ("MYE-42734-000000"), extrae el código de la materia
("MYE-42734") y con él encuentra los NRC hijos en los periodos que se elijan:
los cursos del término cuyo sis_course_id es "<codigo>-<INGRESO>-<NRC>". El
propio patrón distingue al máster (termina en -000000) de un curso real, así
que el aula semilla nunca se cuenta como hija de sí misma.

Dos modos:

1. DIAGNÓSTICO (solo lectura). Inventaria el máster y cada NRC y los compara.
   Es lo que se corre antes de tocar nada: dice cuánto ha divergido cada NRC
   del máster y, sobre todo, si alguna de sus tareas ya tiene ENTREGAS.

2. MIGRACIÓN. Copia del máster a los NRC, o todo o las categorías que se
   elijan. Como Canvas AGREGA en vez de reemplazar, antes de copiar se borra
   en el NRC lo que corresponde a las categorías elegidas — si no, cada
   corrida dejaría el curso con el contenido duplicado.

Qué NO se toca nunca, aunque se elija "migrar todo":

- Los ANUNCIOS y los recursos que haya creado el docente en su NRC. Canvas no
  incluye los anuncios en un course copy (no aparecen en selective_data), y
  además quedan explícitamente fuera de la lista de borrado.
- Las carpetas de sistema ("Uploaded Media", "unfiled", "profile pictures"),
  donde vive lo que el docente subió por su cuenta.
- Cualquier NRC con entregas de estudiantes en las actividades que habría que
  borrar: se salta entero y se reporta. Borrar una tarea entregada destruye
  las entregas y las notas, y eso no tiene deshacer.

Las FECHAS se preservan solas: antes de borrar se guarda un snapshot de
unlock_at/due_at/lock_at de cada actividad del NRC (por nombre), y después de
migrar se vuelven a aplicar sobre la actividad recién copiada del mismo
nombre. Así el NRC conserva SUS fechas — no las del máster, ni las que diga
la plantilla de 01_fechas_actividades.py — incluidos los ajustes manuales.

LÍMITES CONOCIDOS (verificados contra la instancia, no supuestos):

- Bancos de preguntas: se pueden migrar (copy[all_assessment_question_banks])
  pero NO listar ni borrar — courses/:id/question_banks devuelve 404 en esta
  instancia. Si se re-migran evaluaciones, los bancos se acumulan y solo se
  limpian a mano desde la interfaz. El script avisa cuando esto aplica.
- Rúbricas: leerlas da 403 sin matrícula en el curso. Por eso las escrituras
  van envueltas en una matrícula temporal de Operador (canvas_toolkit.operador),
  que se retira siempre en el finally.
- Ampliaciones individuales (assignment_overrides): se pierden al borrar la
  actividad. El script las guarda en el snapshot y avisa, pero NO las
  restaura automáticamente — volver a crearlas requiere decidir a qué
  estudiante corresponde cada una, y eso no se adivina.

Requisitos:
- pip install requests pandas openpyxl colorama tqdm
- Variable de entorno ACCESS_TOKEN configurada
"""

import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import config, CanvasClient, CanvasAPIError
from canvas_toolkit.asignaturas import codigo_de, nrc_de
from canvas_toolkit.io_utils import generate_timestamp, get_output_dir
from canvas_toolkit.operador import (
    DiarioMatriculas, Matriculador, limpiar_matriculas_pendientes,
)
from canvas_toolkit.terms import Periodo, PeriodoSeleccionado, cargar_terms
from canvas_toolkit.cli import (
    acotar_cursos, confirmar, contar as _n, elegir_opcion, listar_cursos_por_termino,
    menu_nivel, pedir_periodos,
)

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
BAR = "─" * 68

OUTPUT_DIR = get_output_dir(__file__)
DIARIO_MATRICULAS = OUTPUT_DIR / "matriculas_pendientes.json"

# El código de materia es el prefijo <LETRAS>-<DÍGITOS> del sis_course_id, sea
# el del máster ("MYE-42734-000000") o el de un NRC ("MYE-42734-202660-B1-10829").
PATRON_CODIGO_MATERIA = re.compile(r"^(?P<codigo>[A-Za-z]+-\d+)(?:-|$)")

# Espera de la migración. El tope no es a ojo: medido sobre esta materia, una
# copia a un curso vacío tardó 5,4 min y una que primero borró y recopió 1.622
# archivos tardó 28,6 min. Con el tope anterior (15 min) esa segunda se daba
# por fallida aunque el servidor la terminara bien, y de paso se saltaba la
# restauración de fechas, que va después de la espera. Una hora deja margen
# para un curso más pesado o para Canvas con cola.
INTERVALO_SONDEO = 15
MAX_ESPERA = 3600

# El timeout por defecto del cliente (10s) se queda corto aquí: listar las
# ~240 carpetas de un curso de esta materia supera ese margen a menudo, y cada
# vencimiento dispara cinco reintentos con backoff que dejan el script parado
# varios minutos por curso. Verificado contra courses/102009/folders, que
# venció incluso con 30s en la página 2.
TIMEOUT_HTTP = 60

# Las carpetas se piden de 50 en 50 y no de 100: el endpoint es lento y lo que
# vence es la página grande, no la suma. Más peticiones cortas terminan antes
# que dos largas que agotan el timeout y se reintentan cinco veces.
PER_PAGE_CARPETAS = 50

# Carpetas que Canvas o el docente usan para material propio. Nunca se borran:
# "Uploaded Media" guarda lo que el profesor grabó o subió desde el editor.
CARPETAS_INTOCABLES = {"uploaded media", "unfiled", "profile pictures"}


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def _normalizar(nombre) -> str:
    """Clave de emparejamiento por nombre, igual criterio que
    01_fechas_actividades.py: sin espacios sobrantes y sin mayúsculas."""
    return str(nombre or "").strip().lower()


# ── El aula máster ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class AulaMaster:
    course_id: int
    nombre: str
    sis_course_id: str
    codigo: str          # "MYE-42734"


class MasterInvalido(Exception):
    """El ID dado no es utilizable como aula máster."""


def resolver_master(client: CanvasClient, course_id: int) -> AulaMaster:
    """Lee el curso y extrae el código de materia de su sis_course_id.

    Se rechaza un curso sin sis_course_id o con un formato del que no se pueda
    sacar el código: sin él no hay forma de encontrar los hijos, y seguir
    adelante solo llevaría a un listado vacío sin explicar por qué."""
    curso = client.get(f"courses/{course_id}",
                       operation=f"Leer aula máster {course_id}")
    if curso is None:
        raise MasterInvalido(f"No existe (o no es accesible) el curso {course_id}.")

    sis = str(curso.get("sis_course_id") or "").strip()
    if not sis:
        raise MasterInvalido(
            f"El curso {course_id} ('{curso.get('name')}') no tiene sis_course_id, "
            "así que no se puede deducir el código de la materia."
        )

    coincidencia = PATRON_CODIGO_MATERIA.match(sis)
    if not coincidencia:
        raise MasterInvalido(
            f"No se pudo extraer el código de materia de '{sis}' "
            "(se esperaba algo como MYE-42734-000000)."
        )

    return AulaMaster(
        course_id=int(curso["id"]),
        nombre=str(curso.get("name") or ""),
        sis_course_id=sis,
        codigo=coincidencia.group("codigo").upper(),
    )


def pedir_master(client: CanvasClient) -> Optional[AulaMaster]:
    """Pide el ID de la URL del aula máster hasta que resuelva. None si el
    usuario decide volver."""
    print(Fore.CYAN + "\nAula máster (aula semilla)")
    print(Fore.WHITE + "  Escribe el ID que aparece en la URL del curso (ej. 18418), "
                       "o 'salir' para volver.")

    while True:
        respuesta = input(Fore.YELLOW + "\nID del aula máster: " + Style.RESET_ALL).strip()
        if respuesta.lower() in ("salir", "s", "exit", "q"):
            return None
        if not respuesta.isdigit():
            print(Fore.RED + "❌ El ID es numérico (el de la URL del curso).")
            continue

        try:
            master = resolver_master(client, int(respuesta))
        except (MasterInvalido, CanvasAPIError) as e:
            print(Fore.RED + f"❌ {e}")
            continue

        print(Fore.GREEN + f"\n✅ {master.nombre}")
        print(Fore.WHITE + f"   SIS: {master.sis_course_id}   →   "
                           f"código de materia: {Style.BRIGHT}{master.codigo}")
        return master


# ── Los NRC hijos ────────────────────────────────────────────────────────

Seleccion = List[Tuple[PeriodoSeleccionado, List[dict]]]


def buscar_hijos(client: CanvasClient, master: AulaMaster,
                 periodos: List[Periodo]) -> Seleccion:
    """Los cursos de cada periodo que pertenecen a la materia del máster.

    Se reutiliza codigo_de() de canvas_toolkit.asignaturas: empareja el código
    COMPLETO del sis_course_id, no por subcadena, así que MYE-4273 no arrastra
    a MYE-42734. Y como el máster no encaja en el patrón de curso real, jamás
    aparece en su propia lista de hijos."""
    titulo(f"🔎 Buscando NRC de {master.codigo}")
    seleccion: Seleccion = []

    for periodo in periodos:
        elegido = PeriodoSeleccionado.desde_periodo(periodo)
        try:
            cursos = listar_cursos_por_termino(client, periodo.canvas_term_id, ACCOUNT_ID)
        except CanvasAPIError as e:
            print(Fore.RED + f"  ❌ {periodo.ingreso} (término {periodo.canvas_term_id}): {e}")
            continue

        hijos = sorted((c for c in cursos if codigo_de(c) == master.codigo),
                       key=lambda c: nrc_de(c))
        icono = "✅" if hijos else "⚠️ "
        print(Fore.WHITE + f"  {icono} {periodo.ingreso}: {_n(len(hijos), 'NRC')} "
                           f"de {len(cursos)} cursos del periodo")
        if hijos:
            seleccion.append((elegido, hijos))

    return seleccion


def seleccionar_hijos(client: CanvasClient, df_terms: pd.DataFrame,
                      master: AulaMaster) -> Optional[Seleccion]:
    """Nivel → periodos → NRC → acotar. None si el usuario vuelve atrás."""
    continuar, nivel = menu_nivel()
    if not continuar:
        return None

    periodos = pedir_periodos(df_terms, nivel)
    if not periodos:
        return None

    seleccion = buscar_hijos(client, master, periodos)
    if not seleccion:
        print(Fore.RED + f"\n❌ No se encontró ningún NRC de {master.codigo} en esos periodos.")
        return None

    return acotar_cursos(seleccion)


# ── Catálogo de contenidos migrables ─────────────────────────────────────
#
# Los 'property' salen de selective_data del propio Canvas (verificados con
# una sonda sobre este máster), no de la documentación. El catálogo es fijo
# porque son las categorías de primer nivel de un course_copy_importer, pero
# antes de migrar se contrasta con el árbol real y se avisa de cualquier
# diferencia — una categoría elegida que Canvas no ofrezca no copiaría nada
# y el silencio sería peor que el aviso.

@dataclass(frozen=True)
class Categoria:
    property: str
    etiqueta: str
    # Endpoint para contar/listar lo que hay en un curso (None = no listable).
    endpoint: Optional[str] = None
    params: Optional[dict] = None
    # Si False, no hay nada que borrar: la copia lo sobrescribe (settings,
    # syllabus) o no hay API para borrarlo (bancos de preguntas).
    borrable: bool = True
    nota: str = ""


CATALOGO: Tuple[Categoria, ...] = (
    Categoria("copy[all_course_settings]", "Configuraciones del curso",
              borrable=False, nota="la copia las sobrescribe"),
    Categoria("copy[all_syllabus_body]", "Programa del curso (syllabus)",
              borrable=False, nota="la copia lo sobrescribe"),
    Categoria("copy[all_context_modules]", "Módulos", "modules"),
    Categoria("copy[all_assignments]", "Tareas", "assignments"),
    Categoria("copy[all_quizzes]", "Evaluaciones", "quizzes"),
    Categoria("copy[all_assessment_question_banks]", "Bancos de preguntas",
              borrable=False,
              nota="sin API para listarlos ni borrarlos: se acumulan"),
    Categoria("copy[all_discussion_topics]", "Foros", "discussion_topics"),
    Categoria("copy[all_wiki_pages]", "Páginas", "pages"),
    Categoria("copy[all_attachments]", "Archivos", "folders"),
)

POR_PROPERTY: Dict[str, Categoria] = {c.property: c for c in CATALOGO}

# Orden de borrado. Las evaluaciones y los foros calificados van ANTES que
# las tareas: al borrar un quiz Canvas se lleva su assignment asociado, y
# hacerlo al revés dejaría el quiz apuntando a una tarea que ya no existe.
ORDEN_BORRADO = (
    "copy[all_quizzes]",
    "copy[all_discussion_topics]",
    "copy[all_assignments]",
    "copy[all_context_modules]",
    "copy[all_wiki_pages]",
    "copy[all_attachments]",
)


def elegir_contenidos(conteos: Dict[str, object]) -> Optional[List[str]]:
    """Menú de qué migrar. Devuelve los 'property' elegidos, o None si se
    cancela. Los conteos son los del máster, para saber qué hay detrás de
    cada línea antes de marcarla."""
    opcion = elegir_opcion("¿Qué contenidos vas a migrar?", [
        "Todos los contenidos",
        "Elegir contenidos específicos",
        "Cancelar",
    ])
    if opcion == "3":
        return None
    if opcion == "1":
        return [c.property for c in CATALOGO]

    print(Fore.CYAN + "\nContenidos del aula máster:")
    for numero, categoria in enumerate(CATALOGO, start=1):
        cantidad = conteos.get(categoria.property, "")
        nota = f"  ({categoria.nota})" if categoria.nota else ""
        print(Fore.WHITE + f"  {numero:>2}. {categoria.etiqueta:<32} "
                           f"{str(cantidad):>6}{nota}")
    print(Fore.WHITE + "\n  Escribe los números separados por coma (ej. 4,5,8).")

    validos = {str(i) for i in range(1, len(CATALOGO) + 1)}
    while True:
        respuesta = input(Fore.YELLOW + "\nContenidos: " + Style.RESET_ALL).strip()
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        fuera = [p for p in pedidos if p not in validos]
        if fuera:
            print(Fore.RED + f"❌ Fuera de rango: {', '.join(fuera)}")
            continue
        if not pedidos:
            print(Fore.RED + "❌ No elegiste ninguno.")
            continue
        # dict.fromkeys conserva el orden tecleado y quita repetidos.
        return [CATALOGO[int(p) - 1].property for p in dict.fromkeys(pedidos)]


# ── Inventario de contenidos ─────────────────────────────────────────────

@dataclass
class Inventario:
    """Lo que hay dentro de un curso, contado con lecturas."""
    course_id: int
    etiqueta: str
    conteos: Dict[str, int] = field(default_factory=dict)
    objetos: Dict[str, List[dict]] = field(default_factory=dict)
    errores: Dict[str, str] = field(default_factory=dict)
    archivos: int = 0
    carpetas: int = 0
    carpetas_primer_nivel: List[dict] = field(default_factory=list)
    anuncios: int = 0
    tareas_con_entregas: List[str] = field(default_factory=list)

    @property
    def hay_entregas(self) -> bool:
        return bool(self.tareas_con_entregas)


def _listar(client: CanvasClient, course_id: int, endpoint: str,
            params: Optional[dict] = None) -> Tuple[List[dict], Optional[str]]:
    """Lista un endpoint paginado. Un fallo (permisos, feature apagada) no
    tumba el inventario entero: se devuelve el error para anotarlo en su
    celda y se sigue con las demás categorías."""
    todos = dict(params or {})
    # setdefault y no asignación: quien llama puede pedir páginas más
    # pequeñas para un endpoint lento (las carpetas) sin que se le
    # pise el valor.
    todos.setdefault("per_page", 100)
    try:
        return list(client.paginate(f"courses/{course_id}/{endpoint}", params=todos,
                                    operation=f"Listar {endpoint} de {course_id}")), None
    except CanvasAPIError as e:
        return [], str(e)


def inventariar(client: CanvasClient, course_id: int, etiqueta: str,
                solo: Optional[set] = None) -> Inventario:
    """Inventario de un curso, sin escribir nada.

    Con `solo` se limita a unas categorías concretas. Importa más de lo que
    parece: listar las carpetas de un curso de esta materia cuesta minutos, y
    al planificar una migración de páginas no hay ninguna razón para pagar
    ese precio. Sin `solo` se inventaría todo, que es lo que necesita el
    diagnóstico.

    Los archivos se cuentan sumando el files_count de cada carpeta en vez de
    paginar la lista de archivos: un curso de esta materia tiene ~1.600
    archivos (17 llamadas) repartidos en ~240 carpetas (5 llamadas). Misma
    cifra, una fracción del costo de cuota."""
    inv = Inventario(course_id=course_id, etiqueta=etiqueta)

    for categoria in CATALOGO:
        if not categoria.endpoint or categoria.endpoint == "folders":
            continue
        if solo is not None and categoria.property not in solo:
            continue
        items, error = _listar(client, course_id, categoria.endpoint, categoria.params)
        inv.objetos[categoria.property] = items
        inv.conteos[categoria.property] = len(items)
        if error:
            inv.errores[categoria.etiqueta] = error
        # has_submitted_submissions viene gratis en el listado de tareas: no
        # cuesta una llamada extra por tarea, y como los quizzes y los foros
        # calificados también tienen su assignment, esta sola lista cubre las
        # entregas de las tres categorías.
        if categoria.property == "copy[all_assignments]":
            inv.tareas_con_entregas = [a.get("name") or f"id {a.get('id')}"
                                       for a in items if a.get("has_submitted_submissions")]

    if solo is not None and "copy[all_attachments]" not in solo:
        return inv

    carpetas, error = _listar(client, course_id, "folders",
                              {"per_page": PER_PAGE_CARPETAS})
    if error:
        inv.errores["Archivos"] = error
    else:
        inv.carpetas = len(carpetas)
        inv.archivos = sum(int(c.get("files_count") or 0) for c in carpetas)
        inv.conteos["copy[all_attachments]"] = inv.archivos
        raices = {c["id"] for c in carpetas if c.get("parent_folder_id") is None}
        inv.carpetas_primer_nivel = sorted(
            (c for c in carpetas if c.get("parent_folder_id") in raices),
            key=lambda c: str(c.get("full_name") or ""),
        )
        inv.objetos["copy[all_attachments]"] = inv.carpetas_primer_nivel

    if solo is None:
        # Solo interesan en el diagnóstico: la migración nunca los toca, así
        # que al planificar sería una llamada por curso para nada.
        anuncios, _ = _listar(client, course_id, "discussion_topics",
                              {"only_announcements": "true"})
        inv.anuncios = len(anuncios)

    return inv


def imprimir_comparativo(master: Inventario, hijos: List[Inventario]) -> None:
    """Tabla máster vs NRC. La columna Δ es la señal que importa: un NRC con
    MÁS elementos que el máster ya acumuló duplicados; con menos, le falta
    contenido."""
    titulo("📊 Inventario comparado")

    ancho = 32
    print(Fore.CYAN + f"  {'CATEGORÍA':<{ancho}} {'MÁSTER':>8} {'NRC (mín–máx)':>16} {'Δ':>6}")

    filas = [(c.property, c.etiqueta) for c in CATALOGO if c.endpoint]
    filas.append(("__anuncios", "Anuncios (del docente)"))

    for clave, etiqueta in filas:
        if clave == "__anuncios":
            valor_master, valores = master.anuncios, [h.anuncios for h in hijos]
        else:
            valor_master = master.conteos.get(clave, 0)
            valores = [h.conteos.get(clave, 0) for h in hijos]

        if not valores:
            continue
        rango = (f"{min(valores)}" if min(valores) == max(valores)
                 else f"{min(valores)}–{max(valores)}")
        delta = max(valores) - valor_master
        color = Fore.YELLOW if delta else Fore.WHITE
        print(color + f"  {etiqueta:<{ancho}} {valor_master:>8} {rango:>16} "
                      f"{(f'{delta:+d}' if delta else '0'):>6}")

    con_entregas = [h for h in hijos if h.hay_entregas]
    print()
    if con_entregas:
        print(Fore.RED + Style.BRIGHT + f"  ⛔ {_n(len(con_entregas), 'NRC')} con entregas de "
                                        "estudiantes en al menos una actividad:")
        for h in con_entregas:
            print(Fore.RED + f"     {h.etiqueta} — {_n(len(h.tareas_con_entregas), 'actividad')}: "
                             + ", ".join(h.tareas_con_entregas[:3])
                             + (" …" if len(h.tareas_con_entregas) > 3 else ""))
        print(Fore.WHITE + "     La migración los saltará: borrarlas destruiría las notas.")
    else:
        print(Fore.GREEN + "  ✅ Ningún NRC tiene entregas todavía: el borrado sería seguro.")

    if any(h.anuncios for h in hijos):
        print(Fore.WHITE + "\n  Los anuncios son del docente y no se tocan: Canvas no los "
                           "incluye en un course copy y quedan fuera del borrado.")

    errores = {c for inv in [master] + hijos for c in inv.errores}
    if errores:
        print(Fore.YELLOW + "\n  ⚠️  Categorías que no se pudieron leer en algún curso: "
                            + ", ".join(sorted(errores)))


def imprimir_carpetas(master: Inventario) -> None:
    """Las carpetas de primer nivel del máster, que son las que se borran de
    forma recursiva (una llamada por carpeta en vez de una por archivo)."""
    if not master.carpetas_primer_nivel:
        return
    print(Fore.CYAN + f"\n  Carpetas de primer nivel del máster "
                      f"({len(master.carpetas_primer_nivel)}):")
    for carpeta in master.carpetas_primer_nivel:
        intocable = _normalizar(carpeta.get("name")) in CARPETAS_INTOCABLES
        color = Fore.YELLOW if intocable else Fore.WHITE
        marca = "  ← no se toca" if intocable else ""
        print(color + f"    {str(carpeta.get('full_name')):<45} "
                      f"{carpeta.get('files_count') or 0:>4} archivos directos{marca}")


# ── Planificación por NRC ────────────────────────────────────────────────

@dataclass
class PlanNRC:
    """Lo que se haría en un NRC, calculado SOLO con lecturas. Es la misma
    base para la simulación y para la ejecución real, para que el dry-run
    refleje exactamente lo que ocurriría."""
    periodo: PeriodoSeleccionado
    curso: dict
    a_borrar: Dict[str, List[dict]] = field(default_factory=dict)
    fechas: List[dict] = field(default_factory=list)
    overrides: List[dict] = field(default_factory=list)
    bloqueado: Optional[str] = None

    @property
    def course_id(self) -> int:
        return int(self.curso["id"])

    @property
    def etiqueta(self) -> str:
        return f"NRC {nrc_de(self.curso) or self.curso['id']}"

    @property
    def total_a_borrar(self) -> int:
        return sum(len(v) for v in self.a_borrar.values())


def _es_de_quiz(assignment: dict) -> bool:
    return (assignment.get("quiz_id") is not None
            or "online_quiz" in (assignment.get("submission_types") or []))


def _es_de_foro(assignment: dict) -> bool:
    return (assignment.get("discussion_topic") is not None
            or "discussion_topic" in (assignment.get("submission_types") or []))


def planificar(client: CanvasClient, periodo: PeriodoSeleccionado, curso: dict,
               propiedades: List[str]) -> PlanNRC:
    """Qué se borraría y qué fechas se preservarían en este NRC.

    Solo hace GET. La guarda de entregas se evalúa aquí: si alguna actividad
    que habría que borrar ya tiene entregas, el NRC queda bloqueado y no se
    escribe nada en él."""
    plan = PlanNRC(periodo=periodo, curso=curso)
    elegidas = set(propiedades)

    # Se inventaría solo lo que hace falta: las categorías elegidas, más las
    # tareas cuando hay que evaluar la guarda de entregas (los quizzes y los
    # foros calificados se miran a través de su assignment). Inventariar de
    # más no es gratis: listar las carpetas de un curso de esta materia son
    # varios minutos, y al migrar solo páginas no pinta nada.
    necesarias = set(elegidas)
    if elegidas & {"copy[all_assignments]", "copy[all_quizzes]",
                   "copy[all_discussion_topics]"}:
        necesarias.add("copy[all_assignments]")

    inv = inventariar(client, plan.course_id, plan.etiqueta, solo=necesarias)

    for propiedad in ORDEN_BORRADO:
        if propiedad not in elegidas:
            continue
        objetos = inv.objetos.get(propiedad, [])

        if propiedad == "copy[all_assignments]":
            # Los quizzes y los foros calificados tienen su propio assignment.
            # Si esas categorías no se eligieron, sus tareas no se tocan: al
            # borrarlas se llevarían por delante el quiz o el foro que las
            # respalda, que el usuario pidió conservar.
            objetos = [a for a in objetos
                       if not (_es_de_quiz(a) and "copy[all_quizzes]" not in elegidas)
                       and not (_es_de_foro(a) and "copy[all_discussion_topics]" not in elegidas)]
        elif propiedad == "copy[all_discussion_topics]":
            # El listado por defecto ya excluye los anuncios; el filtro es la
            # segunda cerradura sobre lo que no se puede perder.
            objetos = [t for t in objetos if not t.get("is_announcement")]
        elif propiedad == "copy[all_attachments]":
            objetos = [c for c in objetos
                       if _normalizar(c.get("name")) not in CARPETAS_INTOCABLES]

        if objetos:
            plan.a_borrar[propiedad] = objetos

    # Guarda: cualquier actividad con entregas bloquea el NRC entero. Basta
    # mirar la lista de assignments porque los quizzes y los foros calificados
    # también tienen el suyo, así que las tres categorías quedan cubiertas.
    if elegidas & {"copy[all_assignments]", "copy[all_quizzes]",
                   "copy[all_discussion_topics]"}:
        con_entregas = [a.get("name") or f"id {a.get('id')}"
                        for a in inv.objetos.get("copy[all_assignments]", [])
                        if a.get("has_submitted_submissions")]
        if con_entregas:
            plan.bloqueado = ("tiene entregas de estudiantes en: "
                              + ", ".join(con_entregas[:3])
                              + (" …" if len(con_entregas) > 3 else ""))

    # Snapshot de fechas: solo tiene sentido si se van a borrar y recopiar
    # actividades fechadas.
    if elegidas & {"copy[all_assignments]", "copy[all_quizzes]"}:
        plan.fechas = _snapshot_fechas(inv, elegidas)
        plan.overrides = _snapshot_overrides(client, plan.course_id, inv)

    return plan


def _snapshot_fechas(inv: Inventario, elegidas: set) -> List[dict]:
    """Fechas actuales de cada actividad del NRC, indexadas por nombre.

    Solo se guardan las de las categorías que se van a borrar y recopiar: una
    actividad que nadie va a tocar conserva sus fechas por sí sola, y meterla
    aquí solo añadiría un PUT inútil por curso.

    Los quizzes van aparte porque un quiz clásico no acepta que se le cambien
    las fechas por el endpoint de assignments: hay que hacer PUT sobre
    quizzes/:id."""
    filas = []
    for assignment in (inv.objetos.get("copy[all_assignments]", [])
                       if "copy[all_assignments]" in elegidas else []):
        if _es_de_quiz(assignment):
            continue  # se restaura por su quiz
        filas.append({
            "tipo": "assignment",
            "nombre": assignment.get("name"),
            "clave": _normalizar(assignment.get("name")),
            "unlock_at": assignment.get("unlock_at"),
            "due_at": assignment.get("due_at"),
            "lock_at": assignment.get("lock_at"),
        })
    for quiz in (inv.objetos.get("copy[all_quizzes]", [])
                 if "copy[all_quizzes]" in elegidas else []):
        filas.append({
            "tipo": "quiz",
            "nombre": quiz.get("title"),
            "clave": _normalizar(quiz.get("title")),
            "unlock_at": quiz.get("unlock_at"),
            "due_at": quiz.get("due_at"),
            "lock_at": quiz.get("lock_at"),
        })
    # Sin ninguna fecha puesta no hay nada que preservar.
    return [f for f in filas if f["unlock_at"] or f["due_at"] or f["lock_at"]]


def _snapshot_overrides(client: CanvasClient, course_id: int,
                        inv: Inventario) -> List[dict]:
    """Ampliaciones individuales de las tareas que se van a borrar.

    NO se restauran automáticamente: recrear un override exige saber a qué
    estudiante o sección pertenece y qué fecha le corresponde, y equivocarse
    ahí le da a alguien un plazo que no le tocaba. Se guardan en el reporte
    para que quien opera las vuelva a poner a mano sabiendo exactamente
    cuáles eran."""
    filas = []
    for assignment in inv.objetos.get("copy[all_assignments]", []):
        overrides, error = _listar(client, course_id,
                                   f"assignments/{assignment['id']}/overrides")
        if error:
            continue
        for override in overrides:
            filas.append({
                "actividad": assignment.get("name"),
                "override_id": override.get("id"),
                "titulo": override.get("title"),
                "student_ids": ", ".join(str(i) for i in (override.get("student_ids") or [])),
                "course_section_id": override.get("course_section_id"),
                "unlock_at": override.get("unlock_at"),
                "due_at": override.get("due_at"),
                "lock_at": override.get("lock_at"),
            })
    return filas


# ── Borrado ──────────────────────────────────────────────────────────────

def _borrar_uno(client: CanvasClient, endpoint: str, operation: str,
                params: Optional[dict] = None) -> bool:
    return bool(client.delete(endpoint, params=params, operation=operation))


def borrar_categoria(client: CanvasClient, course_id: int, propiedad: str,
                     objetos: List[dict]) -> List[dict]:
    """Borra los objetos de una categoría en el NRC. Devuelve una fila por
    objeto con el resultado, para el reporte."""
    resultados = []
    for objeto in objetos:
        if propiedad == "copy[all_quizzes]":
            nombre = objeto.get("title")
            ok = _borrar_uno(client, f"courses/{course_id}/quizzes/{objeto['id']}",
                             f"Borrar quiz {objeto['id']}")
        elif propiedad == "copy[all_discussion_topics]":
            nombre = objeto.get("title")
            ok = _borrar_uno(client, f"courses/{course_id}/discussion_topics/{objeto['id']}",
                             f"Borrar foro {objeto['id']}")
        elif propiedad == "copy[all_assignments]":
            nombre = objeto.get("name")
            ok = _borrar_uno(client, f"courses/{course_id}/assignments/{objeto['id']}",
                             f"Borrar tarea {objeto['id']}")
        elif propiedad == "copy[all_context_modules]":
            nombre = objeto.get("name")
            ok = _borrar_uno(client, f"courses/{course_id}/modules/{objeto['id']}",
                             f"Borrar módulo {objeto['id']}")
        elif propiedad == "copy[all_wiki_pages]":
            nombre = objeto.get("title")
            # Canvas se niega a borrar la página de inicio ("La página de
            # información no se puede eliminar", 400). Hay que quitarle antes
            # esa condición; si no, la página vieja sobrevive a la migración y
            # el NRC se queda con la portada del periodo pasado.
            if objeto.get("front_page"):
                client.put(f"courses/{course_id}/pages/{objeto['url']}",
                           data={"wiki_page[front_page]": "false"},
                           operation=f"Quitar portada a la página {objeto.get('url')}")
            ok = _borrar_uno(client, f"courses/{course_id}/pages/{objeto['url']}",
                             f"Borrar página {objeto.get('url')}")
        elif propiedad == "copy[all_attachments]":
            # force=true borra la carpeta con todo lo que cuelga de ella: una
            # llamada por carpeta de primer nivel en vez de una por archivo.
            nombre = objeto.get("full_name")
            ok = _borrar_uno(client, f"folders/{objeto['id']}",
                             f"Borrar carpeta {objeto['id']} con su contenido",
                             params={"force": "true"})
        else:
            continue

        resultados.append({
            "categoria": POR_PROPERTY[propiedad].etiqueta,
            "objeto": nombre,
            "id": objeto.get("id"),
            "borrado": ok,
        })
    return resultados


def borrar_grupos_vacios(client: CanvasClient, course_id: int) -> List[dict]:
    """Quita los grupos de tarea que quedaron sin ninguna actividad.

    Si no se hace, la copia trae otra vez los grupos del máster y el NRC
    termina con 'Tareas' y 'Tareas' duplicados. Solo se borran los que
    quedaron VACÍOS: un grupo con actividades dentro es un grupo que el
    usuario pidió conservar, y borrarlo se llevaría esas actividades."""
    grupos, error = _listar(client, course_id, "assignment_groups",
                            {"include[]": "assignments"})
    if error:
        return []

    resultados = []
    for grupo in grupos:
        if grupo.get("assignments"):
            continue
        ok = _borrar_uno(client, f"courses/{course_id}/assignment_groups/{grupo['id']}",
                         f"Borrar grupo de tareas vacío {grupo['id']}")
        resultados.append({
            "categoria": "Grupos de tarea (vacíos)",
            "objeto": grupo.get("name"),
            "id": grupo.get("id"),
            "borrado": ok,
        })
    return resultados


# ── Migración ────────────────────────────────────────────────────────────

def _todas_las_categorias(propiedades: List[str]) -> bool:
    return set(propiedades) == {c.property for c in CATALOGO}


def lanzar_migracion(client: CanvasClient, master: AulaMaster, course_id: int,
                     propiedades: List[str]) -> Optional[Tuple[int, List[dict]]]:
    """Crea la migración y la arranca. Devuelve (migration_id, árbol) o None.

    Si se eligieron TODAS las categorías se crea una migración normal, que
    copia todo de una: pedir selective_import para después marcar las nueve
    casillas es el mismo resultado con una llamada más y un estado extra
    donde quedarse colgado.

    Si la selección es parcial se usa selective_import: la migración queda en
    'waiting_for_select' sin escribir nada, se lee el árbol real que ofrece
    Canvas (que de paso permite avisar si alguna categoría elegida no existe
    en este máster) y se reanuda con los copy[...] marcados."""
    payload = {
        "migration_type": "course_copy_importer",
        "settings": {"source_course_id": master.course_id},
    }
    if not _todas_las_categorias(propiedades):
        payload["selective_import"] = True

    respuesta = client.request("POST", f"courses/{course_id}/content_migrations",
                               json=payload)
    if respuesta.status_code not in (200, 201):
        print(Fore.RED + f"     ❌ No se pudo crear la migración ({respuesta.status_code}): "
                         f"{respuesta.text[:200]}")
        return None

    migracion = respuesta.json()
    migration_id = int(migracion["id"])

    if _todas_las_categorias(propiedades):
        return migration_id, []

    arbol = client.get(
        f"courses/{course_id}/content_migrations/{migration_id}/selective_data",
        operation="Leer selective_data",
    ) or []

    disponibles = {n.get("property") for n in arbol}
    ausentes = [POR_PROPERTY[p].etiqueta for p in propiedades if p not in disponibles]
    if ausentes and disponibles:
        print(Fore.YELLOW + "     ⚠️  El máster no ofrece: " + ", ".join(ausentes)
                          + " (no se copiará nada de esas categorías)")

    reanudada = client.put(
        f"courses/{course_id}/content_migrations/{migration_id}",
        data={propiedad: 1 for propiedad in propiedades},
        operation=f"Reanudar migración {migration_id}",
    )
    if reanudada is None:
        print(Fore.RED + f"     ❌ La migración {migration_id} quedó detenida en "
                         "'waiting_for_select' y no se pudo reanudar.")
        return None

    return migration_id, arbol


def esperar_migracion(client: CanvasClient, course_id: int, migration_id: int,
                      avisar=None) -> Tuple[str, List[dict], float]:
    """Sondea hasta que la migración termine. Devuelve (estado, incidencias,
    minutos esperados).

    El tiempo máximo no es un adorno: con 1.600 archivos Canvas tarda media
    hora, y sin tope una migración atascada dejaría el script colgado
    indefinidamente con el resto de NRC sin procesar.

    `avisar` recibe el progreso cada minuto. En una corrida de varios NRC son
    horas de espera, y sin señal de vida no hay forma de distinguir una copia
    trabajando de un script colgado."""
    inicio = time.time()
    limite = inicio + MAX_ESPERA
    estado = "unknown"
    ultimo_aviso = inicio

    while time.time() < limite:
        migracion = client.get(f"courses/{course_id}/content_migrations/{migration_id}",
                               operation=f"Estado de la migración {migration_id}")
        estado = (migracion or {}).get("workflow_state", "unknown")
        if estado in ("completed", "failed"):
            break
        if avisar and time.time() - ultimo_aviso >= 60:
            ultimo_aviso = time.time()
            avisar(f"     … migración {migration_id} en '{estado}' "
                   f"({(time.time() - inicio) / 60:.0f} min)")
        time.sleep(INTERVALO_SONDEO)
    else:
        estado = "timeout"

    incidencias, _ = _listar(client, course_id,
                             f"content_migrations/{migration_id}/migration_issues")
    return estado, incidencias, (time.time() - inicio) / 60


# ── Restauración de fechas ───────────────────────────────────────────────

def restaurar_fechas(client: CanvasClient, course_id: int,
                     fechas: List[dict]) -> List[dict]:
    """Vuelve a poner en el NRC las fechas que tenía antes de la migración.

    El emparejamiento es por nombre exacto (sin mayúsculas ni espacios
    sobrantes), el mismo criterio de 01_fechas_actividades.py. Una actividad
    del snapshot que ya no exista se reporta como no encontrada en vez de
    fallar en silencio: significa que el máster la renombró o la quitó, y
    quien opera necesita saberlo."""
    if not fechas:
        return []

    assignments, _ = _listar(client, course_id, "assignments")
    quizzes, _ = _listar(client, course_id, "quizzes")

    por_nombre_assignment = {}
    for assignment in assignments:
        por_nombre_assignment.setdefault(_normalizar(assignment.get("name")), assignment)
    por_nombre_quiz = {}
    for quiz in quizzes:
        por_nombre_quiz.setdefault(_normalizar(quiz.get("title")), quiz)

    resultados = []
    for fila in fechas:
        if fila["tipo"] == "quiz":
            objetivo = por_nombre_quiz.get(fila["clave"])
            endpoint = f"courses/{course_id}/quizzes/{objetivo['id']}" if objetivo else None
            data = {
                "quiz[unlock_at]": fila["unlock_at"] or "",
                "quiz[due_at]": fila["due_at"] or "",
                "quiz[lock_at]": fila["lock_at"] or "",
            }
        else:
            objetivo = por_nombre_assignment.get(fila["clave"])
            endpoint = f"courses/{course_id}/assignments/{objetivo['id']}" if objetivo else None
            data = {
                "assignment[unlock_at]": fila["unlock_at"] or "",
                "assignment[due_at]": fila["due_at"] or "",
                "assignment[lock_at]": fila["lock_at"] or "",
            }

        if endpoint is None:
            resultados.append({**fila, "restaurada": False,
                               "detalle": "no existe tras la migración"})
            continue

        ok = client.put(endpoint, data=data,
                        operation=f"Restaurar fechas de '{fila['nombre']}'") is not None
        resultados.append({**fila, "restaurada": ok,
                           "detalle": "" if ok else "falló el PUT"})
    return resultados


# ── Ejecución por NRC ────────────────────────────────────────────────────

@dataclass
class ResultadoNRC:
    plan: PlanNRC
    estado: str                       # "ok" | "bloqueado" | "error" | "simulado"
    detalle: str = ""
    borrados: List[dict] = field(default_factory=list)
    fechas: List[dict] = field(default_factory=list)
    incidencias: List[dict] = field(default_factory=list)
    migration_id: Optional[int] = None
    nota_matricula: str = ""


def procesar_nrc(client: CanvasClient, matriculador: Matriculador, master: AulaMaster,
                 plan: PlanNRC, propiedades: List[str], dry_run: bool) -> ResultadoNRC:
    """Borra, migra y restaura las fechas de UN NRC.

    Todo va dentro de la sesión de Operador. operador.py recomienda ventanas
    de segundos, y aquí la matrícula dura lo que dure la migración (minutos):
    es deliberado. El trabajo de copia corre en el servidor con los permisos
    del usuario que la lanzó, así que soltar la matrícula antes de que termine
    dejaría fuera lo que necesita permisos de curso (las rúbricas) sin decir
    una palabra. Un resultado incompleto en silencio es peor que una matrícula
    técnica visible unos minutos, y el diario en disco más la opción 3 del
    menú se encargan de que ninguna quede olvidada.

    Un fallo aquí se convierte en un ResultadoNRC con estado 'error' en vez de
    propagarse: un NRC que reviente no puede llevarse por delante los diez
    que faltan por procesar.
    """
    if plan.bloqueado:
        return ResultadoNRC(plan=plan, estado="bloqueado", detalle=plan.bloqueado)

    if dry_run:
        return ResultadoNRC(plan=plan, estado="simulado",
                            detalle=f"se borrarían {plan.total_a_borrar} objetos; "
                                    f"se preservarían {len(plan.fechas)} fechas")

    try:
        return _procesar_nrc(client, matriculador, master, plan, propiedades)
    except (CanvasAPIError, KeyError, ValueError) as e:
        return ResultadoNRC(plan=plan, estado="error", detalle=f"{type(e).__name__}: {e}")


def _procesar_nrc(client: CanvasClient, matriculador: Matriculador, master: AulaMaster,
                  plan: PlanNRC, propiedades: List[str]) -> ResultadoNRC:
    # tqdm.write y no print: en una corrida de horas la barra de progreso sigue
    # abajo en vez de quedar partida entre los mensajes.
    avisar = tqdm.write
    borrados: List[dict] = []

    avisar(Fore.CYAN + f"\n  ▶ {plan.etiqueta} ({plan.curso.get('sis_course_id')}) · "
                       f"{plan.total_a_borrar} objetos a borrar")

    with matriculador.sesion(plan.course_id, str(plan.curso.get("sis_course_id") or "")) as sesion:
        for propiedad in ORDEN_BORRADO:
            objetos = plan.a_borrar.get(propiedad)
            if objetos:
                borrados += borrar_categoria(client, plan.course_id, propiedad, objetos)
        if "copy[all_assignments]" in plan.a_borrar:
            borrados += borrar_grupos_vacios(client, plan.course_id)

        fallidos = [b for b in borrados if not b["borrado"]]
        avisar(Fore.WHITE + f"     borrados {len(borrados) - len(fallidos)}/{len(borrados)}"
                          + (f" · {len(fallidos)} sin borrar" if fallidos else ""))

        lanzada = lanzar_migracion(client, master, plan.course_id, propiedades)
        if lanzada is None:
            return ResultadoNRC(plan=plan, estado="error", borrados=borrados,
                                detalle="no se pudo lanzar la migración",
                                nota_matricula=sesion.nota)

        migration_id, _ = lanzada
        avisar(Fore.WHITE + f"     migración {migration_id} lanzada; esperando "
                            f"(hasta {MAX_ESPERA // 60} min)")

        estado, incidencias, minutos = esperar_migracion(
            client, plan.course_id, migration_id, avisar=lambda m: avisar(Fore.WHITE + m))

        if estado != "completed":
            detalle = f"la migración terminó en '{estado}' tras {minutos:.0f} min"
            if estado == "timeout":
                # Un timeout no significa que Canvas la haya abandonado: sigue
                # su curso en el servidor. Lo que se pierde es la restauración
                # de fechas, y eso hay que decirlo, no dejarlo en un "error".
                detalle += (f"; sigue corriendo en Canvas — revísala y, si hay "
                            "fechas que restaurar, vuelve a correr este NRC")
            avisar(Fore.RED + f"     ❌ {detalle}")
            return ResultadoNRC(plan=plan, estado="error", borrados=borrados,
                                detalle=detalle, incidencias=incidencias,
                                migration_id=migration_id, nota_matricula=sesion.nota)

        fechas = restaurar_fechas(client, plan.course_id, plan.fechas)
        restauradas = sum(1 for f in fechas if f.get("restaurada"))
        avisar(Fore.GREEN + f"     ✅ migrado en {minutos:.0f} min"
                          + (f" · {restauradas}/{len(fechas)} fechas restauradas"
                             if fechas else ""))

    return ResultadoNRC(plan=plan, estado="ok", borrados=borrados, fechas=fechas,
                        incidencias=incidencias, migration_id=migration_id,
                        nota_matricula=sesion.nota)


# ── Reporte ──────────────────────────────────────────────────────────────

def guardar_reporte(master: AulaMaster, resultados: List[ResultadoNRC],
                    propiedades: List[str], dry_run: bool) -> Path:
    resumen = [{
        "periodo": r.plan.periodo.etiqueta,
        "course_id": r.plan.course_id,
        "sis_course_id": r.plan.curso.get("sis_course_id"),
        "nrc": nrc_de(r.plan.curso),
        "estado": r.estado,
        "detalle": r.detalle,
        "objetos_a_borrar": r.plan.total_a_borrar,
        "objetos_borrados": sum(1 for b in r.borrados if b["borrado"]),
        "fechas_preservadas": len(r.plan.fechas),
        "fechas_restauradas": sum(1 for f in r.fechas if f.get("restaurada")),
        "overrides_perdidos": len(r.plan.overrides),
        "incidencias": len(r.incidencias),
        "migration_id": r.migration_id,
        "matricula_operador": r.nota_matricula,
    } for r in resultados]

    def _con_curso(filas_por_resultado):
        salida = []
        for r in resultados:
            for fila in filas_por_resultado(r):
                salida.append({"nrc": nrc_de(r.plan.curso),
                               "course_id": r.plan.course_id, **fila})
        return salida

    sufijo = "_simulado" if dry_run else ""
    path = OUTPUT_DIR / f"migracion_{master.codigo}_{generate_timestamp()}{sufijo}.xlsx"

    hojas = {
        "Resumen": resumen,
        "Contenidos elegidos": [{"categoria": POR_PROPERTY[p].etiqueta, "property": p}
                                for p in propiedades],
        "Borrados": _con_curso(lambda r: r.borrados),
        "Fechas": _con_curso(lambda r: r.fechas or [
            {**f, "restaurada": "", "detalle": "no se ejecutó"} for f in r.plan.fechas]),
        "Ampliaciones perdidas": _con_curso(lambda r: r.plan.overrides),
        "Incidencias": _con_curso(lambda r: [
            {"tipo": i.get("issue_type"), "descripcion": i.get("description")}
            for i in r.incidencias]),
    }

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for nombre, filas in hojas.items():
            if filas:
                pd.DataFrame(filas).to_excel(writer, sheet_name=nombre[:31], index=False)
    return path


def imprimir_resumen(resultados: List[ResultadoNRC], dry_run: bool) -> None:
    titulo("📋 Resumen")

    por_estado: Dict[str, List[ResultadoNRC]] = {}
    for r in resultados:
        por_estado.setdefault(r.estado, []).append(r)

    iconos = {"ok": (Fore.GREEN, "✅ Migrados"), "simulado": (Fore.CYAN, "🧪 Simulados"),
              "bloqueado": (Fore.YELLOW, "⛔ Saltados por entregas"),
              "error": (Fore.RED, "❌ Con error")}
    for estado, (color, etiqueta) in iconos.items():
        cursos = por_estado.get(estado, [])
        if cursos:
            print(color + f"  {etiqueta}: {len(cursos)}")

    for r in resultados:
        if r.estado == "bloqueado":
            print(Fore.YELLOW + f"     {r.plan.etiqueta}: {r.detalle}")
        elif r.estado == "error":
            print(Fore.RED + f"     {r.plan.etiqueta}: {r.detalle}")

    borrados = sum(sum(1 for b in r.borrados if b["borrado"]) for r in resultados)
    restauradas = sum(sum(1 for f in r.fechas if f.get("restaurada")) for r in resultados)
    perdidas = sum(len(r.fechas) - sum(1 for f in r.fechas if f.get("restaurada"))
                   for r in resultados)
    overrides = sum(len(r.plan.overrides) for r in resultados)

    if not dry_run:
        print(Fore.WHITE + f"\n  {borrados} objetos borrados · {restauradas} fechas restauradas")
        if perdidas:
            print(Fore.YELLOW + f"  ⚠️  {perdidas} fecha(s) no se pudieron restaurar "
                                "(revisa la hoja 'Fechas' del reporte)")
    if overrides:
        verbo = "se perderían" if dry_run else "se perdieron"
        print(Fore.YELLOW + f"  ⚠️  {overrides} ampliación(es) individual(es) {verbo} con el "
                            "borrado; hay que rehacerlas a mano (hoja 'Ampliaciones perdidas').")


# ── Flujo de migración ───────────────────────────────────────────────────

def preguntar_modo() -> Optional[bool]:
    """Simular o aplicar. True = simulación, False = real, None = cancelar."""
    while True:
        opcion = elegir_opcion("¿Cómo quieres ejecutarlo?", [
            "Simular — revisa qué se borraría y qué se copiaría, sin tocar Canvas",
            "Aplicar — borra y migra de verdad",
            "Cancelar",
        ])
        if opcion == "1":
            return True
        if opcion == "3":
            return None
        print(Fore.RED + Style.BRIGHT + "\n  ⚠️  Se BORRARÁ contenido en los NRC antes de "
                                        "copiar. Esto no tiene deshacer.")
        if confirmar("¿Confirmas?"):
            return False
        print(Fore.YELLOW + "Cancelado.")


def migrar(client: CanvasClient, matriculador: Matriculador, master: AulaMaster,
           seleccion: Seleccion) -> None:
    plano = [(periodo, curso) for periodo, cursos in seleccion for curso in cursos]

    titulo(f"📖 Leyendo el contenido del máster {master.course_id}")
    inv_master = inventariar(client, master.course_id, "MÁSTER")

    propiedades = elegir_contenidos(inv_master.conteos)
    if not propiedades:
        return

    if "copy[all_assessment_question_banks]" in propiedades:
        print(Fore.YELLOW + "\n  ⚠️  Los bancos de preguntas se copiarán pero NO se pueden "
                            "borrar por API: si el NRC ya tenía bancos, quedarán "
                            "duplicados y hay que limpiarlos desde la interfaz.")

    dry_run = preguntar_modo()
    if dry_run is None:
        return

    titulo(f"🔍 Planificando {_n(len(plano), 'NRC')}")
    planes = [planificar(client, periodo, curso, propiedades)
              for periodo, curso in tqdm(plano, desc="NRC", unit="curso")]

    bloqueados = [p for p in planes if p.bloqueado]
    if bloqueados:
        print(Fore.YELLOW + f"\n  ⛔ {_n(len(bloqueados), 'NRC')} se saltarán por tener "
                            "entregas de estudiantes:")
        for plan in bloqueados:
            print(Fore.YELLOW + f"     {plan.etiqueta}: {plan.bloqueado}")

    a_procesar = [p for p in planes if not p.bloqueado]
    total_borrar = sum(p.total_a_borrar for p in a_procesar)
    total_fechas = sum(len(p.fechas) for p in a_procesar)
    print(Fore.WHITE + f"\n  {_n(len(a_procesar), 'NRC')} a procesar · "
                       f"{total_borrar} objetos a borrar · {total_fechas} fechas a preservar")

    if not a_procesar:
        print(Fore.YELLOW + "\nNo queda ningún NRC que procesar.")
        return

    modo = "🧪 Simulación" if dry_run else "🚀 Migrando en Canvas"
    titulo(f"{modo} — {master.codigo}")

    resultados = []
    for plan in tqdm(planes, desc="NRC", unit="curso"):
        resultados.append(procesar_nrc(client, matriculador, master, plan,
                                       propiedades, dry_run))

    imprimir_resumen(resultados, dry_run)
    reporte = guardar_reporte(master, resultados, propiedades, dry_run)
    print(Fore.GREEN + f"\n📊 Reporte: {reporte}")
    if not dry_run:
        print(Fore.WHITE + "  La hoja 'Fechas' guarda las fechas que tenía cada NRC "
                           "antes de migrar: es la red por si algo salió torcido.")


# ── Diagnóstico ──────────────────────────────────────────────────────────

def diagnosticar(client: CanvasClient, master: AulaMaster, seleccion: Seleccion) -> None:
    plano = [(periodo, curso) for periodo, cursos in seleccion for curso in cursos]

    titulo(f"📥 Inventariando {_n(len(plano) + 1, 'curso')} (máster + NRC)")
    inv_master = inventariar(client, master.course_id, f"MÁSTER {master.course_id}")

    inventarios = []
    for periodo, curso in tqdm(plano, desc="Cursos", unit="curso"):
        etiqueta = f"NRC {nrc_de(curso) or curso['id']}"
        inventarios.append((periodo, curso, inventariar(client, curso["id"], etiqueta)))

    imprimir_comparativo(inv_master, [inv for _, _, inv in inventarios])
    imprimir_carpetas(inv_master)

    filas = []
    for periodo, curso, inv in [(None, None, inv_master)] + inventarios:
        filas.append({
            "periodo": periodo.etiqueta if periodo else "(máster)",
            "course_id": inv.course_id,
            "sis_course_id": (curso.get("sis_course_id") if curso else master.sis_course_id),
            "nrc": nrc_de(curso) if curso else "",
            **{c.etiqueta: inv.conteos.get(c.property, 0) for c in CATALOGO if c.endpoint},
            "Anuncios (del docente)": inv.anuncios,
            "Carpetas": inv.carpetas,
            "tareas_con_entregas": len(inv.tareas_con_entregas),
            "detalle_entregas": " | ".join(inv.tareas_con_entregas),
            "errores_lectura": " | ".join(f"{k}: {v}" for k, v in inv.errores.items()),
        })

    path = OUTPUT_DIR / f"diagnostico_{master.codigo}_{generate_timestamp()}.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame(filas).to_excel(writer, sheet_name="Inventario", index=False)
        if inv_master.carpetas_primer_nivel:
            pd.DataFrame([{
                "folder_id": c.get("id"),
                "ruta": c.get("full_name"),
                "archivos_directos": c.get("files_count"),
                "subcarpetas": c.get("folders_count"),
                "se_borraria": _normalizar(c.get("name")) not in CARPETAS_INTOCABLES,
            } for c in inv_master.carpetas_primer_nivel]).to_excel(
                writer, sheet_name="Carpetas master", index=False)
    print(Fore.GREEN + f"\n📊 Reporte: {path}")


# ── Menú principal ───────────────────────────────────────────────────────

def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS · Aula Máster → NRC")

    df_terms = cargar_terms()
    client = CanvasClient(timeout=TIMEOUT_HTTP)

    yo = client.get("users/self", operation="Identificar al usuario del token")
    if not yo:
        print(Fore.RED + "❌ No se pudo identificar al usuario del token.")
        sys.exit(1)
    user_id = int(yo["id"])
    print(Fore.WHITE + f"  Token de {yo.get('name')} ({yo.get('login_id')}) · id {user_id}")

    diario = DiarioMatriculas(DIARIO_MATRICULAS,
                              avisar=lambda m: print(Fore.YELLOW + f"⚠️  {m}"))

    while True:
        opcion = elegir_opcion("¿Qué deseas hacer?", [
            "Diagnóstico del aula máster y sus NRC (solo lectura)",
            "Migrar contenidos del máster a los NRC",
            "Limpiar matrículas de Operador pendientes",
            "Salir",
        ])
        if opcion == "4":
            break

        if opcion == "3":
            titulo("🧹 Matrículas de Operador pendientes")
            limpiar_matriculas_pendientes(client, user_id, diario,
                                          confirmar_con=confirmar,
                                          imprimir=lambda m: print(Fore.WHITE + m))
            continue

        master = pedir_master(client)
        if master is None:
            continue

        seleccion = seleccionar_hijos(client, df_terms, master)
        if not seleccion:
            continue

        if opcion == "1":
            diagnosticar(client, master, seleccion)
        else:
            matriculador = Matriculador(client, user_id, diario)
            migrar(client, matriculador, master, seleccion)

    print(Fore.GREEN + Style.BRIGHT + "\n👋 Proceso finalizado. Hasta luego.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

"""Utilidades de consola compartidas por los scripts operativos.

Solo contiene lo que estaba copiado 3+ veces entre scripts: banners,
selección de períodos, dry-run, listado de cursos por término y conversión
de fechas Canvas (UTC) a hora de Colombia.

La selección de periodos por INGRESO (contra terms_power_bi.csv) también
vive aquí: canvas_toolkit.terms resuelve los datos y este módulo pone los
menús y los mensajes de error.
"""

import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pandas as pd
from colorama import Fore, Style

from .asignaturas import Asignatura, filtrar_cursos, nrc_de
from .client import CanvasAPIError, CanvasClient
from .config import config
from .terms import (
    DIAS_RETROSPECTIVA, NIVELES, TERMS_FILENAME, IngresoDeOtroNivel,
    IngresoNoEncontrado, IngresoSinTermCanvas, Periodo, PeriodoSeleccionado,
    filtrar_por_nivel, resolver_periodo, seleccionar_periodos_vigentes,
)

# Canvas entrega timestamps en UTC; Colombia es UTC-5 todo el año (sin DST).
OFFSET_COLOMBIA = timedelta(hours=5)

BAR = "─" * 60


def titulo(texto: str) -> None:
    print("\n" + BAR)
    print(texto)
    print(BAR)


def extraer_nombre_curso(nombre_completo: str) -> str:
    """Los nombres de curso vienen como 'Bloque/Materia-[Grupo]'; interesa
    solo lo que sigue al último '/'."""
    if nombre_completo and "/" in nombre_completo:
        return nombre_completo.rsplit("/", 1)[-1].strip()
    return nombre_completo or ""


def a_fecha_local(iso_str: Optional[str]) -> Optional[datetime]:
    """Timestamp ISO en UTC (formato Canvas) -> datetime naive hora Colombia."""
    if not iso_str:
        return None
    dt_utc = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    return (dt_utc - OFFSET_COLOMBIA).replace(tzinfo=None)


def a_iso_utc(fecha_local: datetime) -> str:
    """datetime naive en hora de Colombia -> timestamp ISO en UTC, que es el
    único formato que acepta la API de Canvas. Inverso exacto de a_fecha_local.

    Sirve para declarar las horas como se piensan ("la actividad cierra a las
    23:55") y dejar la conversión en un solo sitio, en vez de escribir el
    equivalente en UTC a mano y que nadie recuerde de dónde salió."""
    return (fecha_local + OFFSET_COLOMBIA).strftime("%Y-%m-%dT%H:%M:%SZ")


def formatear_fecha(iso_str: Optional[str], default: str = "No definida") -> str:
    """Timestamp ISO -> 'YYYY-MM-DD HH:MM:SS' legible, o el default."""
    if not iso_str or iso_str == default:
        return default
    try:
        return datetime.fromisoformat(iso_str.replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        return str(iso_str)


def preguntar_modo() -> bool:
    """Selector dry-run / ejecución real. Devuelve True si es simulación."""
    print("\n¿Cómo deseas ejecutar el proceso?")
    print("  1) 🧪 Simulación (dry-run) — valida todo, sin hacer cambios en Canvas")
    print("  2) 🚀 Ejecución real — aplica los cambios en Canvas")
    while True:
        opcion = input("\nElige una opción [1/2]: ").strip()
        if opcion == "1":
            return True
        if opcion == "2":
            confirm = input("⚠️  Esto hará cambios reales en Canvas. ¿Confirmas? (s/n): ").strip().lower()
            if confirm in ("s", "si", "sí", "y", "yes"):
                return False
            print("Cancelado, vuelve a elegir.")
        else:
            print("Opción inválida, ingresa 1 o 2.")


def listar_cursos_por_termino(client: CanvasClient, term_id: Any,
                               account_id: Any = None,
                               include: Optional[Sequence[str]] = None) -> List[Dict]:
    """Todos los cursos de un término (una sola llamada paginada).

    `include` son los include[] de la API (p. ej. ("term", "teachers",
    "total_students")). Pedirlos aquí trae esos datos en la misma respuesta;
    resolverlos después cuesta una petición por curso.
    """
    account_id = account_id or config.CANVAS_ACCOUNT_ID
    params: Dict[str, Any] = {"enrollment_term_id": term_id, "per_page": 100}
    if include:
        params["include[]"] = list(include)
    return list(client.paginate(
        f"accounts/{account_id}/courses",
        params=params,
        operation=f"Listar cursos del término {term_id}",
    ))


# ── Menús y selección de periodos por INGRESO ────────────────────────────

PALABRAS_SALIR = ("salir", "s", "exit", "q")


def contar(cantidad: int, singular: str, plural: Optional[str] = None) -> str:
    """'1 curso' / '3 cursos', para no llenar la interfaz de '(s)'."""
    return f"{cantidad} {singular if cantidad == 1 else (plural or singular + 's')}"


def elegir_opcion(encabezado: str, opciones: List[str]) -> str:
    """Muestra un menú numerado y devuelve la opción elegida ('1', '2', ...).

    Todos los menús pasan por aquí para que el formato, el prompt y el
    mensaje de error sean siempre los mismos."""
    print(Fore.CYAN + f"\n{encabezado}")
    for numero, texto in enumerate(opciones, start=1):
        print(Fore.WHITE + f"  {numero}. {texto}")

    validas = {str(numero) for numero in range(1, len(opciones) + 1)}
    while True:
        opcion = input(Fore.YELLOW + f"\nOpción [1-{len(opciones)}]: " + Style.RESET_ALL).strip()
        if opcion in validas:
            return opcion
        print(Fore.RED + f"Opción no válida. Escribe un número del 1 al {len(opciones)}.")


def confirmar(pregunta: str) -> bool:
    while True:
        respuesta = input(Fore.YELLOW + f"{pregunta} (s/n): " + Style.RESET_ALL).strip().lower()
        if respuesta in ("s", "si", "sí", "y", "yes"):
            return True
        if respuesta in ("n", "no"):
            return False
        print(Fore.RED + "Responde 's' o 'n'.")


def menu_nivel(incluir_todos: bool = False) -> Tuple[bool, Optional[str]]:
    """Menú de nivel de estudio. Devuelve (continuar, nivel).

    continuar=False significa que el usuario eligió salir. nivel=None
    significa 'todos los niveles', y solo puede salir si incluir_todos=True
    — un script que escribe en Canvas (fechas) exige un nivel concreto,
    pero uno que solo reporta puede consolidar los dos.
    """
    opciones = list(NIVELES)
    if incluir_todos:
        opciones.append("Todos los niveles")
    opciones.append("Salir")

    opcion = int(elegir_opcion("Nivel de estudio", opciones))
    if opcion == len(opciones):
        return False, None
    if incluir_todos and opcion == len(NIVELES) + 1:
        return True, None
    return True, NIVELES[opcion - 1]


def ingreso_de_ejemplo(df_terms: pd.DataFrame, nivel: Optional[str] = None) -> str:
    """Un INGRESO real del nivel elegido, para que el ejemplo del prompt no
    sea de la modalidad equivocada."""
    del_nivel = filtrar_por_nivel(df_terms, nivel)
    if del_nivel.empty:
        return "202680-K1"
    return str(del_nivel.iloc[-1]["INGRESO"]).strip()


def _explicar_error_ingreso(error: Exception) -> None:
    """Mensaje de consola para cada motivo de rechazo de un INGRESO."""
    if isinstance(error, IngresoNoEncontrado):
        print(Fore.RED + f"❌ El ingreso '{error.ingreso}' no existe en {TERMS_FILENAME}.")
        if error.sugerencias:
            print(Fore.YELLOW + "   ¿Quisiste decir alguno de estos?: "
                                + ", ".join(error.sugerencias))
    elif isinstance(error, IngresoDeOtroNivel):
        print(Fore.RED + f"❌ El ingreso '{error.ingreso}' es de {error.nivel_real} y estás "
                         f"trabajando en {error.nivel_esperado}.")
    elif isinstance(error, IngresoSinTermCanvas):
        print(Fore.RED + f"❌ El ingreso '{error.ingreso}' existe, pero no tiene ID TERM CANVAS "
                         "asignado en el archivo (periodo aún no creado en Canvas).")
    else:
        print(Fore.RED + f"❌ {error}")


def pedir_periodo(df_terms: pd.DataFrame, nivel: Optional[str] = None) -> Optional[Periodo]:
    """Pide UN INGRESO (p. ej. '202680-K1') y lo resuelve contra el CSV,
    insistiendo hasta que sea válido. Solo acepta periodos del nivel
    indicado. Devuelve None si el usuario decide volver."""
    print(Fore.CYAN + f"\nPeriodo específico{f' de {nivel}' if nivel else ''}")
    print(Fore.WHITE + f"  Escribe el INGRESO (ej. {ingreso_de_ejemplo(df_terms, nivel)}) "
                       "o 'salir' para volver.")

    while True:
        respuesta = input(Fore.YELLOW + "\nINGRESO: " + Style.RESET_ALL).strip()

        if respuesta.lower() in PALABRAS_SALIR:
            return None
        if not respuesta:
            print(Fore.RED + "❌ No ingresaste nada. Escribe un INGRESO o 'salir'.")
            continue

        try:
            return resolver_periodo(respuesta, df_terms, nivel)
        except (IngresoNoEncontrado, IngresoDeOtroNivel, IngresoSinTermCanvas) as e:
            _explicar_error_ingreso(e)
            print(Fore.WHITE + "   Intenta de nuevo.")


def pedir_periodos(df_terms: pd.DataFrame, nivel: Optional[str] = None) -> List[Periodo]:
    """Pide UNO O VARIOS INGRESO separados por coma y los resuelve.

    Los que fallan se reportan uno por uno y se descartan; se devuelve lo
    que sí resolvió (sin repetidos, en el orden tecleado). Lista vacía si el
    usuario decide volver."""
    print(Fore.CYAN + f"\nPeriodos específicos{f' de {nivel}' if nivel else ''}")
    ejemplo = ingreso_de_ejemplo(df_terms, nivel)
    print(Fore.WHITE + f"  Escribe uno o más INGRESO separados por coma (ej. {ejemplo}),")
    print(Fore.WHITE + "  o 'salir' para volver.")

    while True:
        respuesta = input(Fore.YELLOW + "\nINGRESO(s): " + Style.RESET_ALL).strip()

        if respuesta.lower() in PALABRAS_SALIR:
            return []
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        if not pedidos:
            print(Fore.RED + "❌ No ingresaste nada. Escribe al menos un INGRESO o 'salir'.")
            continue

        periodos: List[Periodo] = []
        vistos = set()
        for pedido in pedidos:
            try:
                periodo = resolver_periodo(pedido, df_terms, nivel)
            except (IngresoNoEncontrado, IngresoDeOtroNivel, IngresoSinTermCanvas) as e:
                _explicar_error_ingreso(e)
                continue
            if periodo.canvas_term_id in vistos:
                print(Fore.YELLOW + f"⚠️  '{periodo.ingreso}' está repetido, se usa una sola vez.")
                continue
            vistos.add(periodo.canvas_term_id)
            periodos.append(periodo)

        if periodos:
            return periodos
        print(Fore.WHITE + "   Ninguno se pudo resolver. Intenta de nuevo.")


def pedir_term_ids() -> List[str]:
    """Escape para periodos que aún no están en el CSV: IDs de término de
    Canvas, numéricos y separados por coma. Lista vacía si el usuario
    decide volver."""
    print(Fore.CYAN + "\nIDs de término de Canvas")
    print(Fore.WHITE + "  Úsalo solo si el periodo todavía no está en "
                       f"{TERMS_FILENAME}. Ejemplo: 1163  o  1163,1164")
    print(Fore.WHITE + "  Escribe 'salir' para volver.")

    while True:
        raw = input(Fore.YELLOW + "\nID(s) de término: " + Style.RESET_ALL).strip()
        if raw.lower() in PALABRAS_SALIR:
            return []

        ids, invalidos = [], []
        for parte in raw.split(","):
            parte = parte.strip()
            if not parte:
                continue
            (ids if parte.isdigit() else invalidos).append(parte)

        if invalidos:
            print(Fore.YELLOW + f"⚠️  Se ignoran (no son numéricos): {', '.join(invalidos)}")
        if ids:
            return list(dict.fromkeys(ids))
        print(Fore.RED + "❌ Ingresa al menos un ID numérico válido.")


def mostrar_periodos(periodos: List[Periodo], sin_term: List[str],
                      hoy: Optional[pd.Timestamp] = None,
                      mostrar_nivel: bool = False) -> None:
    """Tabla de los periodos seleccionados. La columna de nivel solo se
    muestra cuando la selección puede mezclar niveles; si el nivel ya se
    eligió en el menú, sería igual en todas las filas."""
    hoy = pd.Timestamp.now().normalize() if hoy is None else pd.Timestamp(hoy).normalize()
    desde = (hoy - timedelta(days=DIAS_RETROSPECTIVA)).date()

    print(Fore.WHITE + f"\n{contar(len(periodos), 'periodo')} con inicio de clases desde "
                       f"el {desde} (hoy − {DIAS_RETROSPECTIVA} días):\n")
    nivel_cab = f" {'NIVEL':<10}" if mostrar_nivel else ""
    print(Fore.CYAN + f"  {'INGRESO':<12} {'TÉRMINO':>8}  {'INICIO':<12} {'FIN':<12}"
                      f"{nivel_cab} ESTADO")
    for p in periodos:
        estado = "futuro" if p.inicio_clases >= hoy else "en curso"
        nivel_col = f" {p.nivel_estudio:<10}" if mostrar_nivel else ""
        print(Fore.WHITE + f"  {p.ingreso:<12} {p.canvas_term_id:>8}  "
                           f"{str(p.inicio_clases.date()):<12} {str(p.fin_clases.date()):<12}"
                           f"{nivel_col} {estado}")

    if sin_term:
        print(Fore.YELLOW + f"\n  ⚠️  {contar(len(sin_term), 'periodo')} quedaron fuera por no "
                            f"tener ID TERM CANVAS: {', '.join(sin_term)}")


def pedir_periodos_vigentes(df_terms: pd.DataFrame, nivel: Optional[str] = None
                             ) -> List[Periodo]:
    """Modo lote: muestra los periodos vigentes/futuros del nivel y pide
    confirmación. Lista vacía si no hay ninguno o si se cancela."""
    hoy = pd.Timestamp.now().normalize()
    periodos, sin_term = seleccionar_periodos_vigentes(df_terms, hoy, nivel)

    if not periodos:
        print(Fore.YELLOW + f"\nNo hay periodos de {nivel or 'ningún nivel'} vigentes ni "
                            f"futuros (inicio de clases desde hoy − {DIAS_RETROSPECTIVA} días).")
        return []

    mostrar_periodos(periodos, sin_term, hoy, mostrar_nivel=nivel is None)
    if not confirmar("\n¿Continuar con estos periodos?"):
        print(Fore.YELLOW + "Cancelado.")
        return []
    return periodos


# ── Selección de asignaturas y cursos ────────────────────────────────────────
#
# El patrón que comparten los procesos que trabajan "por asignatura": elegir
# periodos → elegir asignaturas → resolver cursos → acotar a unos pocos. El
# último paso es la red de seguridad: cuando lo que sigue escribe en Canvas y
# no hay deshacer, conviene poder probar en un curso antes de soltar el lote.

# (periodo, cursos de ese periodo)
Seleccion = List[Tuple[PeriodoSeleccionado, List[dict]]]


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


def seleccionar_asignaturas(asignaturas: List[Asignatura],
                            origen: str = "el catálogo") -> List[Asignatura]:
    """Todas las asignaturas activas, o un subconjunto elegido a mano."""
    opcion = elegir_opcion(
        f"Asignaturas ({len(asignaturas)} activas en {origen})", [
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
            cursos = listar_cursos_por_termino(client, periodo.term_id)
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


def emparejar_cursos(plano: List[Tuple[PeriodoSeleccionado, dict]],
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


def reagrupar_cursos(elegidos: Sequence[Tuple[PeriodoSeleccionado, dict]]) -> Seleccion:
    """Devuelve los pares (periodo, curso) a la forma agrupada de Seleccion,
    conservando el orden en que aparecieron los periodos."""
    por_periodo: Dict[str, Tuple[PeriodoSeleccionado, List[dict]]] = {}
    for periodo, curso in elegidos:
        por_periodo.setdefault(periodo.term_id, (periodo, []))[1].append(curso)
    return list(por_periodo.values())


def acotar_cursos(seleccion: Seleccion) -> Seleccion:
    """Opcionalmente reduce la selección a unos cursos concretos.

    Existe porque los procesos que siguen no siempre tienen deshacer: la
    primera ejecución real conviene hacerla sobre un curso pequeño y
    verificarla en Canvas antes de soltar el lote entero.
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
        elegidos, sin_encontrar = emparejar_cursos(plano, pedidos)
        if sin_encontrar:
            print(Fore.RED + f"❌ Sin coincidencia: {', '.join(sin_encontrar)}")
            continue
        print(Fore.GREEN + f"\n✅ {len(elegidos)} curso(s) seleccionado(s).")
        return reagrupar_cursos(elegidos)


# ── Selección directa de cursos (sin catálogo) ───────────────────────────────
#
# La vía de arriba (periodo → asignatura → cursos) sirve para el lote
# planificado del semestre. Esta sirve para el encargo suelto: "crea los
# subgrupos en estos tres cursos", que llega por correo con la URL del curso
# o con un listado de ID SIS. No pasa por el catálogo de asignaturas: un
# curso pedido a mano no tiene por qué estar en él, y exigirlo obligaría a
# editar el catálogo para atender un caso puntual.
#
# El resultado es una Seleccion idéntica a la del flujo por catálogo, así que
# todo lo que venga después (leer estado, planificar, informes) no distingue
# de dónde salieron los cursos.

# El ID que aparece en la URL del curso: .../courses/96855/... Se acepta la
# URL entera pegada del navegador porque es lo que se tiene a mano, y también
# el número suelto.
PATRON_ID_EN_URL = re.compile(r"/courses/(\d+)")

# Encabezados con los que puede venir la columna del ID SIS. Son los mismos
# que reconoce 00_ampliacion_por_sis.py: "canvas" es como la nombra la base
# que exporta el área.
COLUMNAS_SIS_CURSO = ("id_sis", "sis_id", "id sis", "sis_course_id",
                      "curso_sis", "canvas", "id_curso_sis")


def extraer_course_id(texto: str) -> Optional[str]:
    """El course_id de un token pegado por el usuario.

    Acepta el número suelto ('96855') y la URL completa del navegador
    ('https://poli.instructure.com/courses/96855/users'), que es lo que se
    copia sin pensar. Devuelve None si no hay ningún ID reconocible.
    """
    texto = str(texto).strip()
    if not texto:
        return None
    if texto.isdigit():
        return texto
    coincidencia = PATRON_ID_EN_URL.search(texto)
    return coincidencia.group(1) if coincidencia else None


def _periodo_del_curso(curso: dict, df_terms: Optional[pd.DataFrame]
                       ) -> PeriodoSeleccionado:
    """El periodo al que pertenece un curso ya descargado.

    Se toma del propio curso (enrollment_term_id) y no de lo que haya elegido
    el usuario: aquí no eligió periodo ninguno. Si el término está en el CSV
    se recupera su INGRESO para que los informes salgan con la etiqueta
    legible; si no, queda 'term-<id>' y el proceso sigue igual.
    """
    term_id = curso.get("enrollment_term_id")
    if term_id is None:
        return PeriodoSeleccionado(term_id="", etiqueta="sin periodo")
    try:
        return PeriodoSeleccionado.desde_term_id(term_id, df_terms)
    except Exception:
        # La etiqueta es cosmética: solo alimenta los informes. Un CSV de
        # periodos incompleto no puede impedir trabajar en un curso que el
        # usuario ya identificó por su ID.
        return PeriodoSeleccionado(term_id=str(term_id), etiqueta=f"term-{term_id}")


def resolver_cursos_por_id(client: CanvasClient, identificadores: Sequence[str],
                           df_terms: Optional[pd.DataFrame] = None
                           ) -> Tuple[Seleccion, List[Tuple[str, str]]]:
    """Descarga los cursos indicados por course_id (el ID de la URL).

    Devuelve (selección, fallos), donde cada fallo es (identificador, motivo).
    No aborta ante uno malo: con diez ID pegados a mano, perder los nueve
    buenos por un dígito de más obliga a repetir todo el pegado.
    """
    plano: List[Tuple[PeriodoSeleccionado, dict]] = []
    fallos: List[Tuple[str, str]] = []
    vistos: set = set()

    for bruto in identificadores:
        course_id = extraer_course_id(bruto)
        if not course_id:
            fallos.append((str(bruto), "no parece un ID de curso ni una URL de Canvas"))
            continue
        if course_id in vistos:
            continue
        vistos.add(course_id)
        try:
            curso = client.get(f"courses/{course_id}",
                               operation=f"Buscar el curso {course_id}")
        except CanvasAPIError as e:
            fallos.append((str(bruto), str(e)))
            continue
        if not curso:
            fallos.append((str(bruto), "no existe o el token no tiene acceso"))
            continue
        plano.append((_periodo_del_curso(curso, df_terms), curso))

    return reagrupar_cursos(plano), fallos


def resolver_cursos_por_sis(client: CanvasClient, sis_ids: Sequence[str],
                            df_terms: Optional[pd.DataFrame] = None
                            ) -> Tuple[Seleccion, List[Tuple[str, str]]]:
    """Descarga los cursos indicados por sis_course_id.

    Usa el lookup exacto de Canvas (courses/sis_course_id:) en vez de listar
    el término entero: una llamada por curso, y el periodo sale del propio
    curso, así que el archivo no necesita traerlo en una columna aparte.
    """
    plano: List[Tuple[PeriodoSeleccionado, dict]] = []
    fallos: List[Tuple[str, str]] = []
    vistos: set = set()

    for bruto in sis_ids:
        sis = str(bruto).strip()
        if not sis:
            continue
        if sis.upper() in vistos:
            continue
        vistos.add(sis.upper())
        try:
            curso = client.get_by_sis_course_id(sis)
        except CanvasAPIError as e:
            fallos.append((sis, str(e)))
            continue
        if not curso:
            fallos.append((sis, "no existe en Canvas o el token no tiene acceso"))
            continue
        plano.append((_periodo_del_curso(curso, df_terms), curso))

    return reagrupar_cursos(plano), fallos


def _resolver_columna_sis(df: pd.DataFrame) -> Optional[str]:
    """La columna del ID SIS, tolerando mayúsculas y espacios."""
    normalizadas = {str(c).strip().lower(): c for c in df.columns}
    for candidata in COLUMNAS_SIS_CURSO:
        if candidata in normalizadas:
            return normalizadas[candidata]
    return None


def _separador_csv(ruta: Path) -> str:
    """El separador de un CSV, entre los que de verdad se usan aquí.

    Se mira la primera línea y gana el que más veces aparezca; sin ninguno,
    coma, que es lo que produce un archivo de una sola columna.
    """
    with ruta.open(encoding="utf-8-sig", errors="replace") as archivo:
        primera = archivo.readline()
    candidatos = {",": primera.count(","), ";": primera.count(";"),
                  "	": primera.count("	"), "|": primera.count("|")}
    mejor = max(candidatos, key=candidatos.get)
    return mejor if candidatos[mejor] else ","


def leer_sis_de_archivo(ruta: Path) -> List[str]:
    """Los ID SIS de un .xlsx/.csv, en el orden del archivo.

    El encabezado se reconoce con tolerancia (ID_SIS, SIS_ID, sis_course_id,
    CANVAS...) y las columnas de más se ignoran. Si ninguno de los nombres
    conocidos aparece se usa la PRIMERA columna, recuperando su encabezado
    como un dato más: el archivo que manda un coordinador suele ser una sola
    columna sin encabezado, y rechazarlo por eso obligaría a editarlo antes
    de cada corrida.
    """
    if not ruta.is_file():
        raise FileNotFoundError(f"No se encontró el archivo: {ruta}")

    if ruta.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(ruta, dtype=str)
    else:
        # El separador se detecta a mano y NO con sep=None: el sniffer de
        # Python, ante una sola columna de ID SIS, toma el guión de
        # IPA-51176-202680-K1-10639 por separador y parte cada ID en trozos.
        df = pd.read_csv(ruta, dtype=str, sep=_separador_csv(ruta),
                         encoding="utf-8-sig")
    if not len(df.columns):
        return []

    columna = _resolver_columna_sis(df)
    if columna is None:
        columna = df.columns[0]
        valores = [str(columna)] + df[columna].tolist()
    else:
        valores = df[columna].tolist()

    limpios: List[str] = []
    for valor in valores:
        if valor is None or (isinstance(valor, float) and pd.isna(valor)):
            continue
        texto = str(valor).strip()
        if texto and texto.lower() not in ("nan", "none"):
            limpios.append(texto)
    return limpios


def _avisar_fallos(fallos: Sequence[Tuple[str, str]]) -> None:
    if not fallos:
        return
    print(Fore.RED + f"\n  ❌ {len(fallos)} identificador(es) sin curso:")
    for identificador, motivo in fallos[:15]:
        print(Fore.WHITE + f"    · {identificador}: {motivo}")
    if len(fallos) > 15:
        print(Fore.WHITE + f"    ... y {len(fallos) - 15} más")


def _mostrar_cursos(seleccion: Seleccion) -> None:
    plano = [(p, c) for p, cursos in seleccion for c in cursos]
    print(Fore.GREEN + f"\n  ✅ {len(plano)} curso(s) resuelto(s):")
    for periodo, curso in plano[:25]:
        print(Fore.WHITE + f"    · {str(curso.get('id')):<8} "
                           f"{str(curso.get('sis_course_id') or ''):<34} "
                           f"{periodo.etiqueta}")
    if len(plano) > 25:
        print(Fore.WHITE + f"    ... y {len(plano) - 25} más")


def pedir_cursos_por_id(client: CanvasClient,
                        df_terms: Optional[pd.DataFrame] = None
                        ) -> Optional[Seleccion]:
    """Pide ID de curso pegados a mano y los resuelve. None si se cancela."""
    print(Fore.CYAN + "\n  Pega los ID de curso separados por coma. Vale el número de")
    print(Fore.WHITE + "  la URL (96855, 96860) o la URL completa. ENTER cancela.")
    while True:
        respuesta = input(Fore.YELLOW + "\nCursos: " + Style.RESET_ALL).strip()
        if not respuesta:
            return None
        pedidos = [p.strip() for p in respuesta.split(",") if p.strip()]
        titulo(f"📥 Buscando {len(pedidos)} curso(s) en Canvas")
        seleccion, fallos = resolver_cursos_por_id(client, pedidos, df_terms)
        _avisar_fallos(fallos)
        if not seleccion:
            print(Fore.RED + "\n  Ningún ID resolvió a un curso. Inténtalo de nuevo "
                             "o pulsa ENTER para cancelar.")
            continue
        _mostrar_cursos(seleccion)
        if fallos and not confirmar("\n¿Continuar solo con los cursos resueltos?"):
            continue
        return seleccion


def pedir_cursos_por_sis(client: CanvasClient,
                         df_terms: Optional[pd.DataFrame] = None
                         ) -> Optional[Seleccion]:
    """Pide la ruta de un archivo con ID SIS y resuelve sus cursos.

    El periodo NO se pregunta: va dentro del propio ID SIS
    (PROGRAMA-MATERIA-INGRESO-NRC) y se confirma con el término que devuelve
    Canvas para cada curso.
    """
    print(Fore.CYAN + "\n  Ruta del archivo (.xlsx o .csv) con los ID SIS de los cursos.")
    print(Fore.WHITE + "  Se usa la columna ID_SIS (o SIS_ID / sis_course_id / CANVAS); si")
    print(Fore.WHITE + "  no hay encabezado se toma la primera columna. El periodo va")
    print(Fore.WHITE + "  dentro del ID. ENTER cancela.")
    while True:
        respuesta = input(Fore.YELLOW + "\nArchivo: " + Style.RESET_ALL).strip()
        if not respuesta:
            return None
        # Arrastrar el archivo hasta la consola lo pega entrecomillado.
        ruta = Path(respuesta.strip('"').strip("'")).expanduser()
        try:
            sis_ids = leer_sis_de_archivo(ruta)
        except FileNotFoundError as e:
            print(Fore.RED + f"❌ {e}")
            continue
        except Exception as e:
            print(Fore.RED + f"❌ No se pudo leer {ruta.name}: {type(e).__name__}: {e}")
            continue

        if not sis_ids:
            print(Fore.RED + f"❌ {ruta.name} no tiene ningún ID SIS.")
            continue

        titulo(f"📥 Buscando {len(sis_ids)} curso(s) por ID SIS")
        seleccion, fallos = resolver_cursos_por_sis(client, sis_ids, df_terms)
        _avisar_fallos(fallos)
        if not seleccion:
            print(Fore.RED + "\n  Ningún ID SIS resolvió a un curso.")
            continue
        _mostrar_cursos(seleccion)
        if fallos and not confirmar("\n¿Continuar solo con los cursos resueltos?"):
            continue
        return seleccion


def seleccionar_cursos_libre(client: CanvasClient, df_terms: pd.DataFrame,
                             asignaturas: List[Asignatura],
                             origen: str = "el catálogo") -> Optional[Seleccion]:
    """Elige cursos por catálogo o directamente por ID de URL / ID SIS.

    Envuelve a seleccionar_cursos añadiéndole las dos vías directas, para los
    encargos sueltos que no pasan por el catálogo de asignaturas. None si el
    usuario decide salir.
    """
    while True:
        opcion = elegir_opcion("¿Cómo quieres elegir los cursos?", [
            f"Por periodo y asignatura ({origen})",
            "Pegar los ID de curso (el número de la URL)",
            "Desde un archivo con los ID SIS (el periodo va dentro)",
            "Salir",
        ])
        if opcion == "1":
            seleccion = seleccionar_cursos(client, df_terms, asignaturas, origen)
        elif opcion == "2":
            seleccion = pedir_cursos_por_id(client, df_terms)
        elif opcion == "3":
            seleccion = pedir_cursos_por_sis(client, df_terms)
        else:
            return None
        if seleccion:
            return seleccion
        # Cancelar una vía devuelve a este menú en vez de salir del script: lo
        # normal tras equivocarse de archivo es probar otra vía, no rearrancar.


def seleccionar_cursos(client: CanvasClient, df_terms: pd.DataFrame,
                       asignaturas: List[Asignatura],
                       origen: str = "el catálogo") -> Optional[Seleccion]:
    """El flujo completo: periodos → asignaturas → cursos → acotar.

    None si el usuario decide salir.
    """
    while True:
        periodos = seleccionar_periodos(df_terms)
        if not periodos:
            return None
        elegidas = seleccionar_asignaturas(asignaturas, origen)
        seleccion = resolver_cursos(client, periodos, elegidas)
        if seleccion:
            return acotar_cursos(seleccion)
        print(Fore.RED + "\n❌ Ningún curso coincide con las asignaturas en esos periodos.")
        if not confirmar("¿Elegir otros periodos o asignaturas?"):
            return None

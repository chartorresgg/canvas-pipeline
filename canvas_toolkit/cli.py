"""Utilidades de consola compartidas por los scripts operativos.

Solo contiene lo que estaba copiado 3+ veces entre scripts: banners,
selección de períodos, dry-run, listado de cursos por término y conversión
de fechas Canvas (UTC) a hora de Colombia.

La selección de periodos por INGRESO (contra terms_power_bi.csv) también
vive aquí: canvas_toolkit.terms resuelve los datos y este módulo pone los
menús y los mensajes de error.
"""

from datetime import datetime, timedelta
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
                               account_id: Any = None) -> List[Dict]:
    """Todos los cursos de un término (una sola llamada paginada)."""
    account_id = account_id or config.CANVAS_ACCOUNT_ID
    return list(client.paginate(
        f"accounts/{account_id}/courses",
        params={"enrollment_term_id": term_id, "per_page": 100},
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

#!/usr/bin/env python3
"""
Ampliación de quizzes vencidos a partir de una lista de estudiantes SIN curso.

Caso de uso: una novedad que afecta a un grupo de estudiantes (p. ej. una
región sin conectividad) y llega como un extracto de Banner con PIDM y
PERIODO BANNER, pero sin el curso. 00_ampliacion_por_sis.py necesita el par
(ID SIS, PIDM); aquí el curso se DESCUBRE en Canvas:

    1. Por cada PIDM se busca el usuario (users/sis_user_id:{pidm}).
    2. Se listan sus cursos con matrícula de estudiante activa
       (users/{id}/courses?enrollment_type=student).
    3. Se conservan solo los cursos cuyo término pertenece al PERIODO BANNER
       del estudiante (202660 → 202660-A1, 202660-B2, ...) y a los INGRESOS
       elegidos por el operador. Por defecto, los vigentes (FIN DE CLASES
       hoy o después): ampliar un quiz de un bloque ya cerrado reabre notas
       que ya se reportaron.
    4. De ahí en adelante es el mismo flujo de 00_ampliacion_por_sis.py:
       quizzes vencidos para ESE estudiante (fecha efectiva, override
       personal incluido), vista previa, override con nueva fecha de cierre
       conservando la apertura, +1 intento a quien lo haya agotado, e informe
       Excel por actividad.

Entrada: un Excel con columnas PIDM y PERIODO BANNER (las demás se ignoran).
Se pasa por argumento o, si no, se lee data_pidm.xlsx junto a este script:

    python 01_ampliacion_por_pidm.py "C:\\ruta\\putumayo.xlsx"

Volver a correrlo es seguro: un quiz ya ampliado tiene fecha efectiva futura
y deja de contar como vencido, así que no se toca dos veces.
"""

import importlib.util
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

import pandas as pd
from colorama import Fore

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.cli import confirmar
from canvas_toolkit.terms import Periodo, cargar_terms, fila_a_periodo


def _cargar_base_sis():
    """Importa 00_ampliacion_por_sis.py (y con él el motor de 02_...).

    Se reutilizan su modelo (Fila, Objetivo, Descarte), la detección de
    vencidas, la vista previa, la aplicación y el informe: la única diferencia
    de este script es de dónde sale el curso."""
    ruta = Path(__file__).resolve().parent / "00_ampliacion_por_sis.py"
    spec = importlib.util.spec_from_file_location("ampliacion_por_sis", ruta)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["ampliacion_por_sis"] = modulo
    spec.loader.exec_module(modulo)
    return modulo


aps = _cargar_base_sis()
motor = aps.motor

ARCHIVO_POR_DEFECTO = Path(__file__).resolve().parent / "data_pidm.xlsx"
HILOS = aps.HILOS

COLUMNAS_PIDM = ("pidm", "sis_user_id", "sis_id")
COLUMNAS_PERIODO = ("periodo banner", "periodo_banner", "periodo")


# ── Fase 1: leer el Excel (sin tocar Canvas) ─────────────────────────────────

def _normalizar_pidm(valor) -> str:
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    texto = str(valor).strip()
    return texto[:-2] if texto.endswith(".0") and texto[:-2].isdigit() else texto


def leer_entrada(ruta: Path) -> Tuple[List[Tuple[str, str]], List["aps.Descarte"]]:
    """Devuelve ([(pidm, periodo_banner)], descartes). Deduplica por PIDM."""
    df = pd.read_excel(ruta, dtype=str)
    col_pidm = aps._resolver_columna(df, COLUMNAS_PIDM)
    col_periodo = aps._resolver_columna(df, COLUMNAS_PERIODO)
    if not col_pidm or not col_periodo:
        raise ValueError(f"{ruta.name} debe tener columnas PIDM y PERIODO BANNER. "
                         f"Encontradas: {list(df.columns)}")

    registros, descartes, vistos = [], [], set()
    for numero, fila in enumerate(df.to_dict("records"), start=2):
        pidm = _normalizar_pidm(fila.get(col_pidm))
        periodo = str(fila.get(col_periodo) or "").strip()
        if periodo.endswith(".0"):
            periodo = periodo[:-2]
        if not pidm or not pidm.isdigit():
            descartes.append(aps.Descarte("", pidm, f"Fila {numero}: PIDM vacío o no numérico"))
            continue
        if not (periodo.isdigit() and len(periodo) == 6):
            descartes.append(aps.Descarte("", pidm,
                                          f"Fila {numero}: PERIODO BANNER '{periodo}' inválido"))
            continue
        if (pidm, periodo) in vistos:
            continue
        vistos.add((pidm, periodo))
        registros.append((pidm, periodo))
    return registros, descartes


def terminos_por_periodo(periodos: Iterable[str], df_terms: pd.DataFrame
                         ) -> Dict[str, List[Periodo]]:
    """PERIODO BANNER ('202660') → los periodos del CSV cuyo INGRESO empieza
    por '202660-' y que tienen término de Canvas."""
    resultado: Dict[str, List[Periodo]] = {}
    for periodo in sorted(set(periodos)):
        filas = df_terms[df_terms["_ingreso_norm"].str.startswith(f"{periodo}-", na=False)
                         & df_terms["ID TERM CANVAS"].notna()]
        resultado[periodo] = sorted((fila_a_periodo(f) for _, f in filas.iterrows()),
                                    key=lambda p: (p.inicio_clases, p.ingreso))
    return resultado


def elegir_ingresos(por_periodo: Dict[str, List[Periodo]], hoy: datetime) -> Set[int]:
    """Deja al operador elegir los INGRESOS. ENTER = solo los vigentes."""
    todos = [p for lista in por_periodo.values() for p in lista]
    vigentes = [p for p in todos if p.fin_clases.normalize() >= pd.Timestamp(hoy).normalize()
                and p.inicio_clases <= pd.Timestamp(hoy)]

    print(Fore.WHITE + "\n  Términos de Canvas de los periodos del archivo:")
    for numero, p in enumerate(todos, start=1):
        marca = Fore.GREEN + "vigente" if p in vigentes else Fore.YELLOW + "cerrado/futuro"
        print(Fore.WHITE + f"    {numero:>2}) {p.ingreso:<12} término {p.canvas_term_id:<5} "
                           f"{p.inicio_clases:%d/%m/%Y} → {p.fin_clases:%d/%m/%Y}  " + marca)
    print(Fore.WHITE + f"    ENTER = solo los vigentes ({len(vigentes)})  ·  * = todos")

    while True:
        respuesta = input("\n  Números separados por coma: ").strip()
        if not respuesta:
            return {p.canvas_term_id for p in vigentes}
        if respuesta == "*":
            return {p.canvas_term_id for p in todos}
        partes = [x for x in respuesta.replace(" ", "").split(",") if x]
        if all(x.isdigit() and 1 <= int(x) <= len(todos) for x in partes) and partes:
            return {todos[int(x) - 1].canvas_term_id for x in partes}
        print(Fore.YELLOW + f"  Use números entre 1 y {len(todos)}, ENTER o *.")


def pedir_vencidas_desde() -> Optional[datetime]:
    """Opcional: ampliar solo lo que venció desde una fecha (la de la novedad)."""
    print(Fore.WHITE + "\n  ¿Ampliar solo los quizzes que vencieron DESDE una fecha?")
    print(Fore.WHITE + "  (útil si la dificultad empezó un día concreto)")
    while True:
        texto = input("  Fecha DD/MM/YYYY [ENTER = todos los vencidos]: ").strip()
        if not texto:
            return None
        try:
            return datetime.strptime(texto, "%d/%m/%Y")
        except ValueError:
            print(Fore.YELLOW + "  Formato no válido.")


# ── Fase 2: descubrir cursos en Canvas ───────────────────────────────────────

def _motivo_curso_no_vigente(curso: dict, ahora: datetime) -> Optional[str]:
    """Por qué un curso de un término vigente NO está vigente él mismo.

    El término puede seguir abierto y el curso no: sin publicar, concluido, o
    con fecha de fin propia ya pasada (secciones que cierran antes que el
    término). Ampliar ahí reabriría un aula que ya terminó."""
    estado = curso.get("workflow_state")
    if estado and estado != "available":
        return f"curso en estado '{estado}'"
    fin = curso.get("end_at")
    if fin:
        try:
            fin_dt = datetime.fromisoformat(str(fin).replace("Z", "+00:00"))
        except ValueError:
            return None
        if fin_dt.replace(tzinfo=None) - timedelta(hours=5) < ahora:
            return f"curso finalizó el {aps._fecha_corta(fin)}"
    return None


def cursos_a_objetivos(pidm: str, estudiante: dict, cursos: List[dict],
                       terminos: Dict[int, Periodo], ahora: datetime
                       ) -> Tuple[List["aps.Objetivo"], List["aps.Descarte"]]:
    """Convierte los cursos del estudiante en Objetivos: solo los de los
    términos permitidos para él y que además estén vigentes como curso."""
    objetivos, descartes = [], []
    for curso in cursos:
        term_id = curso.get("enrollment_term_id")
        periodo = terminos.get(int(term_id)) if term_id is not None else None
        if periodo is None:
            continue
        id_sis = curso.get("sis_course_id") or f"canvas-{curso['id']}"
        motivo = _motivo_curso_no_vigente(curso, ahora)
        if motivo:
            descartes.append(aps.Descarte(id_sis, pidm, f"No vigente: {motivo}"))
            continue
        fila = aps.Fila(id_sis=id_sis, pidm=pidm, ingreso=periodo.ingreso,
                        term_id=periodo.canvas_term_id, etiqueta_periodo=periodo.ingreso)
        objetivos.append(aps.Objetivo(fila=fila, estudiante=estudiante, curso=curso))
    return objetivos, descartes


def descubrir(client: CanvasClient, registros: List[Tuple[str, str]],
              terminos_por_banner: Dict[str, Dict[int, Periodo]]
              ) -> Tuple[List["aps.Objetivo"], List["aps.Descarte"]]:
    def _uno(registro):
        pidm, periodo = registro
        try:
            estudiante = client.get_by_sis_user_id(pidm)
            if not estudiante:
                return [], [aps.Descarte("", pidm, f"PIDM {pidm} no existe en Canvas")]
            cursos = list(client.paginate(
                f"users/{estudiante['id']}/courses",
                params={"enrollment_type": "student", "enrollment_state": "active",
                        "per_page": 100},
                operation=f"Cursos del estudiante {pidm}"))
        except CanvasAPIError as e:
            return [], [aps.Descarte("", pidm, f"Error de API: {e}")]
        objetivos, no_vigentes = cursos_a_objetivos(
            pidm, estudiante, cursos, terminos_por_banner.get(periodo, {}), datetime.now())
        if not objetivos:
            no_vigentes.append(aps.Descarte("", pidm,
                                            f"{estudiante.get('name', pidm)}: sin cursos vigentes "
                                            f"en los términos elegidos de {periodo}"))
        return objetivos, no_vigentes

    objetivos, descartes = [], []
    with ThreadPoolExecutor(max_workers=HILOS) as pool:
        for hechas, (objs, descs) in enumerate(pool.map(_uno, registros), start=1):
            objetivos.extend(objs)
            descartes.extend(descs)
            if hechas % 50 == 0 or hechas == len(registros):
                print(Fore.WHITE + f"    {hechas}/{len(registros)} estudiantes consultados…",
                      end="\r", flush=True)
    print()
    return objetivos, descartes


# ── Fase 3: vencidas ─────────────────────────────────────────────────────────

def filtrar_desde(actividades: List[dict], desde: Optional[datetime]) -> List[dict]:
    if desde is None:
        return actividades
    resultado = []
    for actividad in actividades:
        vence = actividad.get("due_at_local")
        if vence is not None and vence.replace(tzinfo=None) >= desde:
            resultado.append(actividad)
    return resultado


def no_presentado(actividad: dict) -> bool:
    """True si el estudiante nunca presentó el quiz.

    Se mira el número de intentos realizados y no el estado de la entrega:
    un quiz no presentado puede quedar 'graded' con 0 por la política de
    faltantes, y sigue siendo alguien que no lo presentó. Un quiz eximido
    ('excused') no se amplía: el docente ya resolvió ese caso."""
    if actividad.get("workflow_state") == "excused":
        return False
    return not actividad.get("intentos_realizados")


def buscar_vencidas(objetivos: List["aps.Objetivo"], ahora: datetime,
                    desde: Optional[datetime], descartes: List["aps.Descarte"],
                    solo_no_presentados: bool = False) -> List["aps.Objetivo"]:
    def _uno(objetivo):
        try:
            vencidas = filtrar_desde(aps.detectar_vencidas(objetivo, ahora), desde)
            if solo_no_presentados:
                presentadas = [a for a in vencidas if not no_presentado(a)]
                vencidas = [a for a in vencidas if no_presentado(a)]
                objetivo.presentadas_excluidas = len(presentadas)
            objetivo.actividades = vencidas
            return objetivo, None
        except CanvasAPIError as e:
            return objetivo, aps.Descarte(objetivo.fila.id_sis, objetivo.fila.pidm,
                                          f"Error al leer actividades: {e}")

    con_vencidas = []
    with ThreadPoolExecutor(max_workers=HILOS) as pool:
        for hechas, (objetivo, descarte) in enumerate(pool.map(_uno, objetivos), start=1):
            if descarte:
                descartes.append(descarte)
            elif objetivo.actividades:
                con_vencidas.append(objetivo)
            if hechas % 25 == 0 or hechas == len(objetivos):
                print(Fore.WHITE + f"\n    {hechas}/{len(objetivos)} cursos revisados "
                                   f"· {len(con_vencidas)} con vencidas", flush=True)
    return con_vencidas


def resumen_compacto(objetivos: List["aps.Objetivo"]) -> None:
    por_ingreso: Dict[str, List[int]] = {}
    for o in objetivos:
        datos = por_ingreso.setdefault(o.fila.etiqueta_periodo, [0, 0])
        datos[0] += 1
        datos[1] += len(o.actividades)
    print(Fore.WHITE + "\n  Por término:")
    for ingreso, (cursos, actividades) in sorted(por_ingreso.items()):
        print(Fore.WHITE + f"    {ingreso:<12} {cursos:>5} curso-estudiante  "
                           f"{actividades:>6} quiz(zes)")


# ── Orquestación ─────────────────────────────────────────────────────────────

def main() -> None:
    if not config.validate():
        sys.exit(1)

    aps.titulo("🎓 Ampliación de quizzes vencidos — lista por PIDM (sin curso)")
    motor.preguntar_modo()
    simulacion = motor.MODO_SIMULACION
    client = motor.client if simulacion else CanvasClient()

    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else ARCHIVO_POR_DEFECTO
    if not ruta.is_file():
        print(Fore.RED + f"\n❌ No se encontró {ruta}")
        sys.exit(1)

    try:
        df_terms = cargar_terms()
        registros, descartes = leer_entrada(ruta)
    except (FileNotFoundError, ValueError, OSError) as e:
        print(Fore.RED + f"\n❌ {e}")
        sys.exit(1)

    aps.titulo(f"📖 {ruta.name}")
    conteo: Dict[str, int] = {}
    for _, periodo in registros:
        conteo[periodo] = conteo.get(periodo, 0) + 1
    print(Fore.WHITE + f"  Estudiantes: {len(registros)}  ·  "
                       + "  ·  ".join(f"{p}: {n}" for p, n in sorted(conteo.items())))
    if descartes:
        print(Fore.YELLOW + f"  ⚠️  {len(descartes)} fila(s) descartada(s)")
    if not registros:
        return

    por_periodo = terminos_por_periodo(conteo, df_terms)
    sin_terminos = [p for p, lista in por_periodo.items() if not lista]
    if sin_terminos:
        print(Fore.YELLOW + f"  ⚠️  Sin términos en terms_power_bi.csv: {', '.join(sin_terminos)}")

    ahora = datetime.now()
    elegidos = elegir_ingresos(por_periodo, ahora)
    if not elegidos:
        print(Fore.RED + "\n❌ No hay términos seleccionados.")
        return
    terminos_por_banner = {
        banner: {p.canvas_term_id: p for p in lista if p.canvas_term_id in elegidos}
        for banner, lista in por_periodo.items()}
    print(Fore.WHITE + "  Seleccionados: " + ", ".join(
        p.ingreso for d in terminos_por_banner.values() for p in d.values()))

    desde = pedir_vencidas_desde()
    solo_no_presentados = confirmar(
        "\n¿Ampliar SOLO los quizzes que el estudiante NO ha presentado? (recomendado)")

    if not confirmar(f"\n¿Consultar en Canvas los cursos de {len(registros)} estudiante(s)?"):
        print(Fore.YELLOW + "Cancelado.")
        return

    aps.titulo("🔎 Descubriendo cursos de cada estudiante")
    objetivos, descartes_canvas = descubrir(client, registros, terminos_por_banner)
    descartes.extend(descartes_canvas)
    print(Fore.WHITE + f"  {len(objetivos)} par(es) estudiante-curso "
                       f"de {len({o.fila.pidm for o in objetivos})} estudiante(s)")
    if not objetivos:
        aps.generar_informe([], descartes, ahora, simulacion)
        return

    aps.titulo("🔴 Buscando quizzes vencidos")
    con_vencidas = buscar_vencidas(objetivos, ahora, desde, descartes, solo_no_presentados)
    if solo_no_presentados:
        excluidas = sum(getattr(o, "presentadas_excluidas", 0) for o in objetivos)
        print(Fore.WHITE + f"\n  Quizzes vencidos ya presentados (excluidos): {excluidas}")
    if not con_vencidas:
        print(Fore.GREEN + "\n  ✅ Nadie tiene quizzes vencidos. Nada que ampliar.")
        aps.generar_informe([], descartes, ahora, simulacion)
        return
    resumen_compacto(con_vencidas)

    aps.titulo("📅 FECHA DE CIERRE DE LA AMPLIACIÓN")
    print(Fore.YELLOW + "  La apertura de cada actividad se conserva tal como está.")
    fin = aps.solicitar_fecha_cierre()
    if not fin:
        print(Fore.RED + "\n❌ Sin fecha. Cancelado.")
        return

    if confirmar(f"\n¿Ver el detalle completo ({len(con_vencidas)} curso-estudiante)?"):
        aps.mostrar_vista_previa(con_vencidas, fin)
    else:
        total = sum(len(o.actividades) for o in con_vencidas)
        print(Fore.WHITE + f"\n  {len({o.fila.pidm for o in con_vencidas})} estudiante(s) · "
                           f"{len(con_vencidas)} curso(s) · {total} quiz(zes) a ampliar "
                           f"hasta {fin:%d/%m/%Y %H:%M}")

    aviso = ("🧪 SIMULACIÓN: no se hará ningún cambio real." if simulacion
             else "🚀 EJECUCIÓN REAL: esto modificará Canvas.")
    print(Fore.YELLOW + f"\n  {aviso}")
    if not confirmar("\n¿Confirmas aplicar estas ampliaciones?"):
        print(Fore.YELLOW + "Cancelado. No se hizo ningún cambio.")
        return

    resultados = aps.aplicar(con_vencidas, fin)
    aplicadas = sum(1 for r in resultados if r["Resultado"] == "Aplicada")
    aps.titulo("📊 RESULTADO")
    print(Fore.GREEN + f"  ✅ Aplicadas: {aplicadas}")
    if len(resultados) - aplicadas:
        print(Fore.RED + f"  ❌ Fallidas:  {len(resultados) - aplicadas}")
    informe = aps.generar_informe(resultados, descartes, fin, simulacion)
    if informe:
        destino = informe.with_name(informe.name.replace("ampliacion_tardios_",
                                                         f"ampliacion_{ruta.stem}_"))
        informe.replace(destino)
        print(Fore.GREEN + f"  📤 Informe final: {destino}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido. Lo ya aplicado en Canvas no se revierte.")

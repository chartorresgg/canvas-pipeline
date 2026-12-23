#!/usr/bin/env python3
"""
Auditoría de actividades de Canvas LMS por período.

Genera dos tipos de informe Excel:
  1. Ponderaciones  — nivel curso: total de actividades y points_possible,
                      comparativa entre los períodos cargados, top-20 y
                      cursos sin actividades.
  2. Fechas         — nivel actividad: unlock_at / due_at / lock_at;
                      hojas "próximas 30 días" y "sin fechas asignadas".

Los assignments se descargan UNA vez por juego de períodos y de ahí salen
tanto el informe 1 (agregado por curso) como el 2 (detalle por actividad):
antes cada informe repetía el mismo barrido y pagaba el doble de cuota de
API. La opción "Refrescar datos" del menú vuelve a bajarlos si algo cambió
en Canvas a mitad de sesión.

La descarga va en paralelo (6 cursos a la vez por defecto), porque un
barrido secuencial se pasa el tiempo esperando respuestas. Se ajusta con la
variable de entorno CANVAS_HILOS: bájala si Canvas empieza a responder
403/429 por límite de tasa, ponla en 1 para volver al recorrido secuencial.

Un curso que falle en la API no tumba el informe: se anota en la hoja
"Errores" y el recorrido sigue. Los que fallaron por algo pasajero (5xx,
cuota agotada) se reintentan una vez al final; los que fallaron por
permisos o por no existir no, porque insistir solo gastaría cuota. El
"Resumen" siempre dice cuántos cursos quedaron fuera, para que un informe
incompleto no se lea como completo.

Cada informe escribe SIEMPRE todas sus hojas, vacías con encabezados si no
hay filas. Que la hoja "Errores" desapareciera en las corridas sin errores
rompía cualquier consumo automatico del Excel (Power BI), y justo la hoja
que avisa de datos incompletos es la que menos debe faltar.

Todas las fechas se muestran en hora de Colombia (UTC-5). Canvas las
entrega en UTC; los informes anteriores a este cambio están corridos 5
horas respecto a estos. Cada fecha de actividad va acompañada de su día de
la semana en español (dia_inicio, dia_fin), que es como se revisa el
calendario del período: "esto abre un martes" antes que la fecha exacta.

Las actividades de apoyo que no son evaluación real (foros de dudas,
validaciones de módulo — ver ACTIVIDADES_OMITIDAS) quedan FUERA de los dos
informes. Se descartan en la recolección, así que tampoco cuentan en
'Total_Actividades' ni en 'Ponderacion_Total': un curso cuyas únicas
actividades sean de esas aparecerá en 'Cursos_Sin_Actividades'. Cuántas se
omitieron se dice en la consola y en el 'Resumen' de cada informe, porque
un informe que calla lo que descartó se lee como completo sin serlo.

Los períodos se eligen por su INGRESO ("202680-K1") contra
data/00_terms/terms_power_bi.csv, igual que en 01_fechas_actividades.py: se
puede pedir el lote de períodos vigentes y futuros de un nivel de estudio,
uno o varios INGRESO sueltos, o —como escape para períodos que todavía no
están en el CSV— IDs de término de Canvas.

Fuente de datos: API Canvas paginada vía canvas_toolkit. Solo lee.
"""

import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, List, NamedTuple, Optional, Tuple

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit.io_utils import find_project_root
from canvas_toolkit import CanvasClient, CanvasAPIError, config
from canvas_toolkit.io_utils import generate_timestamp
from canvas_toolkit.terms import PeriodoSeleccionado, cargar_terms
from canvas_toolkit.cli import (
    OFFSET_COLOMBIA, a_fecha_local, elegir_opcion, menu_nivel, pedir_periodos,
    pedir_periodos_vigentes, pedir_term_ids,
)

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
BAR = "─" * 60
OUTPUT_DIR = find_project_root(__file__) / "data" / "04_activities" / "informes"

SIN_FECHA = "No definida"
ZONA_HORARIA = "America/Bogota (UTC-5)"

# Los períodos a auditar, con sus cursos ya listados. Se resuelve una sola
# vez por corrida y se reutiliza en los dos informes.
Seleccion = List[Tuple[PeriodoSeleccionado, List[dict]]]


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ahora_local() -> datetime:
    """Hora de Colombia, derivada de UTC y no del reloj de la máquina.

    Así el corte de 'próximas 30 días' da lo mismo se ejecute donde se
    ejecute el script, y compara contra fechas de la misma zona que las que
    se escriben en el Excel."""
    return (datetime.now(tz=timezone.utc) - OFFSET_COLOMBIA).replace(tzinfo=None)


def _fecha_local(fecha_str: str | None) -> str:
    """Timestamp ISO de Canvas (UTC) -> 'YYYY-MM-DD HH:MM:SS' en hora de
    Colombia, que es como las lee quien recibe el informe.

    Canvas responde siempre en UTC. Mostrarlo tal cual corría 5 horas cada
    vencimiento: una actividad que cierra el martes a las 23:55 aparecía
    como miércoles 04:55."""
    if not fecha_str:
        return SIN_FECHA
    try:
        return a_fecha_local(fecha_str).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, AttributeError):
        return fecha_str


# Los nombres van escritos a mano y no con strftime("%A"): ese depende del
# locale del sistema (en Windows, por defecto, devuelve "Tuesday") y
# locale.setlocale() es estado global del proceso, nada seguro en un script
# que descarga con seis hilos a la vez.
DIAS_SEMANA = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def _dia_local(fecha_str: str | None) -> str:
    """Timestamp ISO de Canvas (UTC) -> día de la semana en Colombia.

    Va sobre la fecha YA convertida a hora local, no sobre la de Canvas: una
    actividad que abre el martes a las 20:00 en Bogotá es miércoles en UTC, y
    el día que se revisa en el calendario del período es el primero."""
    if not fecha_str:
        return SIN_FECHA
    try:
        return DIAS_SEMANA[a_fecha_local(fecha_str).weekday()]
    except (ValueError, TypeError, AttributeError, IndexError):
        return SIN_FECHA


# Actividades de apoyo que no son evaluación real y ensucian tanto el detalle
# de fechas como las ponderaciones. Se comparan normalizadas (sin tildes, en
# minúsculas) y por CONTENIDO, no por igualdad: en Canvas casi nunca están
# escritas tal cual, sino como "Foro de dudas - Semana 3" o "Validación de
# módulo 2". Por eso el plural va aparte del singular: "foro de dudas" no es
# subcadena de "foros de dudas". Para omitir otra, añade una línea.
ACTIVIDADES_OMITIDAS = (
    "foro de dudas",
    "foros de dudas",
    "validacion de modulo",
)


def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar nombres escritos a mano.

    Los nombres los teclea cada docente: "Validación", "validacion" y
    "VALIDACIÓN de Módulo" son la misma actividad y deben omitirse las tres."""
    descompuesto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in descompuesto if not unicodedata.combining(c)).lower()


def _se_omite(nombre: str) -> bool:
    return any(patron in _normalizar(nombre) for patron in ACTIVIDADES_OMITIDAS)


def _listar_cursos(client: CanvasClient, term_id: str) -> list[dict]:
    return list(client.paginate(
        f"accounts/{ACCOUNT_ID}/courses",
        params={"enrollment_term_id": term_id, "per_page": 100},
        operation=f"Listar cursos del período {term_id}",
    ))


def _listar_actividades(client: CanvasClient, course_id: int) -> list[dict]:
    return list(client.paginate(
        f"courses/{course_id}/assignments",
        params={"per_page": 100},
        operation=f"Listar actividades del curso {course_id}",
    ))


def _campos_periodo(sel: PeriodoSeleccionado) -> dict:
    """Columnas de identificación del período, iguales en los dos informes.

    Va tanto el INGRESO (lo que se lee en el reporte) como el ID de término
    (lo que se busca en Canvas): con solo uno de los dos siempre falta el
    otro a la hora de cruzar el Excel con otra fuente."""
    return {
        "Periodo":    sel.etiqueta,
        "Periodo_ID": sel.term_id,
        "Nivel":      sel.nivel,
    }


def _etiquetas(seleccion: Seleccion) -> str:
    return ", ".join(sel.etiqueta for sel, _ in seleccion)


def _slug_periodos(seleccion: Seleccion) -> str:
    """Fragmento de nombre de archivo con los períodos auditados.

    Se acota a tres: un lote puede traer diez períodos y el nombre resultante
    no cabría en una ruta de Windows."""
    etiquetas = [re.sub(r"[^A-Za-z0-9._-]", "-", sel.etiqueta) for sel, _ in seleccion]
    if len(etiquetas) <= 3:
        return "_".join(etiquetas)
    return f"{len(etiquetas)}periodos_{etiquetas[0]}_a_{etiquetas[-1]}"


def _nombre_hoja(nombre: str) -> str:
    """Nombre válido de hoja de Excel: sin []:*?/\\ y máximo 31 caracteres."""
    return re.sub(r"[\[\]:*?/\\]", "-", nombre)[:31]


class _CursoFallido(NamedTuple):
    sel: PeriodoSeleccionado
    curso: dict
    error: Exception
    reintentado: bool = False


# Estados que suelen resolverse solos. El cliente ya reintenta por su cuenta
# ante errores de red y límite de tasa (5 intentos con backoff), así que lo
# que llega hasta aquí es lo que sobrevivió a eso; aun así, una segunda
# pasada tras una pausa rescata cursos cuando Canvas venía sobrecargado o la
# cuota estaba agotada.
ESTADOS_TRANSITORIOS = frozenset({429, 500, 502, 503, 504})
ESPERA_ANTES_DE_REINTENTAR = 5  # segundos


def _vale_reintentar(error: Exception) -> bool:
    """Si tiene sentido volver a pedir el curso.

    Un 403 de permisos o un 404 no van a cambiar por insistir: reintentarlos
    solo gastaría cuota, y en una cuenta con cientos de cursos ajenos serían
    cientos de peticiones inútiles. Sí se reintenta el 403 de Canvas cuando
    es throttling disfrazado: su documentación usa 403 para 'Rate Limit
    Exceeded', y eso sí se recupera solo."""
    if not isinstance(error, CanvasAPIError):
        return True  # error de red o inesperado: puede ser pasajero
    if error.status_code in ESTADOS_TRANSITORIOS:
        return True
    return (error.status_code == 403
            and "rate limit exceeded" in (error.body or "").lower())


def _fila_error(fallido: _CursoFallido) -> dict:
    return {
        **_campos_periodo(fallido.sel),
        "Curso_ID":     fallido.curso.get("id"),
        "Curso_Nombre": fallido.curso.get("name", ""),
        "Error":        str(fallido.error),
        "Reintentado":  "Sí" if fallido.reintentado else "No",
    }


HILOS_POR_DEFECTO = 6
HILOS_MAXIMO = 16


def _hilos() -> int:
    """Cuántos cursos se piden a Canvas a la vez.

    Un barrido secuencial gasta casi todo su tiempo esperando respuestas, así
    que paralelizar es lo que más acorta la corrida. El tope no es arbitrario:
    CanvasClient monta el adaptador HTTP con pool_maxsize=20, y por encima de
    eso los hilos se quedarían haciendo cola por una conexión.

    Se puede bajar con CANVAS_HILOS si Canvas empieza a responder 403/429 por
    límite de tasa; con 1 el recorrido vuelve a ser secuencial."""
    try:
        valor = int(os.getenv("CANVAS_HILOS", HILOS_POR_DEFECTO))
    except ValueError:
        return HILOS_POR_DEFECTO
    return max(1, min(valor, HILOS_MAXIMO))


def _ejecutar_en_paralelo(accion: Callable, pendientes: List[Tuple[PeriodoSeleccionado, dict]],
                           descripcion: str, colour: str = "cyan"
                           ) -> Tuple[List[Any], List[_CursoFallido]]:
    """Ejecuta `accion(sel, curso)` sobre cada par, en varios hilos.

    Devuelve (resultados, fallidos) en el ORDEN DE ENTRADA, no en el de
    finalización: dos corridas sobre los mismos datos tienen que producir el
    mismo Excel, y con hilos el orden de llegada es impredecible.
    """
    exitos: dict[int, Any] = {}
    fallidos: dict[int, _CursoFallido] = {}
    barra = tqdm(total=len(pendientes), desc=descripcion, unit="curso",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour=colour)

    with ThreadPoolExecutor(max_workers=_hilos()) as pool:
        futuros = {pool.submit(accion, sel, curso): i
                   for i, (sel, curso) in enumerate(pendientes)}
        try:
            for futuro in as_completed(futuros):
                indice = futuros[futuro]
                sel, curso = pendientes[indice]
                try:
                    exitos[indice] = futuro.result()
                except Exception as e:
                    fallidos[indice] = _CursoFallido(sel, curso, e)
                barra.update(1)
        except KeyboardInterrupt:
            # Sin cancelar la cola, salir del `with` esperaría a que se
            # ejecuten TODOS los cursos encolados: un Ctrl+C sobre un lote
            # grande tardaría minutos en surtir efecto. Cancelándola solo se
            # espera a los que ya están en vuelo.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            barra.close()

    return ([exitos[i] for i in sorted(exitos)],
            [fallidos[i] for i in sorted(fallidos)])


def _recorrer_cursos(seleccion: Seleccion, accion: Callable,
                      reintentar: bool = True) -> Tuple[List[Any], List[dict]]:
    """Aplica `accion(sel, curso)` a cada curso de la selección, en paralelo y
    aislando los fallos: el que reviente se anota y el recorrido continúa.

    Sin ese aislamiento, un solo curso ilegible aborta un barrido de cientos y
    se pierde todo lo ya descargado — client.paginate lanza CanvasAPIError a
    propósito (strict=True) para no devolver listas parciales en silencio, así
    que hay que atajarlo aquí, curso por curso.

    `accion` DEVUELVE lo que produjo para ese curso; no debe acumular nada por
    su cuenta. Es lo que hace segura la concurrencia (ningún hilo toca
    estructuras compartidas) y a la vez lo que hace inofensivo el reintento:
    un curso que falla se vuelve a ejecutar entero, y si hubiera ido dejando
    filas a medias antes de reventar, quedarían duplicadas.

    Devuelve (resultados, filas de error). Las filas de error van a la hoja
    'Errores' de cada informe.
    """
    resultados: List[Any] = []
    fallidos: List[_CursoFallido] = []
    for sel, cursos in seleccion:
        r, f = _ejecutar_en_paralelo(accion, [(sel, c) for c in cursos],
                                      descripcion=f"  {sel.etiqueta}")
        resultados.extend(r)
        fallidos.extend(f)

    if fallidos and reintentar:
        recuperados, fallidos = _reintentar(accion, fallidos)
        # Los recuperados se añaden al final en vez de en su posición
        # original: el orden dentro de una corrida sigue siendo estable, y
        # reordenar por un fallo transitorio no aporta nada.
        resultados.extend(recuperados)

    if fallidos:
        print(Fore.RED + f"\n⚠️  {len(fallidos)} curso(s) fallaron y quedan FUERA de los datos; "
                         "van anotados en la hoja 'Errores'.")
    return resultados, [_fila_error(f) for f in fallidos]


def _reintentar(accion: Callable, fallidos: List[_CursoFallido]
                 ) -> Tuple[List[Any], List[_CursoFallido]]:
    """Segunda y última pasada sobre los cursos que fallaron por algo
    transitorio. Devuelve (resultados recuperados, fallos definitivos)."""
    reintentables = [f for f in fallidos if _vale_reintentar(f.error)]
    definitivos = [f for f in fallidos if not _vale_reintentar(f.error)]
    if not reintentables:
        return [], definitivos

    print(Fore.YELLOW + f"\n🔁 {len(reintentables)} curso(s) fallaron por algo que puede ser "
                        f"pasajero. Reintentando en {ESPERA_ANTES_DE_REINTENTAR}s...")
    # La pausa no es cortesía: si lo que falló fue la cuota de la API,
    # reintentar de inmediato vuelve a fallar seguro.
    time.sleep(ESPERA_ANTES_DE_REINTENTAR)

    recuperados, siguen_fallando = _ejecutar_en_paralelo(
        accion, [(f.sel, f.curso) for f in reintentables],
        descripcion="  Reintento", colour="yellow")

    if recuperados:
        print(Fore.GREEN + f"   ✅ {len(recuperados)} curso(s) recuperados en el reintento.")
    return recuperados, definitivos + [f._replace(reintentado=True) for f in siguen_fallando]


@contextmanager
def _excel(path: Path):
    """ExcelWriter que nunca deja un informe a medias en la carpeta.

    openpyxl guarda lo escrito hasta el momento al cerrar el writer, así que
    un Ctrl+C —o un disco lleno— a mitad de las hojas dejaba un .xlsx con
    solo algunas de ellas y con pinta de estar completo. Se escribe en un
    temporal y solo se renombra al nombre definitivo cuando todas las hojas
    están dentro; si algo falla, el temporal se borra.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    parcial = path.with_name(path.name + ".parcial")
    try:
        with pd.ExcelWriter(parcial, engine="openpyxl") as writer:
            yield writer
        parcial.replace(path)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise


def _a_dataframe(filas: List[dict], columnas: List[str]) -> pd.DataFrame:
    """DataFrame que conserva sus columnas aunque no haya ni una fila.

    Con una lista vacía pandas devuelve un DataFrame sin columnas, y
    cualquier df["Columna"] posterior revienta con KeyError. Pasa cuando
    todos los cursos fallan, o cuando los períodos elegidos no tienen
    actividades."""
    return pd.DataFrame(filas) if filas else pd.DataFrame(columns=columnas)


def _total(serie: pd.Series) -> float:
    """Suma de una columna de ponderaciones, conservando los decimales.

    No se usa int(): Canvas admite points_possible decimal (12.5), y truncar
    hacía que el 'Resumen' contradijera al 'Detalle_Cursos' — el detalle
    decía 30.5 y el resumen 30. Sobre cientos de cursos la diferencia se
    acumula, y los promedios que salían de ese total ya nacían mal.

    El round(2) final es contra el ruido de la suma en coma flotante
    (12.5 + 12.5 + 5.5 puede dar 30.500000000000004)."""
    return round(float(serie.sum()), 2)


def _conteo(serie: pd.Series) -> int:
    """Suma de una columna que cuenta cosas enteras (actividades, cursos)."""
    return int(serie.sum())


def _promedio(serie: pd.Series) -> float:
    """Media redondeada; 0 en vez de NaN cuando no hay filas."""
    return round(serie.mean(), 2) if len(serie) else 0.0


def _mayores(df: pd.DataFrame, n: int, columna: str, columnas: List[str]) -> pd.DataFrame:
    """Las n filas con mayor valor en `columna`, tolerando el DataFrame vacío.

    En un DataFrame sin filas todas las columnas quedan con dtype object y
    nlargest lanza TypeError en vez de devolver el vacío; aquí se devuelve
    la hoja vacía con sus encabezados, que es lo que espera el Excel."""
    if df.empty:
        return df[columnas]
    return df.nlargest(n, columna)[columnas]


# ── Recolección: una sola pasada por los assignments ──────────────────────────

COLUMNAS_CURSO = [
    "Periodo", "Periodo_ID", "Nivel", "Curso_ID", "Curso_Nombre", "Curso_SIS_ID",
    "Total_Actividades", "Ponderacion_Total", "Estado_Curso", "Tipos_Actividades",
]

COLUMNAS_ACTIVIDAD = [
    "Periodo", "Periodo_ID", "Nivel", "Curso_ID", "Curso_Nombre", "Curso_SIS_ID",
    "Actividad_ID", "Actividad_Nombre", "Ponderacion", "Fecha_Inicio", "dia_inicio",
    "Fecha_Vencimiento", "dia_fin", "Fecha_Bloqueo", "Tipo_Submission", "Publicada",
]

COLUMNAS_PROXIMAS = COLUMNAS_ACTIVIDAD + ["Dias_Restantes"]

# El esquema de la hoja 'Errores' lo produce _fila_error; se declara aquí
# para poder escribirla vacía (con encabezados) cuando no hubo ningún fallo.
COLUMNAS_ERROR = [
    "Periodo", "Periodo_ID", "Nivel", "Curso_ID", "Curso_Nombre", "Error",
    "Reintentado",
]


@dataclass
class Recoleccion:
    """Los assignments de la selección, descargados una sola vez.

    De aquí salen los dos informes de actividades sin volver a pedir nada:
    el de ponderaciones usa `cursos` (una fila por curso) y el de fechas usa
    `actividades` (una fila por assignment). Antes cada uno hacía su propio
    barrido de courses/{id}/assignments sobre exactamente los mismos cursos.
    """
    seleccion: Seleccion
    cursos: List[dict] = field(default_factory=list)
    actividades: List[dict] = field(default_factory=list)
    errores: List[dict] = field(default_factory=list)
    # Cuántas actividades se descartaron por ACTIVIDADES_OMITIDAS. Se lleva la
    # cuenta para poder decirlo en el informe: los totales están calculados
    # sobre un subconjunto y quien lo lea tiene que saberlo.
    omitidas: int = 0

    @property
    def df_cursos(self) -> pd.DataFrame:
        return _a_dataframe(self.cursos, COLUMNAS_CURSO)

    @property
    def df_actividades(self) -> pd.DataFrame:
        return _a_dataframe(self.actividades, COLUMNAS_ACTIVIDAD)


def _procesar_curso(client: CanvasClient, sel: PeriodoSeleccionado,
                     curso: dict) -> Tuple[dict, List[dict], int]:
    """Descarga los assignments de un curso y arma sus filas.

    Devuelve (fila de curso, filas de actividad, actividades omitidas) en vez
    de acumular en una estructura compartida: así se puede llamar desde varios
    hilos sin lock y un reintento no puede duplicar nada (ver
    _recorrer_cursos).

    Las actividades de ACTIVIDADES_OMITIDAS se descartan aquí, antes de contar
    nada, para que los dos informes hablen del mismo universo: si el filtro se
    aplicara solo al escribir el detalle, 'Total_Actividades' diría 12 y la
    hoja de actividades traería 9 filas.
    """
    descargadas = _listar_actividades(client, curso["id"])
    actividades = [a for a in descargadas if not _se_omite(a.get("name", ""))]
    omitidas = len(descargadas) - len(actividades)
    base = {
        **_campos_periodo(sel),
        "Curso_ID":     curso["id"],
        "Curso_Nombre": curso.get("name", ""),
        # `or ""` y no un default en .get(): Canvas manda sis_course_id: null
        # para los cursos sin SIS, y .get(clave, "") solo devuelve el default
        # cuando la CLAVE falta, no cuando su valor es None.
        "Curso_SIS_ID": curso.get("sis_course_id") or "",
    }

    filas_actividad = []
    puntos_total = 0
    tipos: dict[str, int] = {}
    for act in actividades:
        pts = act.get("points_possible") or 0
        puntos_total += pts
        for t in act.get("submission_types", ["unknown"]):
            tipos[t] = tipos.get(t, 0) + 1

        filas_actividad.append({
            **base,
            "Actividad_ID":      act.get("id"),
            "Actividad_Nombre":  act.get("name", ""),
            "Ponderacion":       pts,
            "Fecha_Inicio":      _fecha_local(act.get("unlock_at")),
            "dia_inicio":        _dia_local(act.get("unlock_at")),
            "Fecha_Vencimiento": _fecha_local(act.get("due_at")),
            "dia_fin":           _dia_local(act.get("due_at")),
            "Fecha_Bloqueo":     _fecha_local(act.get("lock_at")),
            "Tipo_Submission":   ", ".join(act.get("submission_types", [])),
            "Publicada":         "Sí" if act.get("published") else "No",
        })

    fila_curso = {
        **base,
        "Total_Actividades": len(actividades),
        # round(2) porque sumar decimales en coma flotante deja ruido
        # (12.5 + 12.5 + 5.5 = 30.500000000000004) que acabaría en el Excel.
        "Ponderacion_Total": round(puntos_total, 2),
        "Estado_Curso":      curso.get("workflow_state", ""),
        "Tipos_Actividades": ", ".join(f"{k}:{v}" for k, v in tipos.items()),
    }
    return fila_curso, filas_actividad, omitidas


def recolectar_actividades(client: CanvasClient, seleccion: Seleccion) -> Recoleccion:
    """Recorre los cursos una vez y arma las dos granularidades a la vez.

    Los cursos sin ninguna actividad quedan igualmente en `cursos` (con
    total 0): son justamente los que interesa listar en el informe, y un
    groupby sobre las actividades los haría desaparecer."""
    titulo(f"📥 Descargando actividades de Canvas ({_hilos()} en paralelo)")
    datos = Recoleccion(seleccion=seleccion)

    resultados, datos.errores = _recorrer_cursos(
        seleccion, lambda sel, curso: _procesar_curso(client, sel, curso))

    for fila_curso, filas_actividad, omitidas in resultados:
        datos.cursos.append(fila_curso)
        datos.actividades.extend(filas_actividad)
        datos.omitidas += omitidas

    print(Fore.WHITE + f"   {len(datos.cursos)} cursos · {len(datos.actividades)} actividades")
    if datos.omitidas:
        print(Fore.YELLOW + f"   ⏭️  {datos.omitidas} actividad(es) omitidas por nombre "
                            f"({', '.join(ACTIVIDADES_OMITIDAS)}); no cuentan en ningún total.")
    return datos


# ── Informe 1: Ponderaciones (nivel curso) ────────────────────────────────────

def generar_informe_ponderaciones(datos: Recoleccion) -> Path:
    """
    Por cada curso: total de actividades y suma de points_possible.
    Hojas: Detalle_Cursos, Resumen, Comparativa_Periodos, P_{ingreso} (solo
           con más de un período), Top_20_Actividades, Top_20_Ponderacion,
           Cursos_Sin_Actividades, Errores.

    La comparativa entre períodos era antes un informe aparte que volvía a
    descargar exactamente los mismos assignments; es un groupby sobre estas
    mismas filas, así que sale gratis y vive aquí.
    """
    titulo("📊 Generando informe de ponderaciones y actividades...")
    seleccion, errores = datos.seleccion, datos.errores

    df = datos.df_cursos
    df_periodos = _comparativa_periodos(df, seleccion, errores)
    path = OUTPUT_DIR / f"informe_cursos_{generate_timestamp()}.xlsx"

    with _excel(path) as writer:
        df.to_excel(writer, sheet_name="Detalle_Cursos", index=False)

        pd.DataFrame({
            "Métrica": [
                "Períodos", "Total Cursos", "Total Actividades",
                "Ponderación Global", "Promedio Act/Curso",
                "Promedio Pond/Curso", "Cursos sin Actividades",
                "Actividades Omitidas", "Nombres Omitidos",
                "Cursos con Error",
            ],
            "Valor": [
                _etiquetas(seleccion),
                len(df),
                _conteo(df["Total_Actividades"]),
                _total(df["Ponderacion_Total"]),
                _promedio(df["Total_Actividades"]),
                _promedio(df["Ponderacion_Total"]),
                int((df["Total_Actividades"] == 0).sum()),
                datos.omitidas,
                ", ".join(ACTIVIDADES_OMITIDAS),
                len(errores),
            ],
        }).to_excel(writer, sheet_name="Resumen", index=False)

        df_periodos.to_excel(writer, sheet_name="Comparativa_Periodos", index=False)

        # Una hoja por período solo tiene sentido si hay más de uno; con uno
        # solo sería una copia exacta de Detalle_Cursos.
        if len(seleccion) > 1:
            for sel, _ in seleccion:
                df_p = df[df["Periodo_ID"] == sel.term_id]
                if not df_p.empty:
                    df_p.to_excel(writer, sheet_name=_nombre_hoja(f"P_{sel.etiqueta}"),
                                  index=False)

        top = ["Periodo", "Curso_Nombre", "Total_Actividades", "Ponderacion_Total"]
        _mayores(df, 20, "Total_Actividades", top).to_excel(
            writer, sheet_name="Top_20_Actividades", index=False)
        _mayores(df, 20, "Ponderacion_Total", top).to_excel(
            writer, sheet_name="Top_20_Ponderacion", index=False)

        # Ojo al leer esta hoja: con el filtro de ACTIVIDADES_OMITIDAS activo,
        # un curso que solo tuviera foros de dudas cae aquí. "Sin actividades"
        # significa "sin actividades que cuenten", no "aula vacía".
        df[df["Total_Actividades"] == 0][
            ["Periodo", "Curso_Nombre", "Curso_SIS_ID", "Estado_Curso"]
        ].to_excel(writer, sheet_name="Cursos_Sin_Actividades", index=False)

        _a_dataframe(errores, COLUMNAS_ERROR).to_excel(
            writer, sheet_name="Errores", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    _imprimir_resumen_ponderaciones(df, df_periodos, errores, datos.omitidas)
    return path


def _comparativa_periodos(df: pd.DataFrame, seleccion: Seleccion,
                           errores: List[dict]) -> pd.DataFrame:
    """Una fila por período: totales y promedios, más cuántos cursos
    quedaron fuera por error.

    Los cursos se cuentan dos veces a propósito: 'Cursos_En_Canvas' es lo que
    devolvió el listado del término y 'Cursos_Procesados' lo que realmente
    entró al informe. Si no coinciden, los promedios están calculados sobre
    una muestra incompleta y hay que mirar la hoja 'Errores'.
    """
    filas = []
    for sel, cursos in seleccion:
        df_p = df[df["Periodo_ID"] == sel.term_id]
        procesados = len(df_p)
        actividades = _conteo(df_p["Total_Actividades"])
        ponderacion = _total(df_p["Ponderacion_Total"])
        filas.append({
            **_campos_periodo(sel),
            "Nombre_Termino":         sel.nombre,
            "Cursos_En_Canvas":       len(cursos),
            "Cursos_Procesados":      procesados,
            "Cursos_Con_Error":       sum(1 for e in errores if e["Periodo_ID"] == sel.term_id),
            "Total_Actividades":      actividades,
            "Total_Ponderacion":      ponderacion,
            "Promedio_Act_Curso":     round(actividades / procesados, 2) if procesados else 0,
            "Promedio_Pond_Curso":    round(ponderacion / procesados, 2) if procesados else 0,
            "Cursos_Sin_Actividades": int((df_p["Total_Actividades"] == 0).sum()),
        })
    return pd.DataFrame(filas)


def _imprimir_resumen_ponderaciones(df: pd.DataFrame, df_periodos: pd.DataFrame,
                                     errores: List[dict], omitidas: int = 0) -> None:
    print(Fore.WHITE + f"   Cursos procesados:      {len(df)}")
    print(Fore.WHITE + f"   Total actividades:      {_conteo(df['Total_Actividades'])}")
    print(Fore.WHITE + f"   Ponderación global:     {_total(df['Ponderacion_Total'])}")
    if omitidas:
        print(Fore.WHITE + f"   Actividades omitidas:   {omitidas}")
    sin = int((df["Total_Actividades"] == 0).sum())
    if sin:
        print(Fore.YELLOW + f"   ⚠️  Cursos sin actividades: {sin}")
    if errores:
        print(Fore.RED + f"   ❌ Cursos con error:       {len(errores)}")

    if len(df_periodos) > 1:
        print(Fore.CYAN + "\n   Comparativa por período:")
        for r in df_periodos.to_dict("records"):
            print(Fore.WHITE + f"     {r['Periodo']:<12} {r['Cursos_Procesados']:>4} cursos · "
                               f"{r['Total_Actividades']:>5} actividades · "
                               f"ponderación {r['Total_Ponderacion']:>6} · "
                               f"{r['Promedio_Act_Curso']} act/curso")


# ── Informe 2: Fechas detalladas (nivel actividad) ────────────────────────────

def _proximas_a_vencer(actividades: List[dict], dias: int = 30) -> List[dict]:
    """Actividades cuyo vencimiento cae entre ahora y los próximos `dias`.

    Las fechas de las filas ya están en hora de Colombia, así que el corte se
    hace contra la misma zona (_ahora_local) y no contra UTC: si no, el
    listado se desplazaba 5 horas y en los bordes entraban o salían
    actividades que no correspondían.

    Dias_Restantes va con un decimal a propósito: en entero, algo que vence
    en 23 horas quedaba en '0' y se leía como ya vencido."""
    ahora = _ahora_local()
    limite = ahora + timedelta(days=dias)

    proximas = []
    for fila in actividades:
        vencimiento = fila["Fecha_Vencimiento"]
        if vencimiento == SIN_FECHA:
            continue
        try:
            dt = datetime.strptime(vencimiento, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if ahora <= dt <= limite:
            proximas.append({
                **fila,
                "Dias_Restantes": round((dt - ahora).total_seconds() / 86400, 1),
            })
    return sorted(proximas, key=lambda x: x["Dias_Restantes"])


def generar_informe_fechas(datos: Recoleccion) -> Path:
    """
    Por cada actividad: unlock_at, due_at, lock_at, ponderación y estado,
    en hora de Colombia, con el día de la semana de apertura (dia_inicio) y
    de vencimiento (dia_fin) al lado de su fecha.
    Hojas: Actividades_Detalladas, Resumen_Por_Cursos, Estadisticas,
           Proximas_30_Dias (si las hay), Sin_Fechas (si las hay), Errores.
    """
    titulo("📅 Generando informe detallado de fechas...")
    seleccion, errores = datos.seleccion, datos.errores

    proximas = _proximas_a_vencer(datos.actividades)
    sin_fechas = [
        r for r in datos.actividades
        if r["Fecha_Inicio"] == SIN_FECHA
        and r["Fecha_Vencimiento"] == SIN_FECHA
        and r["Fecha_Bloqueo"] == SIN_FECHA
    ]

    df_act = datos.df_actividades
    df_res = datos.df_cursos
    path = OUTPUT_DIR / f"informe_actividades_{generate_timestamp()}.xlsx"

    with _excel(path) as writer:
        df_act.to_excel(writer, sheet_name="Actividades_Detalladas", index=False)
        df_res.to_excel(writer, sheet_name="Resumen_Por_Cursos", index=False)

        total_cursos = len(datos.cursos)
        total_act = len(datos.actividades)
        pd.DataFrame({
            "Métrica": [
                "Períodos", "Zona horaria", "Total Cursos", "Total Actividades",
                "Ponderación Global", "Con Fecha Vencimiento",
                "Sin Ninguna Fecha", "Próximas 30 Días",
                "Actividades Omitidas", "Nombres Omitidos",
                "Cursos con Error",
            ],
            "Valor": [
                _etiquetas(seleccion), ZONA_HORARIA, total_cursos, total_act,
                _total(df_res["Ponderacion_Total"]),
                sum(1 for r in datos.actividades if r["Fecha_Vencimiento"] != SIN_FECHA),
                len(sin_fechas),
                len(proximas),
                datos.omitidas,
                ", ".join(ACTIVIDADES_OMITIDAS),
                len(errores),
            ],
        }).to_excel(writer, sheet_name="Estadisticas", index=False)

        _a_dataframe(proximas, COLUMNAS_PROXIMAS).to_excel(
            writer, sheet_name="Proximas_30_Dias", index=False)
        _a_dataframe(sin_fechas, COLUMNAS_ACTIVIDAD).to_excel(
            writer, sheet_name="Sin_Fechas", index=False)
        _a_dataframe(errores, COLUMNAS_ERROR).to_excel(
            writer, sheet_name="Errores", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    print(Fore.WHITE + f"   Total actividades:         {total_act}")
    if datos.omitidas:
        print(Fore.WHITE + f"   Actividades omitidas:      {datos.omitidas}")
    if proximas:
        print(Fore.YELLOW + f"   ⏰ Próximas a vencer (30d): {len(proximas)}")
    if sin_fechas:
        print(Fore.YELLOW + f"   ⚠️  Sin ninguna fecha:        {len(sin_fechas)}")
    if errores:
        print(Fore.RED + f"   ❌ Cursos con error:        {len(errores)}")
    return path


# ── Selección de períodos ─────────────────────────────────────────────────────

def _cargar_cursos(client: CanvasClient,
                    periodos: List[PeriodoSeleccionado]) -> Seleccion:
    """Lista los cursos de cada período. Un período que falle en Canvas se
    reporta y se omite: en un lote de ocho, uno malo no debe tumbar los otros
    siete ni obligar a volver a elegir todo."""
    titulo("📥 Listando cursos en Canvas")
    cargados: Seleccion = []
    for sel in periodos:
        try:
            cursos = _listar_cursos(client, sel.term_id)
        except CanvasAPIError as e:
            print(Fore.RED + f"  ❌ {sel.etiqueta} (término {sel.term_id}): {e}")
            continue
        icono = "✅" if cursos else "⚠️ "
        print(Fore.WHITE + f"  {icono} {sel.etiqueta} (término {sel.term_id}): "
                           f"{len(cursos)} cursos")
        cargados.append((sel, cursos))
    return cargados


def seleccionar_periodos(client: CanvasClient, df_terms: pd.DataFrame) -> Seleccion:
    """Elige nivel de estudio y períodos, y deja sus cursos ya listados.
    Devuelve una selección vacía si el usuario decide salir."""
    while True:
        continuar, nivel = menu_nivel(incluir_todos=True)
        if not continuar:
            return []

        while True:
            opcion = elegir_opcion(
                f"{nivel or 'Todos los niveles'} — ¿qué períodos quieres auditar?", [
                    "Períodos vigentes y futuros (lote)",
                    "Uno o varios períodos por INGRESO",
                    "IDs de término de Canvas (períodos que aún no están en el CSV)",
                    "Volver al nivel de estudio",
                ])
            if opcion == "4":
                break

            if opcion == "1":
                periodos = [PeriodoSeleccionado.desde_periodo(p)
                            for p in pedir_periodos_vigentes(df_terms, nivel)]
            elif opcion == "2":
                periodos = [PeriodoSeleccionado.desde_periodo(p)
                            for p in pedir_periodos(df_terms, nivel)]
            else:
                periodos = [PeriodoSeleccionado.desde_term_id(i, df_terms)
                            for i in pedir_term_ids()]

            if not periodos:
                continue

            seleccion = _cargar_cursos(client, periodos)
            if sum(len(cursos) for _, cursos in seleccion) == 0:
                print(Fore.RED + "\n❌ Ninguno de los períodos elegidos tiene cursos en Canvas. "
                                 "Elige otros.")
                continue
            return seleccion


# ── Menú de informes ──────────────────────────────────────────────────────────

class Sesion:
    """Los períodos elegidos y sus actividades, descargadas bajo demanda.

    La recolección se hace la primera vez que un informe la necesita y se
    guarda: los informes 1 y 2 se generan las veces que haga falta sin
    volver a tocar la API. Cambiar de períodos o pedir 'Refrescar datos'
    la invalida."""

    def __init__(self, client: CanvasClient, seleccion: Seleccion):
        self.client = client
        self.seleccion = seleccion
        self._datos: Optional[Recoleccion] = None

    @property
    def total_cursos(self) -> int:
        return sum(len(cursos) for _, cursos in self.seleccion)

    @property
    def descargado(self) -> bool:
        return self._datos is not None

    def datos(self) -> Recoleccion:
        if self._datos is None:
            self._datos = recolectar_actividades(self.client, self.seleccion)
        return self._datos

    def cambiar_seleccion(self, seleccion: Seleccion) -> None:
        self.seleccion = seleccion
        self._datos = None

    def refrescar(self) -> None:
        self._datos = None


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Auditoría de actividades por período")

    # El CSV de períodos y la sesión HTTP se crean una sola vez y se
    # reutilizan en todos los informes de la corrida.
    try:
        df_terms = cargar_terms()
    except (FileNotFoundError, ValueError) as e:
        print(Fore.RED + f"\n❌ No se pudo leer el archivo de períodos:\n{e}")
        sys.exit(1)

    client = CanvasClient()

    seleccion = seleccionar_periodos(client, df_terms)
    if not seleccion:
        print(Fore.YELLOW + "\n👋 Hasta pronto.")
        return
    sesion = Sesion(client, seleccion)

    while True:
        estado = "en memoria" if sesion.descargado else "sin descargar"
        titulo(f"🧭 Menú — {_etiquetas(sesion.seleccion)} · "
               f"{sesion.total_cursos} cursos · actividades {estado}")
        print(Fore.WHITE + "  1) 📊 Informe de ponderaciones y actividades (nivel curso)")
        print(Fore.WHITE + "  2) 📅 Informe detallado de fechas (nivel actividad)")
        print(Fore.WHITE + "  3) 🔄 Refrescar las actividades desde Canvas")
        print(Fore.WHITE + "  4) 📆 Cambiar períodos")
        print(Fore.WHITE + "  5) 🚪 Salir")

        opcion = input(Fore.YELLOW + "\nElige una opción [1-5]: " + Style.RESET_ALL).strip()

        if opcion == "1":
            _generar(lambda: generar_informe_ponderaciones(sesion.datos()))
        elif opcion == "2":
            _generar(lambda: generar_informe_fechas(sesion.datos()))
        elif opcion == "3":
            sesion.refrescar()
            print(Fore.GREEN + "\n✅ Actividades descartadas: el próximo informe "
                               "las vuelve a descargar de Canvas.")
        elif opcion == "4":
            nueva = seleccionar_periodos(client, df_terms)
            if nueva:
                sesion.cambiar_seleccion(nueva)
        elif opcion == "5":
            print(Fore.YELLOW + "\n👋 Hasta pronto.")
            break
        else:
            print(Fore.RED + "❌ Opción inválida, elige entre 1 y 5.")


def _generar(accion: Callable[[], object]) -> None:
    """Ejecuta un informe sin que un fallo se lleve por delante la sesión.

    Los cursos ya vienen aislados uno a uno (ver _recorrer_cursos); esto
    atrapa lo que pase fuera de ese recorrido — Excel bloqueado por tener el
    archivo abierto, disco lleno, un error al escribir las hojas. Sin esto,
    cualquiera de esos casos obliga a volver a elegir los períodos y a
    listar sus cursos de nuevo.

    Un Ctrl+C también vuelve al menú en vez de terminar el script: cancelar
    una descarga larga es una decisión normal, no un motivo para perder los
    períodos ya elegidos. Como KeyboardInterrupt es BaseException, hay que
    nombrarlo aparte — 'except Exception' no lo ve.
    """
    try:
        accion()
    except KeyboardInterrupt:
        # No queda nada a medias: la recolección solo se guarda en la sesión
        # si termina entera, y _excel() borra el .xlsx parcial.
        print(Fore.YELLOW + "\n\n⏹️  Cancelado. No se generó el informe; vuelves al menú.")
    except CanvasAPIError as e:
        print(Fore.RED + f"\n❌ La API de Canvas falló y el informe no se generó: {e}")
    except PermissionError as e:
        print(Fore.RED + f"\n❌ No se pudo escribir el Excel: {e}")
        print(Fore.WHITE + "   ¿Tienes el archivo abierto? Ciérralo y vuelve a intentar.")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado generando el informe: "
                         f"{type(e).__name__}: {e}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

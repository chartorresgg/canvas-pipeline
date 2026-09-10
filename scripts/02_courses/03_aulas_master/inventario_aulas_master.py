#!/usr/bin/env python3
"""
Inventario y administración de Aulas Máster (cursos semilla / BluePrint).

CASI TODO ES SOLO LECTURA. Las excepciones viven todas en la rama
"Configuración del aula" —publicar/despublicar, el filtro del SpeedGrader y
los anuncios de la portada—, van marcadas como tales en el menú, simulan por
defecto y piden confirmación con el número de aulas delante antes de tocar
nada.

Las Aulas Máster son los cursos plantilla de los que se copian, periodo tras
periodo, los cursos con estudiantes. No se dictan: se administran. Este
script es el censo previo a cualquier revisión de calidad — antes de auditar
actividades, fechas o configuraciones hace falta saber CUÁLES son las aulas
y cuáles no lo son aunque vivan en el mismo sitio.

DÓNDE VIVEN
-----------
En dos PERIODOS de Canvas (enrollment_term_id 105 y 106), no en subcuentas.
Son los IDs de término, los mismos que Canvas usa en
`accounts/1/courses?enrollment_term_id=...`. No están en
data/00_terms/terms_power_bi.csv —ese archivo cataloga los periodos
académicos con estudiantes— así que aquí van como constante
(TERMS_POR_DEFECTO) y se pueden cambiar sin tocar el código con la variable
de entorno AULAS_MASTER_TERM_IDS.

QUÉ ES UN AULA MÁSTER "ACTIVA"
------------------------------
Lo dice el ID SIS, no el estado del curso: un aula máster activa tiene un
sis_course_id con la forma `<CÓDIGO DE MATERIA>-000000`, p. ej.

    TIC-52650-000000     Minería de Datos
    └───┬───┘ └──┬──┘
     materia   sufijo obligatorio

El mismo código de materia identifica después a sus cursos con estudiantes,
que añaden periodo y NRC: `TIC-52650-202680-E1-10639`. El sufijo `-000000`
es justamente lo que distingue a la semilla de sus hijos.

Y el código NO se puede repetir: cada materia tiene una sola semilla. Dos
aulas activas con el mismo código significan que quien copie contenido a los
NRC puede tomar la equivocada, y las dos se ven igual de válidas.

EL NIVEL VA EN DOS SITIOS Y TIENEN QUE COINCIDIR
------------------------------------------------
El dígito que sigue al guion dice el nivel de la materia, y cada nivel tiene
su periodo:

    CSC-42239-000000   4 -> Pregrado   ->  periodo 105
    TIC-52650-000000   5 -> Posgrado   ->  periodo 106

Que las dos cosas concuerden es una regla, no una casualidad: un aula de
posgrado alojada en el periodo de pregrado queda fuera del alcance de todo
proceso que recorra su periodo, y aparecerá en el de la otra. Por eso cada
aula lleva su `nivel` y un `nivel_coherente`, y las que no cuadran salen en
su propia hoja.

OJO con dos "activo" que no son el mismo:

- `clasificacion` — lo de arriba: si el ID SIS cumple la codificación. Es el
  criterio que separa las aulas de todo lo demás que hay en esos periodos.
- `estado` — el workflow_state de Canvas (publicado / sin publicar /
  concluido). Un aula perfectamente codificada puede estar sin publicar.

Van en columnas distintas a propósito: mezclarlos haría que un aula bien
codificada pero despublicada desapareciera del informe sin que nadie lo note.

EL ÁRBOL DEL MENÚ
-----------------
Las funciones se agrupan por lo que contestan, no por el orden en que se
escribieron. El árbol está declarado ENTERO, incluidas las ramas que todavía
no tienen nada colgando (✔ = hecho):

    📚 Catálogo de aulas         ¿qué aulas hay y cuáles cumplen?
       ✔ Inventario completo de los periodos (todos los cursos)
       ✔ Solo las Aulas Máster activas
         Nombres del aula
    ⚙️  Configuración del aula    ¿cómo está montada?
       ✔ Configuraciones del curso
           Informe de configuraciones
         ✔ Publicar / despublicar aulas          ✏️ escribe en Canvas
         ✔ SpeedGrader: filtro por grupo         ✏️ escribe en Canvas
         ✔ Anuncios recientes en la portada      ✏️ escribe en Canvas
       ✔ Herramientas del profesor: Validación de módulo
         ✔ Informe (nombre, grupo, publicación, URL)
         ✔ Renombrar la LTI / renombrar su grupo ✏️ escribe en Canvas
         ✔ Publicar / despublicar la LTI         ✏️ escribe en Canvas
         ✔ Crearla donde falte, o en cursos por ID ✏️ escribe en Canvas
         Permisos
    📦 Contenidos                ¿qué recursos tiene cada aula?
       ✔ Simuladores (LTI PLEXIN)
       ✔ E-Books
         Actividades
         Importación de contenidos
    👥 Usuarios                  ¿quién está dentro del aula?
         Usuarios matriculados
    📣 Comunicación              anuncios y foros
         Anuncios
         Foros
    🔄 Refrescar los cursos desde Canvas

Declararlo entero es lo que fija DÓNDE entra cada función que venga, para que
la próxima no invente una rama ni acabe colgada de la primera que le quedaba
a mano. Lo que falta SE MUESTRA, marcado como pendiente y con la cuenta por
rama ("2 de 3"): el menú es también el mapa de lo previsto, y un mapa que
solo se puede leer abriendo el código no le sirve a quien usa el script.

Los menús son datos —listas de `Opcion` y `Grupo`, ver `recorrer_menu`—, así
que añadir una función es una línea más en la rama que le toca, no otro
`elif` en una cadena que ya no cabe en pantalla.

Todo sale de UNA sola descarga de cursos por corrida (se piden con include[]
para no gastar una petición por curso) y se guarda en data/03_aulas_master/.

LOS SIMULADORES (PLEXIN)
------------------------
El simulador es una LTI llamada PLEXIN que apunta a apiplexin.poligran.edu.co.
Canvas deja huella de ella en sitios distintos y ninguno es "el" sitio, así
que se miran todos —herramienta instalada en el curso, ítems de módulo,
actividades con entrega por LTI y navegación del curso— y el informe dice en
cuál apareció: de eso depende qué hay que arreglar. Buscarla además dentro
del HTML de las páginas es opcional y se pregunta antes, porque Canvas no
devuelve el cuerpo en el listado y cuesta una llamada POR PÁGINA.

"Tenerlo" y "que el estudiante lo vea" van en columnas separadas: un ítem
despublicado, o una pestaña oculta, es un aula que SÍ tiene el simulador y
que NO lo muestra, y son dos arreglos distintos.

LOS E-BOOKS
-----------
No son una LTI: son un botón de HTML pegado dentro del cuerpo de una página,
con un enlace a ebooks.poligran.edu.co. Canvas no indexa eso, así que hay que
leer el HTML — lo mismo que en los simuladores sale carísimo.

Aquí sale barato porque solo viven en DOS páginas: "Inicio" y "Material de
trabajo". Se pide el listado de páginas (una llamada, y ahí vienen los
títulos) y solo se descarga el cuerpo de esas dos: ~3 llamadas por aula en
vez de ~26. Los títulos se comparan normalizados (sin tildes, sin la
numeración de delante) porque el mismo nombre aparece escrito de varias
formas, y el slug de la URL sirve de respaldo.

Un aula donde esas páginas no existan sale con
'paginas_esperadas_ausentes': ahí un "No tiene E-Book" no es concluyente y
no debe leerse como tal.

Requisitos:
- pip install requests pandas openpyxl colorama
- Variable de entorno ACCESS_TOKEN configurada
"""

import os
import re
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple, Union

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit import CanvasAPIError, CanvasClient, config
from canvas_toolkit.asignaturas import PATRON_SIS_CURSO
from canvas_toolkit.cli import (
    a_fecha_local, confirmar, contar as _n, elegir_opcion,
    listar_cursos_por_termino, pedir_cursos_por_id, preguntar_modo, titulo,
)
from canvas_toolkit.io_utils import generate_timestamp, get_output_dir

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
OUTPUT_DIR = get_output_dir(__file__)

# Los periodos de Canvas donde viven las aulas máster. Son IDs de término,
# no subcuentas. Se pueden cambiar con AULAS_MASTER_TERM_IDS ("105,106") sin
# tocar el código: si mañana se abre un tercer periodo semilla, el script no
# tiene que volver a editarse ni desplegarse.
TERMS_POR_DEFECTO = (105, 106)

# Lo que se pide de más en la misma llamada que lista los cursos. Sin esto,
# saber cuántos estudiantes o qué docentes tiene cada aula costaría una
# petición por curso, y son cientos.
INCLUDES = ("term", "total_students", "teachers", "account_name", "concluded")

# El ID SIS de un aula máster: código de materia + el sufijo obligatorio.
# El código se deja variable (`[A-Za-z]+-\d+`) y no clavado a 16 caracteres:
# la longitud del prefijo de programa cambia entre facultades, y atarse al
# total dejaría fuera aulas correctas. Mismo criterio que
# canvas_toolkit.asignaturas.PATRON_CODIGO.
SUFIJO_MASTER = "-000000"
PATRON_AULA_MASTER = re.compile(r"^(?P<codigo>[A-Za-z]+-\d+)-000000$")

# El dígito que sigue al guion del código clasifica la materia, y cada nivel
# tiene su periodo. Se mapean por separado para poder CONTRASTARLOS: es la
# discrepancia entre los dos lo que señala un aula mal ubicada.
NIVEL_POR_DIGITO = {"4": "Pregrado", "5": "Posgrado"}
NIVEL_POR_PERIODO = {"105": "Pregrado", "106": "Posgrado"}

PATRON_DIGITO_NIVEL = re.compile(r"^[A-Za-z]+-(\d)")

CLASIF_ACTIVA = "Aula máster activa"
CLASIF_SIN_SIS = "Sin ID SIS"
CLASIF_SUFIJO_IRREGULAR = "Termina en -000000, código irregular"
CLASIF_CURSO_NRC = "Curso con NRC (no es aula máster)"
CLASIF_OTRO = "ID SIS con otro formato"

# El orden en que se cuentan en el resumen; también el orden en que se leen.
CLASIFICACIONES = (CLASIF_ACTIVA, CLASIF_SUFIJO_IRREGULAR, CLASIF_CURSO_NRC,
                   CLASIF_SIN_SIS, CLASIF_OTRO)

ESTADOS = {
    "available": "Publicado",
    "unpublished": "Sin publicar",
    "completed": "Concluido",
    "claimed": "En preparación",
    "created": "Creado",
    "deleted": "Eliminado",
}

COLUMNAS = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia",
    "nivel", "nivel_coherente", "clasificacion", "es_aula_master",
    "nombre_curso", "codigo_curso", "estado", "blueprint", "estudiantes",
    "docentes", "subcuenta", "creado", "inicio", "fin", "url",
]

COLUMNAS_DUPLICADOS = ["codigo_materia", "cursos", "periodos", "sis_ids", "urls"]


# ── Clasificación por ID SIS ─────────────────────────────────────────────

def clasificar(sis_id: Optional[str]) -> Tuple[str, str]:
    """(clasificación, código de materia) de un curso según su ID SIS.

    El código sale vacío cuando no se puede leer con confianza: de un ID SIS
    con formato desconocido se puede adivinar un prefijo, pero un código
    adivinado se emparejaría después con cursos que no son suyos.
    """
    sis_id = str(sis_id or "").strip()
    if not sis_id:
        return CLASIF_SIN_SIS, ""

    aula = PATRON_AULA_MASTER.match(sis_id)
    if aula:
        return CLASIF_ACTIVA, aula.group("codigo").upper()

    # Termina bien pero el código no cumple: un dedazo en el ID SIS
    # ("TIC52650-000000") deja el aula fuera de todos los procesos que la
    # buscan por código, así que se reporta aparte y no como "otro formato".
    if sis_id.endswith(SUFIJO_MASTER):
        return CLASIF_SUFIJO_IRREGULAR, ""

    curso = PATRON_SIS_CURSO.match(sis_id)
    if curso:
        return CLASIF_CURSO_NRC, curso.group("codigo").upper()

    return CLASIF_OTRO, ""


def nivel_de(codigo: Optional[str]) -> str:
    """Pregrado / Posgrado según el dígito que sigue al guion del código.

    Vacío cuando el código no permite decidirlo: en los datos reales hay
    aulas como `MV-2324-000000`, que no es ni lo uno ni lo otro. Un nivel
    adivinado sería peor que ninguno — la comprobación de coherencia lo daría
    por bueno y el aula mal ubicada dejaría de aparecer.
    """
    coincidencia = PATRON_DIGITO_NIVEL.match(str(codigo or "").strip())
    return NIVEL_POR_DIGITO.get(coincidencia.group(1), "") if coincidencia else ""


def coherencia_nivel(nivel: str, term_id: str) -> str:
    """'Sí'/'No' según el nivel del código concuerde con el periodo que lo aloja.

    Vacío cuando no hay con qué comparar (código sin nivel legible, o un
    periodo que no está en NIVEL_POR_PERIODO porque se pasó por
    AULAS_MASTER_TERM_IDS): lo que no se pudo evaluar no se marca como
    incumplimiento.
    """
    esperado = NIVEL_POR_PERIODO.get(str(term_id))
    if not esperado or not nivel:
        return ""
    return "Sí" if nivel == esperado else "No"


# ── Descarga ─────────────────────────────────────────────────────────────

def terms_configurados() -> List[str]:
    """Los IDs de término a inventariar, del entorno o los de por defecto."""
    crudo = os.getenv("AULAS_MASTER_TERM_IDS", "")
    ids = [t.strip() for t in crudo.replace(";", ",").split(",") if t.strip()]
    return ids or [str(t) for t in TERMS_POR_DEFECTO]


def _host_canvas() -> str:
    """La URL de la instancia sin /api/v1/, para los enlaces del informe."""
    base = str(config.CANVAS_API_URL or "").rstrip("/")
    sufijo = "/api/v1"
    return base[: -len(sufijo)] if base.endswith(sufijo) else base


def _fecha(iso: Optional[str]) -> str:
    """Timestamp de Canvas (UTC) -> 'YYYY-MM-DD HH:MM' en hora de Colombia."""
    try:
        fecha = a_fecha_local(iso)
    except (ValueError, TypeError):
        return str(iso or "")
    return fecha.strftime("%Y-%m-%d %H:%M") if fecha else ""


def _booleano(valor: Any) -> str:
    """'Sí'/'No', o vacío si Canvas no devolvió el campo.

    El vacío no es cosmético: `blueprint` no viene en todas las respuestas, y
    mostrar "No" cuando en realidad no se sabe convertiría un dato ausente en
    una afirmación falsa.
    """
    if valor is None:
        return ""
    return "Sí" if valor else "No"


def _docentes(curso: dict) -> str:
    """Los docentes que trae el include, en una celda."""
    nombres = [str(d.get("display_name") or d.get("name") or "").strip()
               for d in (curso.get("teachers") or [])]
    return "; ".join(n for n in nombres if n)


def fila_de_curso(curso: dict, term_id: str, periodo: str) -> dict:
    """Un curso de Canvas como fila del informe, ya clasificado."""
    clasificacion, codigo = clasificar(curso.get("sis_course_id"))
    estado_crudo = str(curso.get("workflow_state") or "").strip()
    nivel = nivel_de(codigo)
    return {
        "periodo_id": term_id,
        "periodo": periodo,
        "curso_id": curso.get("id"),
        "sis_id": str(curso.get("sis_course_id") or "").strip(),
        "codigo_materia": codigo,
        "nivel": nivel,
        "nivel_coherente": coherencia_nivel(nivel, term_id),
        "clasificacion": clasificacion,
        "es_aula_master": "Sí" if clasificacion == CLASIF_ACTIVA else "No",
        "nombre_curso": str(curso.get("name") or "").strip(),
        "codigo_curso": str(curso.get("course_code") or "").strip(),
        "estado": ESTADOS.get(estado_crudo, estado_crudo),
        "blueprint": _booleano(curso.get("blueprint")),
        "estudiantes": curso.get("total_students"),
        "docentes": _docentes(curso),
        "subcuenta": str(curso.get("account_name") or "").strip(),
        "creado": _fecha(curso.get("created_at")),
        "inicio": _fecha(curso.get("start_at")),
        "fin": _fecha(curso.get("end_at")),
        "url": f"{_host_canvas()}/courses/{curso.get('id')}",
    }


def nombre_periodo(client: CanvasClient, term_id: str, cursos: Sequence[dict]) -> str:
    """El nombre del periodo: del include de los cursos, y si el periodo está
    vacío, preguntándoselo a Canvas. Como último recurso, 'term-105'."""
    for curso in cursos:
        nombre = str((curso.get("term") or {}).get("name") or "").strip()
        if nombre:
            return nombre

    termino = client.get(f"accounts/{ACCOUNT_ID}/terms/{term_id}",
                         operation=f"Nombre del periodo {term_id}")
    if isinstance(termino, dict) and termino.get("name"):
        return str(termino["name"]).strip()
    return f"term-{term_id}"


@dataclass
class Inventario:
    """El censo de una corrida: las filas y los periodos de los que salieron."""
    filas: List[dict] = field(default_factory=list)
    periodos: Dict[str, str] = field(default_factory=dict)  # term_id -> nombre

    @property
    def activas(self) -> List[dict]:
        return [f for f in self.filas if f["clasificacion"] == CLASIF_ACTIVA]

    @property
    def en_periodo_equivocado(self) -> List[dict]:
        """Las aulas máster activas cuyo nivel no concuerda con su periodo.

        Se acota a las activas a propósito. La regla del nivel es una regla
        SOBRE las aulas máster: que un curso con NRC esté alojado en un
        periodo semilla ya es un defecto distinto, y lo reporta
        `clasificacion`. Mezclarlos llenaría la hoja de filas que se arreglan
        de otra manera.

        Y solo las que se pudieron evaluar: `nivel_coherente` vacío significa
        "no había con qué comparar", que no es lo mismo que "no cumple".
        """
        return [f for f in self.activas if f["nivel_coherente"] == "No"]

    def por_clasificacion(self, filas: Optional[Sequence[dict]] = None) -> Dict[str, int]:
        filas = self.filas if filas is None else filas
        conteo = {c: 0 for c in CLASIFICACIONES}
        for fila in filas:
            conteo[fila["clasificacion"]] = conteo.get(fila["clasificacion"], 0) + 1
        return conteo


def descargar(client: CanvasClient, term_ids: Sequence[str]) -> Inventario:
    """Los cursos de cada periodo, clasificados. Una llamada paginada por periodo."""
    inventario = Inventario()
    for term_id in term_ids:
        print(Fore.WHITE + f"\n📥 Periodo {term_id}: listando cursos…")
        cursos = listar_cursos_por_termino(client, term_id, ACCOUNT_ID, include=INCLUDES)
        periodo = nombre_periodo(client, term_id, cursos)
        inventario.periodos[str(term_id)] = periodo

        filas = [fila_de_curso(c, str(term_id), periodo) for c in cursos]
        inventario.filas.extend(filas)

        activas = sum(1 for f in filas if f["clasificacion"] == CLASIF_ACTIVA)
        print(Fore.GREEN + f"   ✅ {periodo} — {_n(len(filas), 'curso')}, "
                           f"{_n(activas, 'aula máster activa', 'aulas máster activas')}")
    return inventario


# ── Escritura de los informes ────────────────────────────────────────────

@contextmanager
def _excel(path: Path):
    """ExcelWriter que nunca deja un informe a medias en la carpeta.

    openpyxl guarda lo escrito al cerrar el writer, así que un Ctrl+C a mitad
    de las hojas dejaba un .xlsx con solo algunas y con pinta de completo. Se
    escribe en un temporal y se renombra cuando están todas.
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


def _a_dataframe(filas: Sequence[dict], columnas: Sequence[str]) -> pd.DataFrame:
    """DataFrame que conserva sus columnas aunque no haya ni una fila.

    Con una lista vacía pandas devuelve un DataFrame sin columnas y cualquier
    df["columna"] posterior revienta con KeyError. Pasa cuando un periodo no
    tiene aulas activas.
    """
    return (pd.DataFrame(list(filas))[list(columnas)] if filas
            else pd.DataFrame(columns=list(columnas)))


def _hoja(writer, nombre: str, filas: Sequence[dict],
          columnas: Sequence[str]) -> None:
    """Escribe una hoja SIEMPRE, vacía con encabezados si no hay filas.

    Que una hoja desaparezca en las corridas sin datos rompe cualquier consumo
    automático del Excel, y justo la hoja vacía es la que informa de que no
    hubo hallazgos — no la ausencia de la hoja."""
    _a_dataframe(filas, columnas).to_excel(writer, sheet_name=nombre, index=False)


def duplicados_por_codigo(activas: Sequence[dict]) -> List[dict]:
    """Códigos de materia con más de un aula máster activa.

    Cada materia debería tener UNA semilla. Dos aulas con el mismo código
    —una por periodo, o dos en el mismo— significa que quien copie contenido
    a los NRC puede tomar la equivocada, y las dos se ven igual de válidas.
    """
    por_codigo: Dict[str, List[dict]] = {}
    for fila in activas:
        por_codigo.setdefault(fila["codigo_materia"], []).append(fila)

    duplicados = []
    for codigo, filas in sorted(por_codigo.items()):
        if len(filas) < 2:
            continue
        duplicados.append({
            "codigo_materia": codigo,
            "cursos": len(filas),
            "periodos": "; ".join(sorted({f["periodo_id"] for f in filas})),
            "sis_ids": "; ".join(f["sis_id"] for f in filas),
            "urls": "; ".join(f["url"] for f in filas),
        })
    return duplicados


def _resumen_inventario(inventario: Inventario) -> List[dict]:
    """Una fila por periodo con el conteo de cada clasificación, más el total."""
    def _fila(clave, etiqueta, del_periodo, nivel_esperado):
        return {"periodo_id": clave, "periodo": etiqueta,
                "nivel_esperado": nivel_esperado,
                "total_cursos": len(del_periodo),
                **inventario.por_clasificacion(del_periodo),
                # Solo las activas, para que el número cuadre con las filas de
                # la hoja 'Periodo_Equivocado' (ver Inventario.en_periodo_equivocado).
                "en_periodo_equivocado": sum(
                    1 for f in del_periodo
                    if f["clasificacion"] == CLASIF_ACTIVA and f["nivel_coherente"] == "No")}

    filas = [_fila(term_id, periodo,
                   [f for f in inventario.filas if f["periodo_id"] == term_id],
                   NIVEL_POR_PERIODO.get(str(term_id), ""))
             for term_id, periodo in inventario.periodos.items()]

    filas.append(_fila("TOTAL", "", inventario.filas, ""))
    return filas


def generar_inventario_completo(inventario: Inventario) -> Path:
    """Informe 1: todos los cursos alojados en los periodos, clasificados."""
    activas = inventario.activas
    inactivas = [f for f in inventario.filas if f["clasificacion"] != CLASIF_ACTIVA]
    resumen = _resumen_inventario(inventario)
    columnas_resumen = ["periodo_id", "periodo", "nivel_esperado", "total_cursos",
                        *CLASIFICACIONES, "en_periodo_equivocado"]

    path = OUTPUT_DIR / f"inventario_aulas_master_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, columnas_resumen)
        _hoja(writer, "Todos_los_cursos", inventario.filas, COLUMNAS)
        _hoja(writer, "Aulas_Master_Activas", activas, COLUMNAS)
        _hoja(writer, "No_Son_Aulas_Master", inactivas, COLUMNAS)
        _hoja(writer, "Codigos_Duplicados", duplicados_por_codigo(activas),
              COLUMNAS_DUPLICADOS)
        _hoja(writer, "Periodo_Equivocado", inventario.en_periodo_equivocado, COLUMNAS)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(inventario.filas), 'curso')} en total · "
                       f"{_n(len(activas), 'aula máster activa', 'aulas máster activas')} · "
                       f"{_n(len(inactivas), 'curso', 'cursos')} que no lo son")
    _avisar_hallazgos(inventario)
    return path


def _avisar_hallazgos(inventario: Inventario) -> None:
    """Los incumplimientos, en la consola y no solo enterrados en una hoja.

    Son las dos reglas duras del catálogo —un código, una semilla; cada nivel
    en su periodo—, y si solo salieran dentro del Excel nadie las vería hasta
    abrirlo y buscar la hoja correcta.
    """
    duplicados = duplicados_por_codigo(inventario.activas)
    if duplicados:
        print(Fore.RED + f"   ⚠️  {_n(len(duplicados), 'código de materia repetido', 'códigos de materia repetidos')}"
                         f" (hoja 'Codigos_Duplicados'): cada materia debe tener UNA sola aula")
    mal_ubicadas = inventario.en_periodo_equivocado
    if mal_ubicadas:
        print(Fore.RED + f"   ⚠️  {_n(len(mal_ubicadas), 'aula', 'aulas')} en el periodo equivocado"
                         f" (hoja 'Periodo_Equivocado'): el nivel del código no concuerda con el periodo")
    if not duplicados and not mal_ubicadas:
        print(Fore.GREEN + "   ✔️  Sin códigos repetidos ni aulas en el periodo equivocado.")


def generar_informe_activas(inventario: Inventario) -> Path:
    """Informe 2: solo las aulas máster que cumplen la codificación."""
    activas = inventario.activas

    def _fila(clave, etiqueta, del_periodo, nivel_esperado):
        return {
            "periodo_id": clave,
            "periodo": etiqueta,
            "nivel_esperado": nivel_esperado,
            "aulas_master_activas": len(del_periodo),
            "publicadas": sum(1 for f in del_periodo if f["estado"] == "Publicado"),
            "sin_publicar": sum(1 for f in del_periodo if f["estado"] == "Sin publicar"),
            "otros_estados": sum(1 for f in del_periodo
                                 if f["estado"] not in ("Publicado", "Sin publicar")),
            "codigos_distintos": len({f["codigo_materia"] for f in del_periodo}),
            "en_periodo_equivocado": sum(1 for f in del_periodo
                                         if f["nivel_coherente"] == "No"),
        }

    resumen = [_fila(term_id, periodo,
                     [f for f in activas if f["periodo_id"] == term_id],
                     NIVEL_POR_PERIODO.get(str(term_id), ""))
               for term_id, periodo in inventario.periodos.items()]
    resumen.append(_fila("TOTAL", "", activas, ""))

    columnas_resumen = ["periodo_id", "periodo", "nivel_esperado",
                        "aulas_master_activas", "publicadas", "sin_publicar",
                        "otros_estados", "codigos_distintos", "en_periodo_equivocado"]

    ordenadas = sorted(activas, key=lambda f: (f["codigo_materia"], f["periodo_id"]))

    path = OUTPUT_DIR / f"aulas_master_activas_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, columnas_resumen)
        _hoja(writer, "Aulas_Master_Activas", ordenadas, COLUMNAS)
        _hoja(writer, "Codigos_Duplicados", duplicados_por_codigo(activas),
              COLUMNAS_DUPLICADOS)
        _hoja(writer, "Periodo_Equivocado", inventario.en_periodo_equivocado, COLUMNAS)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(activas), 'aula máster activa', 'aulas máster activas')} "
                       f"en {_n(len(inventario.periodos), 'periodo')}")
    _avisar_hallazgos(inventario)
    return path


# ── Inventario de contenidos: Simuladores (LTI PLEXIN) ───────────────────
#
# El simulador se instala como una LTI llamada PLEXIN que apunta a
# apiplexin.poligran.edu.co. En Canvas eso deja huella en sitios distintos, y
# ninguno es "el" sitio: la herramienta puede estar instalada en el curso, y
# además colocada como ítem de módulo, como actividad, en la navegación, o
# embebida a mano en el HTML de una página. Se miran todos y se reporta dónde
# apareció cada uno, porque de eso depende qué hay que arreglar.

DOMINIO_PLEXIN = "apiplexin.poligran.edu.co"
NOMBRE_PLEXIN = "plexin"

# Se compara por DOMINIO y no por la URL completa
# (…/ApiPlexin/Auth/AuthorizationCanvas): la ruta cambia entre instalaciones y
# atarse a ella daría "no lo tiene" en aulas que sí lo tienen. Las URLs
# encontradas se reportan tal cual, para poder confirmar cuál se usa de verdad.

TIPO_HERRAMIENTA = "Herramienta instalada"
TIPO_ITEM_MODULO = "Ítem de módulo"
TIPO_ACTIVIDAD = "Actividad"
TIPO_NAVEGACION = "Navegación del curso"
TIPO_PAGINA = "HTML de una página"

COLUMNAS_SIMULADORES = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "estado", "tiene_simulador", "visible_estudiantes",
    "donde_aparece", "herramienta_instalada", "items_modulo", "items_publicados",
    "actividades", "actividades_publicadas", "en_navegacion", "paginas_html",
    "urls_detectadas", "revision_incompleta", "url",
]

COLUMNAS_HALLAZGOS = [
    "sis_id", "codigo_materia", "curso_id", "nombre_curso", "tipo", "titulo",
    "publicado", "donde", "url_lti", "url",
]

COLUMNAS_ERRORES = ["sis_id", "curso_id", "nombre_curso", "error"]

# Timeout más largo que el del cliente por defecto (10s): este barrido pide
# módulos, actividades y a veces decenas de páginas por curso, y son los
# listados grandes los que vencen. Cada vencimiento cuesta cinco reintentos
# con backoff, así que salir barato aquí sale caro en total.
TIMEOUT_HTTP = 30

HILOS_POR_DEFECTO = 6


def _hilos() -> int:
    """Cursos en paralelo. Se comparte CANVAS_HILOS con el informe de
    actividades: la cuota de la API es única para el token, así que el número
    que funciona allí funciona aquí."""
    try:
        valor = int(os.getenv("CANVAS_HILOS", HILOS_POR_DEFECTO))
    except ValueError:
        return HILOS_POR_DEFECTO
    return max(1, valor)


def es_plexin(*textos: Any) -> bool:
    """True si alguno de los textos delata a PLEXIN, por nombre o por dominio.

    Basta con que uno acierte: el nombre pilla la herramienta y el ítem que
    alguien tituló "PLEXIN", y el dominio pilla la URL aunque le hayan puesto
    otro nombre visible ("Simulador", "Laboratorio virtual").
    """
    for texto in textos:
        minusculas = str(texto or "").lower()
        if DOMINIO_PLEXIN in minusculas or NOMBRE_PLEXIN in minusculas:
            return True
    return False


@dataclass(frozen=True)
class Hallazgo:
    """Un sitio concreto de un curso donde aparece PLEXIN."""
    tipo: str
    titulo: str = ""
    url_lti: str = ""
    # "Sí"/"No" donde Canvas tiene ese concepto; vacío donde no aplica (una
    # herramienta instalada no se publica, se coloca).
    publicado: str = ""
    donde: str = ""


@dataclass
class RevisionCurso:
    """Lo encontrado en un curso y lo que no se pudo mirar.

    Los avisos importan tanto como los hallazgos: sin ellos, un curso donde
    la API negó el permiso para leer los módulos se leería como "no tiene
    simulador", que es exactamente la conclusión contraria a la verdad.
    """
    aula: dict
    hallazgos: List[Hallazgo] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)
    # Qué se miró, qué se esperaba encontrar y no estaba, y hasta dónde se
    # llegó a mirar. Lo usa el inventario de E-Books, donde el "No" solo vale
    # si las páginas donde debía estar el recurso existen de verdad, y donde
    # una misma corrida puede revisar unas aulas a fondo y otras no.
    revisadas: List[str] = field(default_factory=list)
    ausentes: List[str] = field(default_factory=list)
    alcance: str = ""

    def de_tipo(self, tipo: str) -> List[Hallazgo]:
        return [h for h in self.hallazgos if h.tipo == tipo]


def _sondear(revision: RevisionCurso, descripcion: str,
             sonda: Callable[[], List[Hallazgo]]) -> None:
    """Ejecuta una sonda y guarda lo que encuentre, aislando sus fallos.

    Cada sitio donde se busca va por separado a propósito: que `tabs` devuelva
    403 en un curso no debe borrar lo que sí se encontró en sus módulos. El
    fallo queda anotado en `avisos` y acaba en la columna
    'revision_incompleta', para que un "No" por falta de permisos nunca se
    confunda con un "No" de verdad.
    """
    try:
        revision.hallazgos.extend(sonda())
    except CanvasAPIError as e:
        revision.avisos.append(f"{descripcion}: {e.status_code or 'sin respuesta'}")
    except Exception as e:  # noqa: BLE001 — una sonda rota no invalida el resto
        revision.avisos.append(f"{descripcion}: {type(e).__name__}")


def _buscar_en_herramientas(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La LTI instalada EN el curso.

    No se pide `include_parents`: una herramienta instalada en la cuenta sale
    en los mil doscientos cursos y no distinguiría nada. Lo que interesa aquí
    es la instalación propia del aula.
    """
    herramientas = client.paginate(
        f"courses/{course_id}/external_tools", params={"per_page": 100},
        operation=f"Herramientas del curso {course_id}")
    return [Hallazgo(tipo=TIPO_HERRAMIENTA,
                     titulo=str(h.get("name") or "").strip(),
                     url_lti=str(h.get("url") or h.get("domain") or "").strip())
            for h in herramientas
            if es_plexin(h.get("name"), h.get("url"), h.get("domain"))]


def _items_de_modulos(client: CanvasClient, course_id: Any) -> Iterator[Tuple[dict, dict]]:
    """(módulo, ítem) de todos los módulos del curso.

    Canvas omite la clave 'items' cuando el módulo tiene demasiados; en ese
    caso hay que pedirlos aparte o se perderían justo los módulos más
    cargados, que son los que más probabilidades tienen de traer el simulador.
    """
    modulos = client.paginate(f"courses/{course_id}/modules",
                              params={"include[]": ["items"], "per_page": 100},
                              operation=f"Módulos del curso {course_id}")
    for modulo in modulos:
        items = modulo.get("items")
        if items is None and modulo.get("items_count"):
            items = client.paginate(
                f"courses/{course_id}/modules/{modulo['id']}/items",
                params={"per_page": 100},
                operation=f"Ítems del módulo {modulo['id']}")
        for item in items or []:
            yield modulo, item


def _buscar_en_modulos(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """Los ítems de módulo que lanzan la LTI. Aquí es donde vive el
    publicado/despublicado que se ve en la interfaz."""
    hallazgos = []
    for modulo, item in _items_de_modulos(client, course_id):
        if str(item.get("type") or "") != "ExternalTool":
            continue
        if not es_plexin(item.get("title"), item.get("external_url")):
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_ITEM_MODULO,
            titulo=str(item.get("title") or "").strip(),
            url_lti=str(item.get("external_url") or "").strip(),
            publicado=_booleano(item.get("published")),
            donde=str(modulo.get("name") or "").strip()))
    return hallazgos


def _buscar_en_actividades(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """Las actividades cuya entrega es la propia LTI (submission_types
    external_tool)."""
    actividades = client.paginate(
        f"courses/{course_id}/assignments", params={"per_page": 100},
        operation=f"Actividades del curso {course_id}")
    hallazgos = []
    for actividad in actividades:
        if "external_tool" not in (actividad.get("submission_types") or []):
            continue
        url_lti = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "").strip()
        if not es_plexin(actividad.get("name"), url_lti):
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_ACTIVIDAD,
            titulo=str(actividad.get("name") or "").strip(),
            url_lti=url_lti,
            publicado=_booleano(actividad.get("published"))))
    return hallazgos


def _buscar_en_navegacion(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La pestaña de la navegación del curso.

    Aquí "publicado" es `hidden`: una pestaña oculta existe pero el estudiante
    no la ve, que es el mismo efecto práctico que despublicarla.
    """
    tabs = client.get(f"courses/{course_id}/tabs",
                      operation=f"Navegación del curso {course_id}") or []
    return [Hallazgo(tipo=TIPO_NAVEGACION,
                     titulo=str(tab.get("label") or "").strip(),
                     url_lti=str(tab.get("url") or tab.get("html_url") or "").strip(),
                     publicado="No" if tab.get("hidden") else "Sí")
            for tab in tabs
            if es_plexin(tab.get("label"), tab.get("url"))]


def _buscar_en_paginas(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La URL embebida a mano en el HTML de una página.

    Es la sonda CARA: el listado de páginas no devuelve el cuerpo, así que hay
    que pedir cada página por separado — una llamada por página, decenas por
    curso. Por eso es opcional y no entra en el barrido normal.
    """
    paginas = client.paginate(f"courses/{course_id}/pages", params={"per_page": 100},
                              operation=f"Páginas del curso {course_id}")
    hallazgos = []
    for pagina in paginas:
        url_pagina = str(pagina.get("url") or "").strip()
        if not url_pagina:
            continue
        detalle = client.get(f"courses/{course_id}/pages/{url_pagina}",
                             operation=f"Página {url_pagina} del curso {course_id}")
        if not isinstance(detalle, dict):
            continue
        # Solo el dominio: en el cuerpo de una página, la palabra "plexin"
        # suelta puede ser texto que alguien escribió, no un simulador.
        if DOMINIO_PLEXIN not in str(detalle.get("body") or "").lower():
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_PAGINA,
            titulo=str(detalle.get("title") or url_pagina).strip(),
            url_lti=DOMINIO_PLEXIN,
            publicado=_booleano(detalle.get("published")),
            donde=url_pagina))
    return hallazgos


def revisar_simulador(client: CanvasClient, aula: dict,
                      revisar_paginas: bool = False) -> RevisionCurso:
    """Busca PLEXIN en un aula, sitio por sitio."""
    revision = RevisionCurso(aula=aula)
    course_id = aula["curso_id"]

    _sondear(revision, "herramientas", lambda: _buscar_en_herramientas(client, course_id))
    _sondear(revision, "módulos", lambda: _buscar_en_modulos(client, course_id))
    _sondear(revision, "actividades", lambda: _buscar_en_actividades(client, course_id))
    _sondear(revision, "navegación", lambda: _buscar_en_navegacion(client, course_id))
    if revisar_paginas:
        _sondear(revision, "páginas", lambda: _buscar_en_paginas(client, course_id))

    return revision


def _fila_simulador(revision: RevisionCurso, revisadas_paginas: bool) -> dict:
    """La revisión de un aula como fila del informe."""
    aula = revision.aula
    items = revision.de_tipo(TIPO_ITEM_MODULO)
    actividades = revision.de_tipo(TIPO_ACTIVIDAD)
    navegacion = revision.de_tipo(TIPO_NAVEGACION)
    paginas = revision.de_tipo(TIPO_PAGINA)
    herramientas = revision.de_tipo(TIPO_HERRAMIENTA)

    publicados = [h for h in items + actividades + paginas if h.publicado == "Sí"]
    nav_visible = any(h.publicado == "Sí" for h in navegacion)

    urls = sorted({h.url_lti for h in revision.hallazgos if h.url_lti})
    donde = sorted({h.tipo for h in revision.hallazgos})

    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "estado": aula["estado"],
        "tiene_simulador": "Sí" if revision.hallazgos else "No",
        # Tenerlo y que el estudiante lo vea no es lo mismo: un ítem
        # despublicado cuenta como "lo tiene" y como "no lo ve".
        "visible_estudiantes": "Sí" if (publicados or nav_visible) else "No",
        "donde_aparece": "; ".join(donde),
        "herramienta_instalada": "Sí" if herramientas else "No",
        "items_modulo": len(items),
        "items_publicados": sum(1 for h in items if h.publicado == "Sí"),
        "actividades": len(actividades),
        "actividades_publicadas": sum(1 for h in actividades if h.publicado == "Sí"),
        "en_navegacion": "" if not navegacion else ("Visible" if nav_visible else "Oculta"),
        "paginas_html": len(paginas) if revisadas_paginas else "",
        "urls_detectadas": "; ".join(urls),
        "revision_incompleta": "; ".join(revision.avisos),
        "url": aula["url"],
    }


def _revisar_en_paralelo(revisar: Callable[[dict], Any], aulas: Sequence[dict],
                         descripcion: str = "  Revisando aulas"
                         ) -> Tuple[List[Any], List[dict]]:
    """Aplica `revisar(aula)` a cada aula en paralelo, aislando sus fallos.

    Un aula que reviente entera se anota en la hoja 'Errores' y el recorrido
    sigue: perder cientos de aulas ya procesadas porque la mil doscientos uno
    falló no tiene arreglo salvo volver a empezar.

    `revisar` recibe solo el aula y DEVUELVE lo que produjo; no acumula nada
    por su cuenta. Es lo que hace segura la concurrencia —ningún hilo toca
    estructuras compartidas— y lo que permite usar esto tanto para los
    inventarios (que devuelven RevisionCurso) como para las acciones que
    escriben en Canvas (que devuelven la fila de su resultado).
    """
    revisiones: Dict[int, Any] = {}
    errores: List[dict] = []

    barra = tqdm(total=len(aulas), desc=descripcion, unit="aula",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}")
    with ThreadPoolExecutor(max_workers=_hilos()) as pool:
        futuros = {pool.submit(revisar, aula): i for i, aula in enumerate(aulas)}
        try:
            for futuro in as_completed(futuros):
                indice = futuros[futuro]
                try:
                    revisiones[indice] = futuro.result()
                except Exception as e:  # noqa: BLE001
                    aula = aulas[indice]
                    errores.append({"sis_id": aula["sis_id"], "curso_id": aula["curso_id"],
                                    "nombre_curso": aula["nombre_curso"],
                                    "error": f"{type(e).__name__}: {e}"})
                barra.update(1)
        except KeyboardInterrupt:
            # Sin cancelar la cola, salir del `with` esperaría a que corran
            # TODAS las aulas encoladas: un Ctrl+C sobre 1200 tardaría minutos
            # en surtir efecto.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            barra.close()

    return [revisiones[i] for i in sorted(revisiones)], errores


def generar_informe_simuladores(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Informe de qué Aulas Máster tienen el simulador PLEXIN y dónde."""
    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas que revisar.")
        return None

    titulo(f"🎮 Simuladores (LTI PLEXIN) — {_n(len(aulas), 'aula')} por revisar")
    print(Fore.WHITE + "Se busca la LTI PLEXIN en la herramienta instalada, los ítems de "
                       "módulo,\nlas actividades y la navegación del curso.")

    # El barrido de páginas se pregunta en vez de asumirse: multiplica el
    # costo por diez largo, y la respuesta depende de si ya se sabe que el
    # contenido está embebido a mano o no.
    print(Fore.YELLOW + f"\nOpcionalmente se puede buscar también '{DOMINIO_PLEXIN}' dentro del "
                        "HTML de\ncada página del curso. Canvas no devuelve el cuerpo en el "
                        "listado, así que\ncuesta UNA llamada POR PÁGINA: sobre "
                        f"{len(aulas)} aulas son decenas de miles de\nllamadas y el barrido "
                        "pasa de minutos a horas.")
    revisar_paginas = confirmar("¿Revisar también el HTML de las páginas?")

    revisiones, errores = _revisar_en_paralelo(
        lambda aula: revisar_simulador(client, aula, revisar_paginas), aulas)

    filas = [_fila_simulador(r, revisar_paginas) for r in revisiones]
    con_simulador = [f for f in filas if f["tiene_simulador"] == "Sí"]
    hallazgos = [
        {"sis_id": r.aula["sis_id"], "codigo_materia": r.aula["codigo_materia"],
         "curso_id": r.aula["curso_id"], "nombre_curso": r.aula["nombre_curso"],
         "tipo": h.tipo, "titulo": h.titulo, "publicado": h.publicado,
         "donde": h.donde, "url_lti": h.url_lti, "url": r.aula["url"]}
        for r in revisiones for h in r.hallazgos
    ]

    resumen = _resumen_simuladores(inventario, filas, revisar_paginas, len(errores))

    path = OUTPUT_DIR / f"simuladores_plexin_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_SIMULADORES)
        _hoja(writer, "Con_Simulador", con_simulador, COLUMNAS_SIMULADORES)
        _hoja(writer, "Sin_Simulador",
              [f for f in filas if f["tiene_simulador"] == "No"], COLUMNAS_SIMULADORES)
        _hoja(writer, "Detalle_Hallazgos", hallazgos, COLUMNAS_HALLAZGOS)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con_simulador), 'aula')} con simulador de "
                       f"{_n(len(filas), 'aula revisada', 'aulas revisadas')}")
    incompletas = [f for f in filas if f["revision_incompleta"]]
    if incompletas:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(incompletas), 'aula')} con revisión incompleta: "
                            "su 'No' puede ser falta de permisos, no ausencia del simulador.")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo revisar "
                         "(hoja 'Errores') y queda FUERA del conteo.")
    return path


def _resumen_simuladores(inventario: Inventario, filas: Sequence[dict],
                         revisadas_paginas: bool, errores: int) -> List[dict]:
    """Resumen en formato indicador/valor: son cifras de distinta naturaleza
    (conteos, sí/no, cobertura) y una tabla por periodo las mezclaría mal."""
    def _cuenta(condicion) -> int:
        return sum(1 for f in filas if condicion(f))

    con = _cuenta(lambda f: f["tiene_simulador"] == "Sí")
    resumen = [
        {"indicador": "Aulas máster activas", "valor": len(inventario.activas)},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Aulas que no se pudieron revisar", "valor": errores},
        {"indicador": "Con simulador PLEXIN", "valor": con},
        {"indicador": "Sin simulador PLEXIN", "valor": len(filas) - con},
        {"indicador": "Con simulador visible para estudiantes",
         "valor": _cuenta(lambda f: f["visible_estudiantes"] == "Sí")},
        {"indicador": "Con simulador pero NO visible",
         "valor": _cuenta(lambda f: f["tiene_simulador"] == "Sí"
                          and f["visible_estudiantes"] == "No")},
        {"indicador": "Con la herramienta instalada en el curso",
         "valor": _cuenta(lambda f: f["herramienta_instalada"] == "Sí")},
        {"indicador": "Con revisión incompleta (permisos o error)",
         "valor": _cuenta(lambda f: bool(f["revision_incompleta"]))},
        {"indicador": "¿Se revisó el HTML de las páginas?",
         "valor": "Sí" if revisadas_paginas else "No"},
    ]
    for periodo_id, periodo in inventario.periodos.items():
        resumen.append({
            "indicador": f"Con simulador — periodo {periodo_id} ({periodo})",
            "valor": _cuenta(lambda f: f["periodo_id"] == periodo_id
                             and f["tiene_simulador"] == "Sí"),
        })
    return resumen


# ── Inventario de contenidos: E-Books ────────────────────────────────────
#
# A diferencia del simulador, el E-Book no es una LTI: es un botón de HTML
# pegado dentro del cuerpo de una página, con un enlace a
# ebooks.poligran.edu.co. Canvas no indexa eso, así que hay que leer el HTML.
#
# Lo que lo hace barato es que solo vive en DOS páginas: "Inicio" y "Material
# de trabajo". En vez de pedir el cuerpo de las ~25 páginas de cada aula, se
# pide el listado (una llamada, y ahí vienen los títulos) y solo se descarga
# el cuerpo de esas dos. Son ~3 llamadas por aula en vez de ~26.

DOMINIO_EBOOKS = "ebooks.poligran.edu.co"

# Los caracteres excluidos son los que cierran una URL dentro de un atributo
# HTML; sin ellos la captura se comería la comilla de cierre y la etiqueta.
PATRON_EBOOK = re.compile(r"https?://ebooks\.poligran\.edu\.co/[^\s\"'<>)]+", re.I)

# Las dos páginas donde se inserta el botón, ya normalizadas.
PAGINAS_EBOOK = ("inicio", "material de trabajo")

ALCANCE_CLAVE = "Inicio y Material de trabajo"
ALCANCE_TODAS = "Todas las páginas"

COLUMNAS_EBOOKS = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "estado", "tiene_ebook", "ebooks", "paginas_con_ebook",
    "urls_ebooks", "alcance", "paginas_revisadas", "paginas_esperadas_ausentes",
    "revision_incompleta", "url",
]

COLUMNAS_DETALLE_EBOOKS = [
    "sis_id", "codigo_materia", "curso_id", "nombre_curso", "pagina",
    "pagina_publicada", "url_ebook", "url",
]


def normalizar_titulo(texto: Any) -> str:
    """Título de página comparable: sin tildes, sin mayúsculas, sin la
    numeración de delante y con los separadores unificados.

    El mismo título aparece escrito de varias formas según quién montó el
    aula —"3. Material de trabajo", "Material de Trabajo",
    "material-de-trabajo"—, y comparar en crudo dejaría fuera la mayoría.
    Unificar '-' y '_' con el espacio hace además que el slug de la URL de la
    página sirva de respaldo cuando el título no coincide.
    """
    limpio = unicodedata.normalize("NFD", str(texto or ""))
    limpio = "".join(c for c in limpio if unicodedata.category(c) != "Mn").lower()
    limpio = re.sub(r"^\s*\d+\s*[.\-)]\s*", "", limpio)   # "3. ", "3- ", "3) "
    limpio = re.sub(r"[_\-]+", " ", limpio)
    return re.sub(r"\s+", " ", limpio).strip()


def es_pagina_de_ebooks(pagina: dict) -> bool:
    """Si la página es una de las dos donde se insertan los E-Books.

    Se mira el título y, como respaldo, el slug de la URL: son dos formas de
    escribir lo mismo y basta con que una coincida.
    """
    return (normalizar_titulo(pagina.get("title")) in PAGINAS_EBOOK
            or normalizar_titulo(pagina.get("url")) in PAGINAS_EBOOK)


def extraer_ebooks(html: Any) -> List[str]:
    """Las URLs de E-Book del HTML, sin repetir y en orden de aparición.

    El botón suele traer la misma URL dos veces (el href y el data-api-
    endpoint que Canvas añade solo), así que contar coincidencias en bruto
    duplicaría todos los E-Books del informe. Se compara sin la barra final
    ni mayúsculas, que es la misma dirección escrita de otro modo.
    """
    urls: List[str] = []
    vistas: set = set()
    for encontrada in PATRON_EBOOK.findall(str(html or "")):
        # Una URL escapada en un atributo ("...Algoritmos&quot;") arrastra el
        # resto de la entidad, que no es parte de la dirección.
        limpia = re.split(r"&quot|&#|&amp;quot", encontrada)[0].rstrip(".,;")
        clave = limpia.rstrip("/").lower()
        if clave in vistas:
            continue
        vistas.add(clave)
        urls.append(limpia)
    return urls


def revisar_ebooks(client: CanvasClient, aula: dict,
                   todas_las_paginas: bool = False) -> RevisionCurso:
    """Busca los E-Books de un aula en sus páginas.

    Por defecto solo mira "Inicio" y "Material de trabajo", que es donde se
    insertan. Con `todas_las_paginas` recorre el curso entero: sirve para
    comprobar una vez si hay E-Books colocados fuera de sitio, y cuesta una
    llamada por página en vez de dos por aula.
    """
    revision = RevisionCurso(
        aula=aula, alcance=ALCANCE_TODAS if todas_las_paginas else ALCANCE_CLAVE)
    course_id = aula["curso_id"]

    def sonda() -> List[Hallazgo]:
        paginas = list(client.paginate(
            f"courses/{course_id}/pages", params={"per_page": 100},
            operation=f"Páginas del curso {course_id}"))

        elegidas = paginas if todas_las_paginas else [
            p for p in paginas if es_pagina_de_ebooks(p)]

        # Qué páginas se miraron y cuáles de las esperadas no existen: sin
        # esto, un aula cuya página "Inicio" se llama de otra forma sale como
        # "no tiene E-Book" en vez de "no se pudo comprobar".
        revision.revisadas = [str(p.get("title") or p.get("url") or "") for p in elegidas]
        if not todas_las_paginas:
            presentes = {normalizar_titulo(p.get("title")) for p in elegidas}
            presentes |= {normalizar_titulo(p.get("url")) for p in elegidas}
            revision.ausentes = [p for p in PAGINAS_EBOOK if p not in presentes]

        hallazgos = []
        for pagina in elegidas:
            url_pagina = str(pagina.get("url") or "").strip()
            if not url_pagina:
                continue
            detalle = client.get(f"courses/{course_id}/pages/{url_pagina}",
                                 operation=f"Página {url_pagina} del curso {course_id}")
            if not isinstance(detalle, dict):
                continue
            titulo_pagina = str(detalle.get("title") or url_pagina).strip()
            for url_ebook in extraer_ebooks(detalle.get("body")):
                hallazgos.append(Hallazgo(
                    tipo=TIPO_PAGINA, titulo=titulo_pagina, url_lti=url_ebook,
                    publicado=_booleano(detalle.get("published")),
                    donde=titulo_pagina))
        return hallazgos

    _sondear(revision, "páginas", sonda)
    return revision


def _fila_ebooks(revision: RevisionCurso) -> dict:
    """La revisión de E-Books de un aula como fila del informe."""
    aula = revision.aula
    # Un mismo E-Book puede estar enlazado en las dos páginas; como recurso
    # del aula es UNO, así que el conteo va sobre direcciones distintas.
    urls = []
    vistas = set()
    for hallazgo in revision.hallazgos:
        clave = hallazgo.url_lti.rstrip("/").lower()
        if clave not in vistas:
            vistas.add(clave)
            urls.append(hallazgo.url_lti)

    paginas = sorted({h.donde for h in revision.hallazgos if h.donde})
    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "estado": aula["estado"],
        "tiene_ebook": "Sí" if urls else "No",
        "ebooks": len(urls),
        "paginas_con_ebook": "; ".join(paginas),
        "urls_ebooks": "; ".join(urls),
        "alcance": revision.alcance,
        "paginas_revisadas": "; ".join(revision.revisadas),
        "paginas_esperadas_ausentes": "; ".join(revision.ausentes),
        "revision_incompleta": "; ".join(revision.avisos),
        "url": aula["url"],
    }


def generar_informe_ebooks(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Informe de qué Aulas Máster tienen E-Books, cuántos y en qué página."""
    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas que revisar.")
        return None

    titulo(f"📚 E-Books — {_n(len(aulas), 'aula')} por revisar")
    print(Fore.WHITE + f"Se buscan enlaces a {DOMINIO_EBOOKS} dentro del HTML de las páginas\n"
                       "'Inicio' y 'Material de trabajo', que es donde se inserta el botón.")

    modo = elegir_opcion("¿Hasta dónde mirar?", [
        f"Solo esas dos páginas — ~3 llamadas por aula, minutos",
        f"Esas dos y, en las aulas donde no exista ninguna, todas las páginas "
        f"(recomendado)",
        f"Todas las páginas de todas las aulas — ~26 llamadas por aula, horas",
    ])

    revisiones, errores = _revisar_en_paralelo(
        lambda aula: revisar_ebooks(client, aula, todas_las_paginas=(modo == "3")),
        aulas)

    if modo == "2":
        revisiones, errores = _rescatar_aulas_ciegas(client, revisiones, errores)

    filas = [_fila_ebooks(r) for r in revisiones]
    con_ebook = [f for f in filas if f["tiene_ebook"] == "Sí"]
    detalle = [
        {"sis_id": r.aula["sis_id"], "codigo_materia": r.aula["codigo_materia"],
         "curso_id": r.aula["curso_id"], "nombre_curso": r.aula["nombre_curso"],
         "pagina": h.donde, "pagina_publicada": h.publicado,
         "url_ebook": h.url_lti, "url": r.aula["url"]}
        for r in revisiones for h in r.hallazgos
    ]

    path = OUTPUT_DIR / f"ebooks_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_ebooks(inventario, filas, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_EBOOKS)
        _hoja(writer, "Con_EBook", con_ebook, COLUMNAS_EBOOKS)
        _hoja(writer, "Sin_EBook",
              [f for f in filas if f["tiene_ebook"] == "No"], COLUMNAS_EBOOKS)
        _hoja(writer, "Detalle_EBooks", detalle, COLUMNAS_DETALLE_EBOOKS)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    total = sum(f["ebooks"] for f in filas)
    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con_ebook), 'aula')} con E-Book de "
                       f"{_n(len(filas), 'aula revisada', 'aulas revisadas')} · "
                       f"{_n(total, 'E-Book', 'E-Books')} en total")

    ciegas = [f for f in filas if _sin_paginas_donde_mirar(f)]
    if ciegas:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(ciegas), 'aula')} sin NINGUNA de las dos páginas: "
                            "ahí no se miró nada y el 'No' no dice nada.")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo revisar "
                         "(hoja 'Errores') y queda FUERA del conteo.")
    return path


def _rescatar_aulas_ciegas(client: CanvasClient, revisiones: List[RevisionCurso],
                           errores: List[dict]
                           ) -> Tuple[List[RevisionCurso], List[dict]]:
    """Segunda pasada, a fondo, solo sobre las aulas donde no había nada que mirar.

    Un aula sin ninguna de las dos páginas esperadas sale de la primera pasada
    con un "No tiene E-Book" que no significa nada: puede no tenerlo, o
    tenerlo en una página que se llama de otra forma. Barrer TODAS sus páginas
    lo resuelve, y sale barato porque son unas pocas: en la instancia real,
    135 de 1231 aulas — ~3.500 llamadas en vez de las ~32.000 que costaría
    hacerlo con el corpus entero.

    Las aulas rescatadas sustituyen a su versión ciega; el resto se queda como
    estaba, y cada fila lleva en 'alcance' hasta dónde se miró.
    """
    ciegas = [r for r in revisiones if not r.revisadas]
    if not ciegas:
        print(Fore.GREEN + "\n✔️  Todas las aulas tenían alguna de las dos páginas: "
                           "no hace falta la segunda pasada.")
        return revisiones, errores

    print(Fore.CYAN + f"\n🔎 {_n(len(ciegas), 'aula')} sin ninguna de las dos páginas. "
                      "Revisando TODAS sus páginas...")
    rescatadas, errores_rescate = _revisar_en_paralelo(
        lambda aula: revisar_ebooks(client, aula, todas_las_paginas=True),
        [r.aula for r in ciegas])

    por_curso = {r.aula["curso_id"]: r for r in rescatadas}
    resultado = [por_curso.get(r.aula["curso_id"], r) for r in revisiones]

    encontrados = sum(1 for r in rescatadas if r.hallazgos)
    if encontrados:
        print(Fore.GREEN + f"   ✅ {_n(encontrados, 'aula')} tenía E-Books fuera de las "
                           "dos páginas habituales.")
    else:
        print(Fore.WHITE + "   Ninguna de ellas tiene E-Books: ahora su 'No' sí concluye.")

    return resultado, errores + errores_rescate


def _sin_paginas_donde_mirar(fila: dict) -> bool:
    """Si en esa aula no se llegó a mirar NINGUNA página.

    Es lo único que hace que un "No tiene E-Book" no signifique nada. Que
    falte una de las dos páginas no basta: hay aulas que solo tienen
    "Inicio", y avisar de todas ellas ahoga el aviso que sí importa. El
    detalle de cuál falta sigue en 'paginas_esperadas_ausentes'.
    """
    return not fila["paginas_revisadas"]


def _resumen_ebooks(inventario: Inventario, filas: Sequence[dict],
                    errores: int) -> List[dict]:
    def _cuenta(condicion) -> int:
        return sum(1 for f in filas if condicion(f))

    con = _cuenta(lambda f: f["tiene_ebook"] == "Sí")
    total = sum(f["ebooks"] for f in filas)
    resumen = [
        {"indicador": "Aulas máster activas", "valor": len(inventario.activas)},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Aulas que no se pudieron revisar", "valor": errores},
        {"indicador": "Con E-Book", "valor": con},
        {"indicador": "Sin E-Book", "valor": len(filas) - con},
        {"indicador": "E-Books en total", "valor": total},
        {"indicador": "E-Books distintos (por URL)",
         "valor": len({u for f in filas for u in f["urls_ebooks"].split("; ") if u})},
        {"indicador": "Aulas con más de un E-Book",
         "valor": _cuenta(lambda f: f["ebooks"] > 1)},
        {"indicador": "Aulas donde faltaba alguna de las dos páginas",
         "valor": _cuenta(lambda f: bool(f["paginas_esperadas_ausentes"]))},
        {"indicador": "Aulas sin NINGUNA página que mirar (el 'No' no concluye)",
         "valor": _cuenta(_sin_paginas_donde_mirar)},
        {"indicador": "Con revisión incompleta (permisos o error)",
         "valor": _cuenta(lambda f: bool(f["revision_incompleta"]))},
        # El alcance puede variar entre aulas dentro de una misma corrida (el
        # modo de rescate barre a fondo solo las que quedaron ciegas), así que
        # se cuenta por aula en vez de declarar un modo global que mentiría.
        {"indicador": f"Aulas revisadas en «{ALCANCE_CLAVE}»",
         "valor": _cuenta(lambda f: f["alcance"] == ALCANCE_CLAVE)},
        {"indicador": f"Aulas revisadas en «{ALCANCE_TODAS}»",
         "valor": _cuenta(lambda f: f["alcance"] == ALCANCE_TODAS)},
    ]
    for periodo_id, periodo in inventario.periodos.items():
        resumen.append({
            "indicador": f"E-Books — periodo {periodo_id} ({periodo})",
            "valor": sum(f["ebooks"] for f in filas if f["periodo_id"] == periodo_id),
        })
    return resumen


# ── Configuración del aula: publicar y despublicar ───────────────────────
#
# LA ÚNICA PARTE DEL SCRIPT QUE ESCRIBE EN CANVAS. Todo lo demás son
# informes, y por eso esta opción va etiquetada como acción en el menú: quien
# entra a "Configuración del aula" buscando un inventario no debe encontrarse
# con un cambio masivo disfrazado de informe.
#
# Publicar es `course[event]=offer` y despublicar `claim` (mismo endpoint que
# usa duplicate_courses.py). Canvas SE NIEGA a despublicar un curso que ya
# tenga entregas de estudiantes; eso no se adivina desde aquí, así que se deja
# que Canvas responda y su negativa se reporta tal cual en vez de intentar
# predecirla.

EVENTO_PUBLICAR = "offer"
EVENTO_DESPUBLICAR = "claim"

ESTADO_OBJETIVO = {EVENTO_PUBLICAR: "Publicado", EVENTO_DESPUBLICAR: "Sin publicar"}
VERBO = {EVENTO_PUBLICAR: "publicar", EVENTO_DESPUBLICAR: "despublicar"}
# El participio va escrito y no derivado del infinitivo: recortar la 'r' y
# pegar "ada" daba "publicaada" en los mensajes de la consola.
PARTICIPIO = {EVENTO_PUBLICAR: "publicadas", EVENTO_DESPUBLICAR: "despublicadas"}

RESULTADO_CAMBIADA = "Cambiada"
RESULTADO_SIMULADA = "Se cambiaría (simulación)"
RESULTADO_SIN_CAMBIO = "Ya estaba así"
RESULTADO_ERROR = "Error"

COLUMNAS_PUBLICACION = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "estado_antes", "resultado", "estado_despues",
    "estudiantes", "detalle", "url",
]


def _fila_publicacion(aula: dict, resultado: str, estado_despues: str,
                      detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "estado_antes": aula["estado"],
        "resultado": resultado,
        "estado_despues": estado_despues,
        "estudiantes": aula["estudiantes"],
        "detalle": detalle,
        "url": aula["url"],
    }


def cambiar_publicacion(client: CanvasClient, aula: dict, evento: str,
                        simular: bool) -> dict:
    """Publica o despublica UN aula. Devuelve la fila de su resultado.

    No lanza: un fallo de Canvas —típicamente su negativa a despublicar un
    curso con entregas— es un resultado que hay que reportar por aula, no un
    motivo para tumbar el lote entero.
    """
    objetivo = ESTADO_OBJETIVO[evento]
    if aula["estado"] == objetivo:
        return _fila_publicacion(aula, RESULTADO_SIN_CAMBIO, aula["estado"])

    if simular:
        return _fila_publicacion(aula, RESULTADO_SIMULADA, objetivo)

    respuesta = client.request("PUT", f"courses/{aula['curso_id']}",
                               data={"course[event]": evento})
    if 200 <= respuesta.status_code < 300:
        return _fila_publicacion(aula, RESULTADO_CAMBIADA, objetivo)

    return _fila_publicacion(
        aula, RESULTADO_ERROR, aula["estado"],
        detalle=f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}")


def _elegir_alcance(inventario: Inventario, aulas: List[dict]) -> Optional[List[dict]]:
    """Sobre qué aulas se va a actuar. None si el usuario se echa atrás.

    Actuar sobre las 1200 de golpe es lo normal aquí, pero poder acotar a un
    periodo es la diferencia entre probar y no probar antes de soltar el
    lote."""
    etiquetas = [f"Todas las aulas máster activas ({_n(len(aulas), 'aula')})"]
    periodos = list(inventario.periodos.items())
    for term_id, nombre in periodos:
        cuantas = sum(1 for a in aulas if a["periodo_id"] == term_id)
        etiquetas.append(f"Solo el periodo {term_id} — {nombre} ({_n(cuantas, 'aula')})")
    etiquetas.append("Cancelar")

    opcion = int(elegir_opcion("¿Sobre qué aulas?", etiquetas))
    if opcion == len(etiquetas):
        return None
    if opcion == 1:
        return aulas
    term_id = periodos[opcion - 2][0]
    return [a for a in aulas if a["periodo_id"] == term_id]


def ejecutar_publicacion(client: CanvasClient, inventario: Inventario,
                         evento: str) -> Optional[Path]:
    """Publica o despublica en bloque las Aulas Máster elegidas."""
    verbo = VERBO[evento]
    objetivo = ESTADO_OBJETIVO[evento]

    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas.")
        return None

    titulo(f"🚦 {verbo.capitalize()} Aulas Máster — ESCRIBE EN CANVAS")

    elegidas = _elegir_alcance(inventario, aulas)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    # Solo se tocan las que no están ya como se quiere: en la instancia real
    # 1226 de 1231 están publicadas, así que "publicar todas" son 5 escrituras
    # y no 1231. Menos cuota, menos riesgo y un informe que se lee.
    por_cambiar = [a for a in elegidas if a["estado"] != objetivo]
    ya_estaban = [a for a in elegidas if a["estado"] == objetivo]

    print(Fore.WHITE + f"\n  Aulas elegidas:      {len(elegidas)}")
    print(Fore.WHITE + f"  Ya están «{objetivo}»: {len(ya_estaban)} (no se tocan)")
    print(Fore.CYAN + Style.BRIGHT + f"  Se van a {verbo}:    {len(por_cambiar)}")

    if not por_cambiar:
        print(Fore.GREEN + f"\n✅ No hay nada que hacer: todas están ya «{objetivo}».")
        return None

    if evento == EVENTO_DESPUBLICAR:
        con_estudiantes = [a for a in por_cambiar if (a["estudiantes"] or 0) > 0]
        if con_estudiantes:
            print(Fore.YELLOW + f"\n⚠️  {_n(len(con_estudiantes), 'de esas aulas tiene', 'de esas aulas tienen')} "
                                "estudiantes matriculados.")
            print(Fore.WHITE + "   Canvas rechaza despublicar un curso que ya tenga entregas; "
                               "esas\n   aulas fallarán y quedarán como están, anotadas en el informe.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas {verbo.upper()} {_n(len(por_cambiar), 'aula')} en Canvas?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(
        lambda aula: cambiar_publicacion(client, aula, evento, simular),
        por_cambiar, descripcion=f"  {verbo.capitalize()}")
    filas += [_fila_publicacion(a, RESULTADO_SIN_CAMBIO, a["estado"]) for a in ya_estaban]

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"publicacion_{verbo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_publicacion(filas, evento, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_PUBLICACION)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_PUBLICACION)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: se habrían {PARTICIPIO[evento]} "
                          f"{_n(len(cambiadas), 'aula')}. No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'aula')} {PARTICIPIO[evento]} · "
                           f"{_n(len(ya_estaban), 'aula')} sin cambio (ya estaban así)")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló y quedó como estaba "
                         "(hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_publicacion(filas: Sequence[dict], evento: str, simular: bool,
                         errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Acción", "valor": VERBO[evento].capitalize()},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas consideradas", "valor": len(filas)},
        {"indicador": "Cambiadas" if not simular else "Se cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": f"Ya estaban «{ESTADO_OBJETIVO[evento]}»",
         "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── Configuración del aula: ajustes de courses/:id/settings ──────────────
#
# ESCRIBE EN CANVAS. Los ajustes de esta familia comparten mecánica —leer
# courses/:id/settings, comparar con lo que se quiere, y hacer PUT solo si
# difiere—, así que se declaran como datos (`Ajuste`) y el motor es uno.
#
# La diferencia con publicar/despublicar no es cosmética: allí el estado
# venía gratis en el listado de cursos, así que se podía filtrar ANTES de
# tocar nada. Aquí hay que preguntarle a Canvas curso por curso, de modo que
# el barrido visita todas las aulas elegidas (1 GET cada una) y el "ya estaba
# así" se decide dentro. Por eso la simulación es especialmente útil: hace
# los GET y dice cuántas cambiarían, sin escribir.

# El selector de la interfaz de Canvas ofrece de 1 a 15 anuncios.
LIMITE_ANUNCIOS_MIN = 1
LIMITE_ANUNCIOS_MAX = 15

COLUMNAS_AJUSTE = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "ajuste", "valor_antes", "valor_objetivo", "resultado",
    "detalle", "url",
]


@dataclass(frozen=True)
class Ajuste:
    """Un ajuste de courses/:id/settings que se cambia en bloque.

    `objetivo` es el cuerpo del PUT, y puede llevar VARIOS campos: "mostrar
    anuncios recientes" no se entiende sin "cuántos", y Canvas los guarda
    como dos campos distintos. Que sea un diccionario hace que la comparación
    "¿ya está como se quiere?" salga sola: lo está cuando todos sus campos ya
    coinciden.
    """
    nombre: str
    slug: str
    objetivo: Dict[str, Any]

    def ya_esta(self, actual: dict) -> bool:
        return all(actual.get(campo) == valor for campo, valor in self.objetivo.items())

    def describir(self, valores: dict) -> str:
        """Los campos del ajuste, leídos de un diccionario de settings."""
        return " · ".join(f"{campo}={valores.get(campo)}" for campo in self.objetivo)


def ajuste_speedgrader(activar: bool) -> Ajuste:
    """El filtro del SpeedGrader por grupo de estudiantes.

    Mismo campo que usa 01_forums.py, para que los dos scripts no discrepen
    sobre qué significa "SpeedGrader activado".
    """
    return Ajuste(
        nombre=f"SpeedGrader filtrado por grupo — {'activar' if activar else 'desactivar'}",
        slug=f"speedgrader_{'on' if activar else 'off'}",
        objetivo={"filter_speed_grader_by_student_group": activar})


def ajuste_anuncios(activar: bool, limite: Optional[int] = None) -> Ajuste:
    """Mostrar anuncios recientes en la página de inicio, y cuántos.

    Al desactivar no se toca el límite: Canvas lo conserva, y cambiarlo de
    paso borraría el número que el aula ya tenía configurado para cuando se
    vuelva a activar.
    """
    objetivo: Dict[str, Any] = {"show_announcements_on_home_page": activar}
    if activar and limite is not None:
        objetivo["home_page_announcement_limit"] = limite
    return Ajuste(
        nombre=("Anuncios recientes en la página de inicio — "
                + (f"activar, mostrando {_n(limite or 0, 'anuncio')}" if activar
                   else "desactivar")),
        slug=f"anuncios_{'on' if activar else 'off'}",
        objetivo=objetivo)


def aplicar_ajuste(client: CanvasClient, aula: dict, ajuste: Ajuste,
                   simular: bool) -> dict:
    """Aplica un ajuste a UN aula. Devuelve la fila de su resultado.

    No lanza: un fallo de Canvas es un resultado que hay que reportar por
    aula, no un motivo para tumbar el lote entero.
    """
    def fila(resultado, antes, detalle=""):
        return {
            "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
            "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
            "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
            "nombre_curso": aula["nombre_curso"], "ajuste": ajuste.nombre,
            "valor_antes": antes,
            "valor_objetivo": ajuste.describir(ajuste.objetivo),
            "resultado": resultado, "detalle": detalle, "url": aula["url"],
        }

    respuesta = client.request("GET", f"courses/{aula['curso_id']}/settings")
    if not 200 <= respuesta.status_code < 300:
        return fila(RESULTADO_ERROR, "",
                    f"no se pudo leer la configuración — HTTP {respuesta.status_code}")
    actual = respuesta.json() or {}
    antes = ajuste.describir(actual)

    if ajuste.ya_esta(actual):
        return fila(RESULTADO_SIN_CAMBIO, antes)
    if simular:
        return fila(RESULTADO_SIMULADA, antes)

    escritura = client.request("PUT", f"courses/{aula['curso_id']}/settings",
                               json=ajuste.objetivo)
    if 200 <= escritura.status_code < 300:
        return fila(RESULTADO_CAMBIADA, antes)
    return fila(RESULTADO_ERROR, antes,
                f"HTTP {escritura.status_code}: {(escritura.text or '')[:200]}")


def ejecutar_ajuste(client: CanvasClient, inventario: Inventario,
                    ajuste: Ajuste) -> Optional[Path]:
    """Aplica un ajuste de configuración a las Aulas Máster elegidas."""
    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas.")
        return None

    titulo(f"🔧 {ajuste.nombre} — ESCRIBE EN CANVAS")

    elegidas = _elegir_alcance(inventario, aulas)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    print(Fore.WHITE + f"\n  Se va a dejar: {ajuste.describir(ajuste.objetivo)}")
    print(Fore.WHITE + f"  Aulas elegidas: {len(elegidas)}")
    # A diferencia de publicar, aquí no se sabe de antemano cuántas cambian:
    # el estado hay que leerlo curso por curso.
    print(Fore.WHITE + "  Hay que consultar la configuración de cada una para saber "
                       "cuáles\n  ya están así, de modo que se visitan todas.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas aplicar «{ajuste.nombre}» sobre {_n(len(elegidas), 'aula')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(
        lambda aula: aplicar_ajuste(client, aula, ajuste, simular),
        elegidas, descripcion="  Aplicando")

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"ajuste_{ajuste.slug}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_ajuste(ajuste, filas, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_AJUSTE)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_AJUSTE)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    sin_cambio = [f for f in filas if f["resultado"] == RESULTADO_SIN_CAMBIO]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: cambiarían {_n(len(cambiadas), 'aula')} · "
                          f"{_n(len(sin_cambio), 'aula')} ya está(n) así. "
                          "No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'aula')} cambiada(s) · "
                           f"{_n(len(sin_cambio), 'aula')} sin cambio (ya estaban así)")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló y quedó como estaba "
                         "(hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_ajuste(ajuste: Ajuste, filas: Sequence[dict], simular: bool,
                    errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Ajuste", "valor": ajuste.nombre},
        {"indicador": "Se deja en", "valor": ajuste.describir(ajuste.objetivo)},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Cambiadas" if not simular else "Cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Ya estaban así", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


def pedir_limite_anuncios() -> Optional[int]:
    """Cuántos anuncios recientes mostrar. None si se cancela."""
    while True:
        crudo = input(Fore.YELLOW + f"\n¿Cuántos anuncios mostrar? "
                                    f"[{LIMITE_ANUNCIOS_MIN}-{LIMITE_ANUNCIOS_MAX}, "
                                    f"Enter para cancelar]: " + Style.RESET_ALL).strip()
        if not crudo:
            return None
        try:
            valor = int(crudo)
        except ValueError:
            print(Fore.RED + "Escribe un número.")
            continue
        if LIMITE_ANUNCIOS_MIN <= valor <= LIMITE_ANUNCIOS_MAX:
            return valor
        print(Fore.RED + f"El selector de Canvas admite de {LIMITE_ANUNCIOS_MIN} "
                         f"a {LIMITE_ANUNCIOS_MAX}.")


def aulas_para_lti(inventario: Inventario, solo_sin_lti: bool = False,
                   client: Optional[CanvasClient] = None,
                   herramienta: Optional[HerramientaLTI] = None) -> Optional[List[dict]]:
    """Las aulas máster sobre las que actuar. None si se cancela.

    Con `solo_sin_lti` hace primero una pasada de lectura y se queda con las
    que no tienen la herramienta: crearla es lo único donde el alcance no se
    puede elegir a ojo, porque cuáles faltan no se sabe hasta preguntarlo.
    """
    elegidas = _elegir_alcance(inventario, inventario.activas)
    if elegidas is None or not solo_sin_lti:
        return elegidas

    print(Fore.WHITE + f"\n  Buscando cuáles de las {len(elegidas)} no tienen la LTI...")
    estados, _ = _revisar_en_paralelo(
        lambda aula: leer_estado_lti(client, aula, herramienta), elegidas,
        descripcion="  Revisando")
    faltan = [e.aula for e in estados if not e.existe and not e.aviso]
    print(Fore.CYAN + f"  {_n(len(faltan), 'aula')} sin la LTI.")
    return faltan


def cursos_por_id_como_aulas(client: CanvasClient) -> Optional[List[dict]]:
    """Cursos pegados por ID, en el mismo formato de fila que las aulas máster.

    Es la vía del punto 6: crear la LTI en CUALQUIER curso, no solo en los de
    los periodos 105/106. Se reutiliza `pedir_cursos_por_id` del toolkit, que
    ya tolera un ID mal pegado sin perder los demás, y `fila_de_curso` para
    que el resto del motor no note la diferencia.
    """
    seleccion = pedir_cursos_por_id(client)
    if not seleccion:
        return None
    return [fila_de_curso(curso, periodo.term_id, periodo.etiqueta)
            for periodo, cursos in seleccion for curso in cursos]


def pedir_url_lti(herramienta: HerramientaLTI) -> Optional[str]:
    """La URL de la LTI a crear. ENTER acepta la de la herramienta."""
    print(Fore.CYAN + f"\n  URL de la LTI. ENTER usa la de «{herramienta.nombre}»:")
    print(Fore.WHITE + f"  {herramienta.url}")
    escrita = input(Fore.YELLOW + "\nURL: " + Style.RESET_ALL).strip()
    if not escrita:
        return herramienta.url
    if not escrita.lower().startswith(("http://", "https://")):
        print(Fore.RED + "  Eso no parece una URL. Cancelado.")
        return None
    return escrita


def menu_lti(client: CanvasClient, sesion: "Sesion",
             herramienta: HerramientaLTI) -> None:
    """Las seis operaciones sobre la LTI de la página de Tareas."""

    def _con_alcance(accion, hacer, aviso="", solo_sin_lti=False):
        aulas = aulas_para_lti(sesion.datos(), solo_sin_lti, client, herramienta)
        if aulas is None:
            print(Fore.YELLOW + "Cancelado.")
            return
        ejecutar_accion_lti(client, aulas, herramienta, accion, hacer, aviso)

    def _crear_por_id():
        aulas = cursos_por_id_como_aulas(client)
        if not aulas:
            print(Fore.YELLOW + "Cancelado.")
            return
        url = pedir_url_lti(herramienta)
        if url is None:
            return
        ejecutar_accion_lti(
            client, aulas, herramienta, ACCION_CREAR,
            lambda aula, simular: accion_crear_lti(client, aula, herramienta,
                                                   simular, url),
            aviso=f"Se creará apuntando a: {url}")

    recorrer_menu(f"🧰 {herramienta.nombre}", [
        Opcion("📋 Informe: nombre, grupo, publicación y URL",
               lambda: _generar(lambda: generar_informe_lti(
                   client, sesion.datos(), herramienta))),
        Opcion(f"✏️  Renombrar la LTI a «{herramienta.nombre}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_NOMBRE,
                   lambda aula, sim: accion_renombrar_lti(client, aula, herramienta, sim)))),
        Opcion(f"✏️  Renombrar el grupo a «{herramienta.grupo}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_GRUPO,
                   lambda aula, sim: accion_renombrar_grupo(client, aula, herramienta, sim),
                   aviso="⚠️  El grupo se renombra ENTERO: arrastra a todas las "
                         "actividades que vivan dentro (ver 'otras_en_el_grupo' "
                         "en el informe)."))),
        Opcion("✏️  Publicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_PUBLICAR,
                   lambda aula, sim: accion_publicacion_lti(client, aula, herramienta,
                                                            True, sim)))),
        Opcion("✏️  Despublicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_DESPUBLICAR,
                   lambda aula, sim: accion_publicacion_lti(client, aula, herramienta,
                                                            False, sim)))),
        Opcion("✏️  Crear la LTI en las aulas que no la tengan  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_CREAR,
                   lambda aula, sim: accion_crear_lti(client, aula, herramienta, sim),
                   solo_sin_lti=True))),
        Opcion("✏️  Crear la LTI en cursos por ID (cualquier curso)  ESCRIBE",
               lambda: _generar(_crear_por_id)),
    ])


def menu_anuncios(client: CanvasClient, sesion: "Sesion") -> None:
    """Activar (preguntando cuántos) o desactivar los anuncios de la portada."""
    opcion = elegir_opcion("📢 Anuncios recientes en la página de inicio", [
        "Activar y fijar cuántos anuncios se muestran",
        "Desactivar (no se toca el número configurado)",
        "Volver",
    ])
    if opcion == "3":
        return
    if opcion == "2":
        _generar(lambda: ejecutar_ajuste(client, sesion.datos(), ajuste_anuncios(False)))
        return

    limite = pedir_limite_anuncios()
    if limite is None:
        print(Fore.YELLOW + "Cancelado.")
        return
    _generar(lambda: ejecutar_ajuste(client, sesion.datos(),
                                     ajuste_anuncios(True, limite)))


# ── Herramientas del profesor: la LTI de la página de Tareas ─────────────
#
# "Validación de módulo" no es una herramienta suelta: es una ACTIVIDAD con
# submission_types=["external_tool"], 0 puntos, que apunta a la URL de la
# encuesta. Lo que en la interfaz se ve como "el bloque donde está" es su
# GRUPO DE TAREAS (assignment_group). Por eso vive aquí y no en Contenidos:
# lo que se hace con ella —normalizar su nombre, su grupo y su publicación—
# es configuración del aula, no material de estudio.
#
# SE IDENTIFICA POR LA URL, NUNCA POR EL NOMBRE. El nombre es justamente lo
# que está mal y hay que corregir: en la muestra real hay aulas que la llaman
# "Validación del módulo". Buscarla por nombre dejaría fuera exactamente las
# que hay que arreglar.

@dataclass(frozen=True)
class HerramientaLTI:
    """Una LTI de la página de Tareas, con el nombre y el grupo que debe tener.

    Está parametrizado porque hay más de una con esta forma: junto a
    "Validación de módulo" convive "Creación de preguntas"
    (.../pregunta/lticanvas), en el mismo grupo y con el mismo patrón. Darle
    el mismo tratamiento es añadir una constante, no reescribir el motor.
    """
    nombre: str
    url: str
    grupo: str
    slug: str


VALIDACION_MODULO = HerramientaLTI(
    nombre="Validación de módulo",
    url="https://academico.poligran.edu.co/encuesta/lticanvas",
    grupo="Herramientas del profesor",
    slug="validacion_modulo")

# Cómo se crea una que falta: igual que las que ya existen (0 puntos y
# DESPUBLICADA). Crearla distinta dejaría el aula nueva fuera de línea con
# las demás justo en el proceso que existe para uniformarlas.
PUNTOS_LTI = 0
PUBLICADA_AL_CREAR = False

COLUMNAS_LTI = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "tiene_lti", "nombre_actual", "nombre_ok", "grupo_actual",
    "grupo_ok", "publicada", "url_ok", "url_actual", "otras_en_el_grupo",
    "actividad_id", "grupo_id", "aviso", "url",
]

COLUMNAS_ACCION_LTI = [
    "periodo_id", "curso_id", "sis_id", "nombre_curso", "accion",
    "valor_antes", "valor_despues", "resultado", "detalle", "url",
]


@dataclass
class EstadoLTI:
    """Lo que un curso tiene hoy de esa herramienta."""
    aula: dict
    actividad: Optional[dict] = None
    grupo: Optional[dict] = None
    hermanas: List[str] = field(default_factory=list)
    aviso: str = ""

    @property
    def existe(self) -> bool:
        return self.actividad is not None


def leer_estado_lti(client: CanvasClient, aula: dict,
                    herramienta: HerramientaLTI) -> EstadoLTI:
    """Busca la LTI en un curso y devuelve su estado. No lanza."""
    estado = EstadoLTI(aula=aula)
    course_id = aula["curso_id"]
    try:
        actividades = list(client.paginate(
            f"courses/{course_id}/assignments", params={"per_page": 100},
            operation=f"Actividades del curso {course_id}"))
        grupos = {g["id"]: g for g in client.paginate(
            f"courses/{course_id}/assignment_groups", params={"per_page": 100},
            operation=f"Grupos de tareas del curso {course_id}")}
    except Exception as e:  # noqa: BLE001
        estado.aviso = f"no se pudo leer: {type(e).__name__}"
        return estado

    for actividad in actividades:
        url = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "")
        if herramienta.url in url:
            estado.actividad = actividad
            break

    if estado.actividad is None:
        return estado

    grupo_id = estado.actividad.get("assignment_group_id")
    estado.grupo = grupos.get(grupo_id)
    # Qué más vive en ese grupo: renombrarlo los arrastra a todos, así que
    # quien decide hacerlo tiene que poder ver a quién se lleva por delante.
    estado.hermanas = [str(a.get("name") or "") for a in actividades
                       if a.get("assignment_group_id") == grupo_id
                       and a["id"] != estado.actividad["id"]]
    return estado


def _fila_lti(estado: EstadoLTI, herramienta: HerramientaLTI) -> dict:
    aula = estado.aula
    actividad = estado.actividad or {}
    grupo = estado.grupo or {}
    nombre = str(actividad.get("name") or "")
    grupo_nombre = str(grupo.get("name") or "")
    url_actual = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "")

    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "tiene_lti": "Sí" if estado.existe else "No",
        "nombre_actual": nombre,
        "nombre_ok": _booleano(nombre == herramienta.nombre) if estado.existe else "",
        "grupo_actual": grupo_nombre,
        "grupo_ok": _booleano(grupo_nombre == herramienta.grupo) if estado.existe else "",
        "publicada": _booleano(actividad.get("published")) if estado.existe else "",
        "url_ok": _booleano(herramienta.url in url_actual) if estado.existe else "",
        "url_actual": url_actual,
        "otras_en_el_grupo": "; ".join(estado.hermanas),
        "actividad_id": actividad.get("id", ""),
        "grupo_id": grupo.get("id", ""),
        "aviso": estado.aviso,
        "url": aula["url"],
    }


def generar_informe_lti(client: CanvasClient, inventario: Inventario,
                        herramienta: HerramientaLTI) -> Optional[Path]:
    """Informe 1: qué aulas tienen la LTI, cómo se llama y dónde está."""
    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas.")
        return None

    titulo(f"🧰 {herramienta.nombre} — inventario (solo lectura)")
    print(Fore.WHITE + f"Se busca por URL ({herramienta.url}),\nno por nombre: el nombre "
                       "es justo lo que puede estar mal.")

    estados, errores = _revisar_en_paralelo(
        lambda aula: leer_estado_lti(client, aula, herramienta), aulas)
    filas = [_fila_lti(e, herramienta) for e in estados]

    con = [f for f in filas if f["tiene_lti"] == "Sí"]
    path = OUTPUT_DIR / f"lti_{herramienta.slug}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_lti(filas, herramienta, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_LTI)
        _hoja(writer, "Sin_La_LTI",
              [f for f in filas if f["tiene_lti"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Nombre_Distinto",
              [f for f in con if f["nombre_ok"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Grupo_Distinto",
              [f for f in con if f["grupo_ok"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con), 'aula')} con la LTI de {len(filas)} · "
                       f"{sum(1 for f in con if f['nombre_ok'] == 'No')} con otro nombre · "
                       f"{sum(1 for f in con if f['grupo_ok'] == 'No')} con otro grupo")
    return path


def _resumen_lti(filas: Sequence[dict], herramienta: HerramientaLTI,
                 errores: int) -> List[dict]:
    con = [f for f in filas if f["tiene_lti"] == "Sí"]

    def _cuenta(campo, valor):
        return sum(1 for f in con if f[campo] == valor)

    return [
        {"indicador": "Herramienta", "valor": herramienta.nombre},
        {"indicador": "URL con la que se identifica", "valor": herramienta.url},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Con la LTI", "valor": len(con)},
        {"indicador": "SIN la LTI", "valor": len(filas) - len(con)},
        {"indicador": f"Se llaman «{herramienta.nombre}»", "valor": _cuenta("nombre_ok", "Sí")},
        {"indicador": "Se llaman de otra forma", "valor": _cuenta("nombre_ok", "No")},
        {"indicador": f"En el grupo «{herramienta.grupo}»", "valor": _cuenta("grupo_ok", "Sí")},
        {"indicador": "En un grupo con otro nombre", "valor": _cuenta("grupo_ok", "No")},
        {"indicador": "Publicadas", "valor": _cuenta("publicada", "Sí")},
        {"indicador": "Despublicadas", "valor": _cuenta("publicada", "No")},
        {"indicador": "Con avisos de lectura", "valor": sum(1 for f in filas if f["aviso"])},
        {"indicador": "No se pudieron revisar", "valor": errores},
    ]


# ── Acciones sobre la LTI ────────────────────────────────────────────────

ACCION_NOMBRE = "Renombrar la LTI"
ACCION_GRUPO = "Renombrar el grupo"
ACCION_PUBLICAR = "Publicar la LTI"
ACCION_DESPUBLICAR = "Despublicar la LTI"
ACCION_CREAR = "Crear la LTI"


def _fila_accion(aula: dict, accion: str, resultado: str, antes: Any = "",
                 despues: Any = "", detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"], "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"], "nombre_curso": aula["nombre_curso"],
        "accion": accion, "valor_antes": antes, "valor_despues": despues,
        "resultado": resultado, "detalle": detalle, "url": aula["url"],
    }


def _put(client: CanvasClient, endpoint: str, datos: dict) -> Tuple[bool, str]:
    respuesta = client.request("PUT", endpoint, data=datos)
    if 200 <= respuesta.status_code < 300:
        return True, ""
    return False, f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}"


def accion_renombrar_lti(client, aula, herramienta, simular) -> dict:
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = str(estado.actividad.get("name") or "")
    if actual == herramienta.nombre:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_SIN_CAMBIO, actual, actual)
    if simular:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_SIMULADA, actual, herramienta.nombre)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignments/{estado.actividad['id']}",
                       {"assignment[name]": herramienta.nombre})
    return _fila_accion(aula, ACCION_NOMBRE,
                        RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, herramienta.nombre if ok else actual, detalle)


def accion_renombrar_grupo(client, aula, herramienta, simular) -> dict:
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe or not estado.grupo:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = str(estado.grupo.get("name") or "")
    # Se arrastra a todo lo que viva en el grupo; queda anotado en el detalle
    # para que el informe diga a quién se llevó por delante.
    arrastra = f"arrastra: {'; '.join(estado.hermanas)}" if estado.hermanas else ""
    if actual == herramienta.grupo:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_SIN_CAMBIO, actual, actual, arrastra)
    if simular:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_SIMULADA, actual,
                            herramienta.grupo, arrastra)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignment_groups/{estado.grupo['id']}",
                       {"name": herramienta.grupo})
    return _fila_accion(aula, ACCION_GRUPO,
                        RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, herramienta.grupo if ok else actual, detalle or arrastra)


def accion_publicacion_lti(client, aula, herramienta, publicar, simular) -> dict:
    accion = ACCION_PUBLICAR if publicar else ACCION_DESPUBLICAR
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe:
        return _fila_accion(aula, accion, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = _booleano(estado.actividad.get("published"))
    objetivo = _booleano(publicar)
    if actual == objetivo:
        return _fila_accion(aula, accion, RESULTADO_SIN_CAMBIO, actual, actual)
    if simular:
        return _fila_accion(aula, accion, RESULTADO_SIMULADA, actual, objetivo)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignments/{estado.actividad['id']}",
                       {"assignment[published]": "true" if publicar else "false"})
    return _fila_accion(aula, accion, RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, objetivo if ok else actual, detalle)


def _grupo_destino(client: CanvasClient, course_id: Any, nombre: str,
                   simular: bool) -> Tuple[Optional[Any], str]:
    """El id del grupo donde crear la LTI, creándolo si no existe.

    Devuelve (id, detalle). En simulación no crea nada: si el grupo falta,
    devuelve None con la nota de que habría que crearlo.
    """
    grupos = list(client.paginate(f"courses/{course_id}/assignment_groups",
                                  params={"per_page": 100},
                                  operation=f"Grupos del curso {course_id}"))
    for grupo in grupos:
        if str(grupo.get("name") or "").strip() == nombre:
            return grupo["id"], ""
    if simular:
        return None, f"habría que crear el grupo «{nombre}»"

    respuesta = client.request("POST", f"courses/{course_id}/assignment_groups",
                               data={"name": nombre})
    if 200 <= respuesta.status_code < 300:
        return (respuesta.json() or {}).get("id"), f"grupo «{nombre}» creado"
    return None, (f"no se pudo crear el grupo: HTTP {respuesta.status_code}")


def accion_crear_lti(client, aula, herramienta, simular, url: Optional[str] = None) -> dict:
    """Crea la LTI en un curso que no la tiene, replicando el patrón existente."""
    url = url or herramienta.url
    estado = leer_estado_lti(client, aula, herramienta)
    if estado.aviso:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=estado.aviso)
    if estado.existe:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIN_CAMBIO,
                            str(estado.actividad.get("name") or ""), "",
                            "ya la tiene; no se crea otra")

    grupo_id, detalle = _grupo_destino(client, aula["curso_id"], herramienta.grupo, simular)
    if simular:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIMULADA, "",
                            herramienta.nombre, detalle)
    if grupo_id is None:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=detalle)

    datos = {
        "assignment[name]": herramienta.nombre,
        "assignment[submission_types][]": "external_tool",
        "assignment[external_tool_tag_attributes][url]": url,
        "assignment[external_tool_tag_attributes][new_tab]": "false",
        "assignment[points_possible]": str(PUNTOS_LTI),
        "assignment[published]": "true" if PUBLICADA_AL_CREAR else "false",
        "assignment[assignment_group_id]": str(grupo_id),
        "assignment[omit_from_final_grade]": "true",
    }
    respuesta = client.request("POST", f"courses/{aula['curso_id']}/assignments", data=datos)
    if 200 <= respuesta.status_code < 300:
        creada = respuesta.json() or {}
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_CAMBIADA, "",
                            herramienta.nombre,
                            f"{detalle} · actividad {creada.get('id')}".strip(" ·"))
    return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, "", "",
                        f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}")


def ejecutar_accion_lti(client: CanvasClient, aulas: Sequence[dict],
                        herramienta: HerramientaLTI, accion: str,
                        hacer: Callable[[dict, bool], dict],
                        aviso: str = "") -> Optional[Path]:
    """Tronco común de las acciones sobre la LTI: confirmar, aplicar, informar."""
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay cursos sobre los que actuar.")
        return None

    titulo(f"🧰 {accion} «{herramienta.nombre}» — ESCRIBE EN CANVAS")
    print(Fore.WHITE + f"  Cursos elegidos: {len(aulas)}")
    if aviso:
        print(Fore.YELLOW + f"  {aviso}")
    print(Fore.WHITE + "  Hay que leer las actividades de cada curso para saber cuáles\n"
                       "  hay que tocar, así que se visitan todos.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas «{accion}» sobre {_n(len(aulas), 'curso')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(lambda aula: hacer(aula, simular), aulas,
                                          descripcion="  Aplicando")

    sufijo = "_simulado" if simular else ""
    nombre_archivo = accion.lower().replace(" ", "_").replace("la_", "")
    path = OUTPUT_DIR / f"lti_{herramienta.slug}_{nombre_archivo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen",
              _resumen_accion_lti(accion, herramienta, filas, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_ACCION_LTI)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_ACCION_LTI)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    sin_cambio = [f for f in filas if f["resultado"] == RESULTADO_SIN_CAMBIO]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    verbo = "cambiarían" if simular else "cambiadas"
    print(Fore.WHITE + f"   {_n(len(cambiadas), 'curso')} {verbo} · "
                       f"{_n(len(sin_cambio), 'curso')} sin cambio")
    if simular:
        print(Fore.CYAN + "   🧪 SIMULACIÓN: no se tocó nada en Canvas.")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'curso')} falló (hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'curso')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_accion_lti(accion: str, herramienta: HerramientaLTI,
                        filas: Sequence[dict], simular: bool,
                        errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Acción", "valor": accion},
        {"indicador": "Herramienta", "valor": herramienta.nombre},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Cursos procesados", "valor": len(filas)},
        {"indicador": "Cambiados" if not simular else "Cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Sin cambio", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Fallidos", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── Sesión y menú ────────────────────────────────────────────────────────

class Sesion:
    """Mantiene el inventario descargado para no volver a pedirlo por informe.

    Los dos informes salen de los mismos datos: bajarlos una vez y generarlos
    seguidos cuesta la mitad de cuota de API que hacerlo por separado.
    """

    def __init__(self, client: CanvasClient, term_ids: Sequence[str]):
        self.client = client
        self.term_ids = list(term_ids)
        self._inventario: Optional[Inventario] = None

    @property
    def descargado(self) -> bool:
        return self._inventario is not None

    def datos(self) -> Inventario:
        if self._inventario is None:
            self._inventario = descargar(self.client, self.term_ids)
        return self._inventario

    def refrescar(self) -> None:
        self._inventario = None

    def refrescar_y_avisar(self) -> None:
        self.refrescar()
        print(Fore.GREEN + "\n✅ Cursos descartados: el próximo informe "
                           "los vuelve a descargar de Canvas.")


MARCA_PENDIENTE = "· (pendiente)"


@dataclass(frozen=True)
class Opcion:
    """Una entrada de menú: lo que se lee y lo que hace al elegirla.

    Sin `accion` es una función todavía por construir. Se muestra igual, y
    marcada: el menú es también el mapa de lo que este script va a cubrir, y
    esconder lo que falta deja al usuario sin saber qué está previsto ni
    dónde va a aparecer.
    """
    etiqueta: str
    accion: Optional[Callable[[], Any]] = None

    @property
    def pendiente(self) -> bool:
        return self.accion is None

    @property
    def texto(self) -> str:
        return f"{self.etiqueta}  {MARCA_PENDIENTE}" if self.pendiente else self.etiqueta


@dataclass(frozen=True)
class Grupo:
    """Una rama del menú principal y lo que cuelga de ella."""
    etiqueta: str
    titulo: str
    opciones: List[Opcion]

    @property
    def texto(self) -> str:
        """La etiqueta con la cuenta de lo hecho, p. ej. '(1 de 3)'.

        Se ve desde el menú principal cuánto queda por construir en cada
        rama, sin tener que entrar en ella."""
        listas = sum(1 for o in self.opciones if not o.pendiente)
        if listas == len(self.opciones):
            return self.etiqueta
        return f"{self.etiqueta}  ({listas} de {len(self.opciones)})"


def menu_principal(grupos: Sequence[Grupo],
                   extras: Sequence[Opcion] = ()) -> List[Opcion]:
    """Una opción por rama del árbol, más los extras.

    Se muestran TODAS las ramas, también las que aún no tienen ninguna
    función construida. El árbol declarado es el acuerdo de dónde va a entrar
    cada cosa (ver EL ÁRBOL DEL MENÚ arriba), y sirve de poco si el único
    sitio donde se puede consultar es el código.
    """
    ramas = [
        # `g=g` no es adorno: sin el argumento por defecto, las lambdas
        # comparten la variable del bucle y todas acabarían abriendo el
        # último grupo.
        Opcion(grupo.texto, lambda g=grupo: recorrer_menu(g.titulo, g.opciones))
        for grupo in grupos
    ]
    return ramas + list(extras)


def recorrer_menu(encabezado: Union[str, Callable[[], str]],
                  opciones: Sequence[Opcion],
                  etiqueta_salida: str = "⬅️  Volver") -> None:
    """Muestra un menú y ejecuta lo elegido, hasta que se pida salir.

    El script crece por acumulación de funciones sobre las mismas aulas, así
    que los menús se declaran como datos (listas de Opcion) y se anidan
    pasando `recorrer_menu` como acción de una opción. Agregar una función es
    añadir una línea a la lista que le corresponde, no otro `elif` a una
    cadena que ya no cabe en pantalla.

    La salida se añade sola y siempre de última: ningún menú tiene que
    acordarse de ponerla y su número es predecible en todos. El encabezado
    puede ser un callable para que refleje el estado del momento (si los
    cursos ya están descargados, por ejemplo).
    """
    while True:
        texto = encabezado() if callable(encabezado) else encabezado
        etiquetas = [o.texto for o in opciones] + [etiqueta_salida]
        indice = int(elegir_opcion(texto, etiquetas)) - 1
        if indice == len(opciones):
            return

        elegida = opciones[indice]
        if elegida.pendiente:
            print(Fore.YELLOW + f"\n🚧 '{elegida.etiqueta}' todavía no está construida. "
                                "Aparece en el menú porque ya tiene sitio asignado.")
            continue
        elegida.accion()


def _generar(accion) -> None:
    """Ejecuta un informe sin que un fallo se lleve por delante la sesión.

    Un Ctrl+C durante una descarga larga, o un Excel abierto en otra ventana,
    son situaciones normales: vuelven al menú en vez de terminar el script y
    obligar a bajarlo todo otra vez. KeyboardInterrupt se nombra aparte
    porque 'except Exception' no lo ve.
    """
    try:
        accion()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n⏹️  Cancelado. No se generó el informe; vuelves al menú.")
    except CanvasAPIError as e:
        print(Fore.RED + f"\n❌ La API de Canvas falló y el informe no se generó: {e}")
    except PermissionError as e:
        print(Fore.RED + f"\n❌ No se pudo escribir el Excel: {e}")
        print(Fore.WHITE + "   ¿Tienes el archivo abierto? Ciérralo y vuelve a intentar.")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado generando el informe: "
                         f"{type(e).__name__}: {e}")


def main() -> None:
    if not config.validate():
        sys.exit(1)

    titulo("🌱 Canvas LMS — Inventario de Aulas Máster")

    term_ids = terms_configurados()
    print(Fore.WHITE + f"Periodos de Canvas a inventariar: {', '.join(term_ids)}")
    print(Fore.WHITE + "Un aula máster activa es la que tiene ID SIS "
                       "'<CÓDIGO>-000000' (p. ej. TIC-52650-000000).")

    client = CanvasClient(timeout=TIMEOUT_HTTP)
    sesion = Sesion(client, term_ids)

    # El árbol completo. Las opciones sin acción son las que faltan por
    # construir: se muestran marcadas para que el menú sea también el mapa de
    # lo previsto y de dónde va a entrar cada cosa.
    grupos = [
        Grupo("📚 Catálogo de aulas — qué aulas hay y cuáles cumplen",
              "📚 Catálogo de aulas", [
                  Opcion("📋 Inventario completo de los periodos (todos los cursos)",
                         lambda: _generar(lambda: generar_inventario_completo(sesion.datos()))),
                  Opcion("🌱 Solo las Aulas Máster activas (ID SIS -000000)",
                         lambda: _generar(lambda: generar_informe_activas(sesion.datos()))),
                  Opcion("🏷️  Nombres del aula"),
              ]),
        Grupo("⚙️  Configuración del aula — cómo está montada",
              "⚙️  Configuración del aula", [
                  Opcion("🔧 Configuraciones del curso",
                         lambda: recorrer_menu("🔧 Configuraciones del curso", [
                             Opcion("📋 Informe de configuraciones"),
                             Opcion("🚦 Publicar aulas  ✏️ ESCRIBE EN CANVAS",
                                    lambda: _generar(lambda: ejecutar_publicacion(
                                        client, sesion.datos(), EVENTO_PUBLICAR))),
                             Opcion("🚦 Despublicar aulas  ✏️ ESCRIBE EN CANVAS",
                                    lambda: _generar(lambda: ejecutar_publicacion(
                                        client, sesion.datos(), EVENTO_DESPUBLICAR))),
                             Opcion("🎯 SpeedGrader: activar filtro por grupo  ✏️ ESCRIBE",
                                    lambda: _generar(lambda: ejecutar_ajuste(
                                        client, sesion.datos(), ajuste_speedgrader(True)))),
                             Opcion("🎯 SpeedGrader: desactivar filtro por grupo  ✏️ ESCRIBE",
                                    lambda: _generar(lambda: ejecutar_ajuste(
                                        client, sesion.datos(), ajuste_speedgrader(False)))),
                             Opcion("📢 Anuncios recientes en la portada  ✏️ ESCRIBE",
                                    lambda: menu_anuncios(client, sesion)),
                         ])),
                  Opcion("🧰 Herramientas del profesor: Validación de módulo",
                         lambda: menu_lti(client, sesion, VALIDACION_MODULO)),
                  Opcion("🔐 Permisos"),
              ]),
        Grupo("📦 Contenidos — qué recursos tiene cada aula",
              "📦 Contenidos de las aulas", [
                  Opcion("🎮 Simuladores (LTI PLEXIN)",
                         lambda: _generar(lambda: generar_informe_simuladores(
                             client, sesion.datos()))),
                  Opcion("📚 E-Books",
                         lambda: _generar(lambda: generar_informe_ebooks(
                             client, sesion.datos()))),
                  Opcion("📝 Actividades"),
                  Opcion("📥 Importación de contenidos"),
              ]),
        Grupo("👥 Usuarios — quién está dentro del aula",
              "👥 Usuarios", [
                  Opcion("👤 Usuarios matriculados"),
              ]),
        Grupo("📣 Comunicación — anuncios y foros",
              "📣 Comunicación", [
                  Opcion("📢 Anuncios"),
                  Opcion("💬 Foros"),
              ]),
    ]

    extras = [Opcion("🔄 Refrescar los cursos desde Canvas", sesion.refrescar_y_avisar)]

    def encabezado() -> str:
        estado = "en memoria" if sesion.descargado else "sin descargar"
        return f"🧭 Menú principal — periodos {', '.join(term_ids)} · cursos {estado}"

    recorrer_menu(encabezado, menu_principal(grupos, extras), etiqueta_salida="🚪 Salir")
    print(Fore.YELLOW + "\n👋 Hasta pronto.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

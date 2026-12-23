#!/usr/bin/env python3
"""Matrícula de usuarios en cursos identificados por su NRC.

El caso de uso: llega una solicitud que dice "matricular al estudiante con
PIDM 496338 en los NRC 10190 y 10191". Ni el PIDM ni el NRC son ids de
Canvas, así que hasta ahora había que traducirlos a mano — buscar el usuario,
buscar cada curso, copiar el id de la URL — antes de poder usar el script de
matriculación masiva. Este script hace esa traducción y matricula.

CÓMO SE ENCUENTRA UN CURSO POR SU NRC
    El NRC es el último tramo del sis_course_id:

        ART-41318-202660-B1-10190
        └ código ┘ └ingreso┘ └bloque┘ └NRC┘

    Un NRC SOLO no identifica un curso: se reutiliza cada periodo. El NRC
    10190 existe en 2020-2, en 2024-1 y en 202660-B1, con asignaturas
    distintas. Por eso la búsqueda (`accounts/:id/courses?search_term=`, que
    también mira dentro del sis_course_id) devuelve varios candidatos y el
    operador confirma cuál es.

    De esos candidatos solo se listan los de periodos del ÚLTIMO AÑO, con los
    vigentes arriba: para el 10190 son 7 de 20, y los otros 13 son historia de
    2020 a mediados de 2025 sobre la que nadie va a pedir una matrícula. Los
    escondidos siguen a un paso de distancia, en una opción del mismo menú,
    para la solicitud rara sobre un periodo ya cerrado.

    La coincidencia se valida con `nrc_de()` y no con "contiene": buscar
    "10190" también trae cursos cuyo código de materia lleva esos dígitos en
    otra posición, y matricular ahí sería meter a alguien en otra asignatura.

ROLES
    Este token no puede listar los roles de la cuenta (403 en
    accounts/:id/roles, verificado también en la subcuenta y en el endpoint
    de un rol suelto). Se intenta igual en cada corrida —el día que concedan
    el permiso, el menú pasa a ser el catálogo real sin tocar el código— y
    mientras tanto se cae al catálogo de ROLES_CONOCIDOS, cuyos ids están
    verificados contra matrículas existentes. Siempre queda la salida de
    escribir un role_id a mano.

MODOS
    1. Individual — PIDM o correo y uno o varios NRC por consola.
    2. Masivo     — un archivo con una fila por usuario (ver COLUMNAS_ARCHIVO).

    Los dos resuelven todo primero, muestran el plan completo y solo tocan
    Canvas después de una confirmación: una matrícula equivocada le abre a un
    estudiante un curso que no es el suyo, y deshacerlo es otro trámite.
"""

import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pandas as pd
from colorama import Fore, Style, init

# parents[3] = raíz del proyecto (scripts/03_users/01_enrollments está a 3 niveles).
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit.io_utils import carpeta_script
from canvas_toolkit import CanvasAPIError, CanvasClient, config
from canvas_toolkit.asignaturas import nrc_de
from canvas_toolkit.cli import (
    BAR, confirmar, elegir_opcion, extraer_nombre_curso, preguntar_modo, titulo,
)
from canvas_toolkit.io_utils import generate_timestamp, get_output_dir, save_excel
from canvas_toolkit.terms import cargar_terms

# La consola de Windows no siempre viene en UTF-8 (y al redirigir la salida a
# un archivo llega en cp1252): sin esto, el primer emoji del banner tumba el
# script con UnicodeEncodeError. Va antes de colorama, que se queda con una
# referencia al stream tal como esté al inicializarse.
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

init(autoreset=True)


# ==================== CONFIGURACIÓN ====================

ARCHIVO_MASIVO = carpeta_script(__file__) / "matriculas_nrc.xlsx"

# Cuanto se mira hacia adelante al marcar un periodo como vigente: un curso
# del bloque que empieza en tres semanas ya existe en Canvas y ya recibe
# matriculas, asi que debe salir arriba en la lista de candidatos.
DIAS_ANTICIPACION = 30

# Hasta dónde llega "el último año" al listar los cursos de un NRC. El mismo
# NRC existe desde 2020 y esas veinte líneas de historia no son candidatos
# reales: una solicitud de matrícula es siempre sobre un periodo reciente.
DIAS_ULTIMO_ANIO = 365

# Nombres aceptados por columna del archivo masivo, comparados en minúscula y
# sin espacios extra. Quien arma el archivo lo escribe a mano y el encabezado
# cambia más seguido de lo que uno quisiera.
COLUMNAS_ARCHIVO = {
    "pidm":   ("pidm", "sis_user_id", "sis_id", "id_user"),
    "correo": ("correo", "email", "correo institucional", "mail"),
    "nrc":    ("nrc", "nrcs", "nrc's", "crn"),
    "rol":    ("rol", "role", "perfil"),
}


@dataclass(frozen=True)
class Rol:
    """Un rol de matrícula: el id que entiende Canvas y su nombre visible."""
    id: int
    nombre: str

    def __str__(self) -> str:
        return f"{self.nombre} (role_id {self.id})"


# Catálogo de respaldo. Los ids NO son inventados: salen de matrículas reales
# de esta instancia (3 y 4 se ven en cualquier curso; 35 lo usa
# canvas_toolkit.operador; 7 lo usa el script de pares académicos). Si algún
# día se abre accounts/:id/roles, este catálogo deja de usarse solo.
ROLES_CONOCIDOS = (
    Rol(3,  "Estudiante"),
    Rol(4,  "Docente"),
    Rol(7,  "Observador"),
    Rol(35, "Operador"),
)

# Estados de matrícula que cuentan como "ya está dentro". 'invited' entra en
# la lista a propósito: la invitación sin aceptar ya ocupa el cupo y volver a
# matricular no la arregla.
ESTADOS_OCUPADOS = ("active", "invited")


# ==================== ROLES ====================

def roles_disponibles(client: CanvasClient) -> Tuple[List[Rol], str]:
    """Los roles para el menú y de dónde salieron.

    Se intenta el catálogo real de la cuenta; con este token responde 403 y el
    cliente devuelve None, así que se cae a ROLES_CONOCIDOS. Se devuelve
    también el origen para decirlo en pantalla: quien opera tiene que saber si
    está viendo la lista real o la de respaldo."""
    # Se usa request() y no get(): con get(), el 403 esperado se registra como
    # ERROR en el log y el arranque normal del script parece una falla.
    try:
        respuesta = client.request(
            "GET", f"accounts/{config.CANVAS_ACCOUNT_ID}/roles",
            params={"per_page": 100, "state[]": "active"},
        )
        catalogo = respuesta.json() if respuesta.status_code == 200 else None
    except Exception:
        catalogo = None

    roles = []
    for entrada in catalogo or []:
        # Solo roles de curso: los de cuenta (AccountMembership) no sirven
        # para matricular y solo ensuciarían el menú.
        if entrada.get("base_role_type") == "AccountMembership":
            continue
        try:
            roles.append(Rol(int(entrada["id"]), str(entrada.get("label") or entrada["id"])))
        except (KeyError, TypeError, ValueError):
            continue

    if roles:
        return roles, "catálogo de la cuenta"
    return list(ROLES_CONOCIDOS), "catálogo local (la API no permite listarlos con este token)"


def pedir_rol(roles: Sequence[Rol], origen: str) -> Optional[Rol]:
    """Menú de roles con salida manual por role_id. None si se cancela."""
    print(Fore.CYAN + f"\n🎭 Rol con el que se matriculará  —  {origen}")
    opciones = [str(rol) for rol in roles] + ["Otro role_id (lo escribo a mano)"]
    eleccion = int(elegir_opcion("Roles disponibles:", opciones))

    if eleccion <= len(roles):
        return roles[eleccion - 1]

    crudo = input(Fore.YELLOW + "\nrole_id: " + Style.RESET_ALL).strip()
    if not crudo.isdigit():
        print(Fore.RED + "❌ El role_id debe ser un número.")
        return None
    return Rol(int(crudo), f"role_id {crudo}")


def resolver_rol(nombre: str, roles: Sequence[Rol]) -> Optional[Rol]:
    """El rol que nombra una celda del archivo: su nombre o su id.

    Se compara en minúscula y sin espacios de más porque en el archivo se
    escribe 'estudiante', 'Estudiante ' y 'ESTUDIANTE' con la misma
    intención."""
    clave = " ".join(str(nombre or "").split()).lower()
    if not clave:
        return None
    if clave.isdigit():
        return next((r for r in roles if r.id == int(clave)), Rol(int(clave), f"role_id {clave}"))
    return next((r for r in roles if r.nombre.lower() == clave), None)


# ==================== USUARIOS ====================

def _texto(valor) -> str:
    """Celda a texto limpio. No sirve `str(valor or "")`: una celda vacía de
    Excel llega como NaN, que es un float TRUTHY, y ese atajo la convertiría
    en el texto 'nan'."""
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    texto = str(valor).strip()
    # El PIDM 496338 llega como '496338.0' cuando pandas convierte la columna
    # a float por una sola celda vacía; buscado así, Canvas no lo encuentra.
    if texto.endswith(".0") and texto[:-2].isdigit():
        return texto[:-2]
    return texto


def buscar_usuario(client: CanvasClient, identificador: str,
                   cache: Dict[str, Optional[dict]]) -> Tuple[Optional[dict], str]:
    """El usuario de Canvas a partir de su PIDM o de su correo.

    Los dos lookups son exactos (users/sis_user_id: y users/sis_login_id:) y
    no búsquedas por search_term: la coincidencia parcial devuelve
    'desmorenol@…' cuando se busca 'smorenol@…', y matricular al primero de la
    lista es matricular a otra persona.

    Devuelve (usuario, motivo). El motivo solo tiene texto cuando no se
    encontró, para poder decir en el reporte qué se intentó."""
    identificador = _texto(identificador)
    if not identificador:
        return None, "identificador vacío"
    if identificador in cache:
        usuario = cache[identificador]
        return usuario, "" if usuario else "no encontrado en Canvas"

    if "@" in identificador:
        usuario = client.get_by_sis_login_id(identificador)
        etiqueta = f"correo {identificador}"
    elif identificador.isdigit():
        usuario = client.get_by_sis_user_id(identificador)
        etiqueta = f"PIDM {identificador}"
    else:
        # Ni un correo ni un número: se prueban los dos lookups antes de
        # rendirse, porque un login institucional no siempre lleva arroba.
        usuario = (client.get_by_sis_login_id(identificador)
                   or client.get_by_sis_user_id(identificador))
        etiqueta = f"identificador {identificador}"

    cache[identificador] = usuario
    return usuario, "" if usuario else f"{etiqueta}: no encontrado en Canvas"


# ==================== CURSOS POR NRC ====================

def _terms_vigentes() -> Dict[int, str]:
    """{id de término en Canvas → INGRESO} de los periodos vigentes.

    Vigente aquí es "las clases todavía no terminaron y empiezan dentro del
    próximo mes". No se usa seleccionar_periodos_vigentes() de canvas_toolkit
    porque ese mira solo la fecha de INICIO (hasta DIAS_RETROSPECTIVA atrás),
    pensado para crear cursos: un bloque de posgrado que arrancó hace dos
    meses y sigue en clase quedaría fuera, y es justo donde caen las
    solicitudes de matrícula tardía.

    Sirve para ordenar y etiquetar los candidatos de un NRC. Si el CSV de
    periodos no está o viene raro, se devuelve vacío: el script sigue
    funcionando, solo que sin la marca '(vigente)'."""
    try:
        df = cargar_terms()
    except Exception:
        return {}

    hoy = pd.Timestamp.now().normalize()
    inicio = pd.to_datetime(df["INICIO DE CLASES"], errors="coerce")
    fin = pd.to_datetime(df["FIN DE CLASES"], errors="coerce")
    term_ids = pd.to_numeric(df["ID TERM CANVAS"], errors="coerce")

    vigentes = (term_ids.notna() & fin.notna() & (fin >= hoy)
                & (inicio <= hoy + timedelta(days=DIAS_ANTICIPACION)))
    return {int(term_id): str(ingreso).strip()
            for term_id, ingreso in zip(term_ids[vigentes], df.loc[vigentes, "INGRESO"])}


def buscar_cursos_por_nrc(client: CanvasClient, nrc: str,
                          vigentes: Dict[int, str]) -> List[dict]:
    """Los cursos cuyo sis_course_id termina en ese NRC, los vigentes primero.

    Una sola llamada de búsqueda por NRC (search_term mira dentro del ID SIS),
    en vez de listar los ~1.200 cursos de cada periodo para encontrar uno.
    El filtro final lo hace nrc_de(): search_term hace coincidencia parcial y
    trae también cursos donde esos dígitos caen en otra parte del ID."""
    encontrados = list(client.paginate(
        f"accounts/{config.CANVAS_ACCOUNT_ID}/courses",
        params={"search_term": nrc, "per_page": 100, "include[]": "term"},
        operation=f"Buscar cursos con NRC {nrc}",
    ))
    cursos = [c for c in encontrados if nrc_de(c) == nrc]

    def orden(curso: dict) -> Tuple[int, int]:
        # Vigentes arriba; dentro de cada grupo, el término más reciente primero.
        return (0 if _term_id(curso) in vigentes else 1, -_term_id(curso))

    return sorted(cursos, key=orden)


def _term_id(curso: dict) -> int:
    """El id de término del curso, o 0 si viene sin él."""
    return int((curso.get("term") or {}).get("id") or 0)


def _fecha_term(term: dict, campo: str) -> Optional[datetime]:
    """Una fecha del término (start_at / end_at) como datetime con zona, o None.

    Canvas las entrega en ISO con 'Z'; fromisoformat no acepta esa Z hasta
    Python 3.11, y el script tiene que correr también en los equipos que
    todavía van con la 3.10 del instalador viejo."""
    crudo = _texto(term.get(campo))
    if not crudo:
        return None
    try:
        return datetime.fromisoformat(crudo.replace("Z", "+00:00"))
    except ValueError:
        return None


def es_del_ultimo_anio(curso: dict, ahora: Optional[datetime] = None) -> bool:
    """True si el periodo del curso cae dentro del último año.

    El criterio es la fecha de FIN de clases: un periodo que terminó hace tres
    meses sigue siendo del último año (todavía llegan solicitudes suyas), y uno
    que aún no termina —el vigente y el que viene— lo es siempre, porque su fin
    está en el futuro. Mirar el inicio en cambio dejaría fuera un bloque largo
    que arrancó hace catorce meses y sigue en clase.

    Los términos de esta instancia traen las dos fechas, pero si faltaran se
    recurre al inicio y, sin ninguna, el curso se conserva: esconder un
    candidato porque su término está mal capturado es peor que mostrarlo."""
    ahora = ahora or datetime.now(timezone.utc)
    limite = ahora - timedelta(days=DIAS_ULTIMO_ANIO)
    term = curso.get("term") or {}
    referencia = _fecha_term(term, "end_at") or _fecha_term(term, "start_at")
    return referencia is None or referencia >= limite


def describir_curso(curso: dict, vigentes: Dict[int, str]) -> str:
    """Una línea con lo que hace falta para reconocer el curso a ojo."""
    term = curso.get("term") or {}
    term_id = _term_id(curso)
    periodo = vigentes.get(term_id) or _texto(term.get("name")) or f"term-{term_id}"
    marca = " (vigente)" if term_id in vigentes else ""
    return (f"{_texto(curso.get('sis_course_id')) or '(sin ID SIS)'}  |  {periodo}{marca}  |  "
            f"{extraer_nombre_curso(curso.get('name', ''))}  |  id {curso['id']}")


def elegir_curso(client: CanvasClient, nrc: str, vigentes: Dict[int, str],
                 cache: Dict[str, Optional[dict]],
                 interactivo: bool = True) -> Tuple[Optional[dict], str]:
    """El curso de un NRC. Con varios candidatos, decide el operador.

    El caché es por NRC y por corrida: en un archivo masivo el mismo NRC
    aparece en muchas filas y no tiene sentido volver a buscarlo ni volver a
    preguntar cuál era.

    Con interactivo=False (no debería pasar hoy, pero deja la puerta abierta a
    una corrida desatendida) un NRC ambiguo se rechaza en vez de adivinar."""
    if nrc in cache:
        curso = cache[nrc]
        return curso, "" if curso else f"NRC {nrc}: sin curso"

    candidatos = buscar_cursos_por_nrc(client, nrc, vigentes)

    if not candidatos:
        cache[nrc] = None
        return None, f"NRC {nrc}: ningún curso con ese NRC"

    if len(candidatos) == 1:
        cache[nrc] = candidatos[0]
        return candidatos[0], ""

    if not interactivo:
        cache[nrc] = None
        return None, f"NRC {nrc}: {len(candidatos)} cursos posibles, hace falta elegir"

    # Un NRC lleva veinte años reutilizándose, así que la lista completa son
    # veinte líneas de las que solo una o dos importan. Se muestran solo los
    # periodos del último año; el resto queda detrás de una opción, para el
    # caso raro de una solicitud sobre un periodo ya cerrado.
    visibles = [c for c in candidatos if es_del_ultimo_anio(c)]
    ocultos = [c for c in candidatos if c not in visibles]

    if not visibles:
        # Sin nada reciente no hay nada que acotar: esconder los únicos
        # candidatos que existen dejaría al operador con un menú vacío.
        visibles, ocultos = candidatos, []
        print(Fore.YELLOW + f"\n🔎 NRC {nrc} — {len(candidatos)} cursos con ese NRC, "
                            f"ninguno del último año")
    else:
        print(Fore.YELLOW + f"\n🔎 NRC {nrc} — {len(visibles)} curso(s) del último año "
                            f"(de {len(candidatos)} con ese NRC)")

    mostrar_todos = False
    while True:
        lista = candidatos if mostrar_todos else visibles
        opciones = [describir_curso(c, vigentes) for c in lista]
        if ocultos and not mostrar_todos:
            opciones.append(f"Ver los {len(ocultos)} cursos de periodos anteriores "
                            f"al último año")
        opciones.append("Ninguno / omitir este NRC")

        eleccion = int(elegir_opcion(f"¿Cuál es el curso del NRC {nrc}?", opciones))

        if eleccion <= len(lista):
            cache[nrc] = lista[eleccion - 1]
            return cache[nrc], ""
        if ocultos and not mostrar_todos and eleccion == len(lista) + 1:
            mostrar_todos = True
            continue

        cache[nrc] = None
        return None, f"NRC {nrc}: omitido por el operador"


def leer_nrcs(texto: str) -> List[str]:
    """Los NRC de una celda o de una línea de consola.

    Se acepta '10190, 10191', '10190 10191' y '10190;10191' porque el dato se
    copia de correos y de Excel, donde el separador lo pone quien escribe. Se
    conserva el orden y se quitan repetidos."""
    # _texto y no str(): una celda vacía de Excel llega como NaN y str() la
    # convertiría en el literal 'nan', que después se avisa como NRC inválido
    # en cada fila en blanco del final del archivo.
    crudo = _texto(texto)
    nrcs, vistos = [], set()
    for token in crudo.replace(";", ",").replace("/", ",").replace("|", ",").split(","):
        for pieza in token.split():
            limpio = _texto(pieza)
            if not limpio:
                continue
            if not limpio.isdigit():
                print(Fore.YELLOW + f"   ⚠️  '{limpio}' no parece un NRC (solo dígitos) — se ignora")
                continue
            if limpio not in vistos:
                vistos.add(limpio)
                nrcs.append(limpio)
    return nrcs


# ==================== MATRÍCULA ====================

def matricula_previa(client: CanvasClient, course_id: int, user_id: int) -> List[dict]:
    """Las matrículas que el usuario ya tiene en el curso (activas o invitado).

    Se consulta antes de crear nada: repetir una matrícula que ya existe no
    rompe Canvas, pero ensucia el reporte y hace creer que se hizo un trabajo
    que no se hizo."""
    return client.get(
        f"courses/{course_id}/enrollments",
        params={"user_id": user_id, "state[]": list(ESTADOS_OCUPADOS), "per_page": 100},
        operation=f"Consultar matrícula previa del usuario {user_id} en el curso {course_id}",
    ) or []


def matricular(client: CanvasClient, course_id: int, user_id: int, rol: Rol) -> dict:
    """Crea la matrícula en estado activo. Devuelve la matrícula creada.

    - `enrollment_state=active` y no la invitación por defecto: una invitación
      sin aceptar no da acceso al curso, que es justo lo que se viene a
      resolver.
    - `notify=false`: en un lote, cada matrícula dispararía un correo de
      'te han añadido a un curso'."""
    respuesta = client.post(
        f"courses/{course_id}/enrollments",
        data={
            "enrollment[user_id]": user_id,
            "enrollment[role_id]": rol.id,
            "enrollment[enrollment_state]": "active",
            "enrollment[notify]": "false",
        },
        operation=f"Matricular usuario {user_id} en el curso {course_id} como {rol.nombre}",
    )
    if not respuesta or not respuesta.get("id"):
        raise CanvasAPIError(
            endpoint=f"courses/{course_id}/enrollments",
            operation="Matricular",
            body="Canvas no devolvió la matrícula creada",
        )
    return respuesta


# ==================== PLAN ====================

@dataclass
class Operacion:
    """Una matrícula por hacer, ya resuelta contra Canvas."""
    fila: Optional[int]          # Fila del archivo, o None en el modo individual
    identificador: str
    usuario: dict
    nrc: str
    curso: dict
    rol: Rol
    # La matrícula que el usuario ya tenía en el curso: los role_id sirven para
    # decidir y la etiqueta para mostrar. Se comparan IDS y no nombres porque
    # el catálogo local dice 'Estudiante' y Canvas devuelve 'StudentEnrollment':
    # comparando texto, una matrícula existente pasaba desapercibida y se
    # volvía a crear.
    previa_role_ids: frozenset = frozenset()
    previa: Optional[str] = None

    @property
    def sis_curso(self) -> str:
        return _texto(self.curso.get("sis_course_id"))


def construir_plan(client: CanvasClient, solicitudes: Sequence[dict],
                   vigentes: Dict[int, str]) -> Tuple[List[Operacion], List[str]]:
    """Traduce las solicitudes a operaciones concretas.

    Una solicitud es {fila, identificador, nrcs, rol}. Todo lo que no se pueda
    resolver sale como error de texto y NO detiene el resto: en un archivo de
    treinta filas, una cédula mal escrita no puede dejar sin matricular a los
    otros veintinueve.

    Las lecturas se cachean por usuario y por NRC porque las solicitudes se
    repiten mucho entre filas."""
    cache_usuarios: Dict[str, Optional[dict]] = {}
    cache_cursos: Dict[str, Optional[dict]] = {}
    operaciones: List[Operacion] = []
    errores: List[str] = []

    for solicitud in solicitudes:
        fila = solicitud.get("fila")
        prefijo = f"Fila {fila}: " if fila else ""
        identificador = solicitud["identificador"]

        usuario, motivo = buscar_usuario(client, identificador, cache_usuarios)
        if not usuario:
            errores.append(f"{prefijo}{motivo}")
            continue

        if not solicitud["nrcs"]:
            errores.append(f"{prefijo}{identificador}: sin NRC válidos")
            continue

        for nrc in solicitud["nrcs"]:
            curso, motivo = elegir_curso(client, nrc, vigentes, cache_cursos)
            if not curso:
                errores.append(f"{prefijo}{motivo}")
                continue

            previas = matricula_previa(client, curso["id"], usuario["id"])
            roles_previos = frozenset(
                int(m["role_id"]) for m in previas if str(m.get("role_id") or "").isdigit())
            etiqueta_previa = ", ".join(sorted(
                {_texto(m.get("role")) for m in previas if _texto(m.get("role"))}))

            operaciones.append(Operacion(
                fila=fila, identificador=identificador, usuario=usuario,
                nrc=nrc, curso=curso, rol=solicitud["rol"],
                previa_role_ids=roles_previos, previa=etiqueta_previa or None,
            ))

    return operaciones, errores


def mostrar_plan(operaciones: Sequence[Operacion], errores: Sequence[str],
                 vigentes: Dict[int, str]) -> Tuple[List[Operacion], List[Operacion]]:
    """Imprime el plan agrupado por usuario y separa lo que ya está hecho.

    Devuelve (por_matricular, ya_matriculados). Una matrícula que ya existe
    con el mismo rol no se vuelve a crear; con OTRO rol sí se ofrece, porque
    Canvas admite varios roles a la vez y a veces es justo lo que se pide —
    pero queda a la vista en el plan antes de confirmar."""
    por_matricular, ya_estaban = [], []
    for operacion in operaciones:
        ya_con_ese_rol = operacion.rol.id in operacion.previa_role_ids
        (ya_estaban if ya_con_ese_rol else por_matricular).append(operacion)

    titulo("📋 PLAN")

    por_usuario: Dict[int, List[Operacion]] = {}
    for operacion in por_matricular:
        por_usuario.setdefault(operacion.usuario["id"], []).append(operacion)

    for operaciones_usuario in por_usuario.values():
        usuario = operaciones_usuario[0].usuario
        print(Fore.CYAN + f"\n  👤 {usuario.get('name')}  "
                          f"(PIDM {_texto(usuario.get('sis_user_id')) or '—'}, id {usuario['id']})")
        for operacion in operaciones_usuario:
            print(Fore.WHITE + f"     📥 NRC {operacion.nrc} → {describir_curso(operacion.curso, vigentes)}")
            print(Fore.WHITE + f"        rol: {operacion.rol}"
                  + (Fore.YELLOW + f"   ⚠️  ya matriculado como {operacion.previa}"
                     if operacion.previa else ""))

    if ya_estaban:
        print(Fore.YELLOW + f"\n  ⏭️  Ya matriculados con ese rol ({len(ya_estaban)}), se omiten:")
        for operacion in ya_estaban:
            print(Fore.YELLOW + f"     • {operacion.usuario.get('name')} — NRC {operacion.nrc} "
                                f"({operacion.sis_curso})")

    if errores:
        print(Fore.RED + f"\n  ❌ No se pudo resolver ({len(errores)}):")
        for error in errores:
            print(Fore.RED + f"     • {error}")

    print(Fore.CYAN + f"\n{BAR}")
    print(Fore.CYAN + f"  Total a matricular: {len(por_matricular)}  |  "
                      f"omitidas: {len(ya_estaban)}  |  sin resolver: {len(errores)}")
    return por_matricular, ya_estaban


# ==================== EJECUCIÓN ====================

def aplicar(client: CanvasClient, operaciones: Sequence[Operacion],
            dry_run: bool) -> List[dict]:
    """Ejecuta el plan y devuelve una fila de resultado por operación."""
    resultados = []
    total = len(operaciones)

    for numero, operacion in enumerate(operaciones, start=1):
        etiqueta = (f"[{numero}/{total}] {operacion.usuario.get('name')} → "
                    f"NRC {operacion.nrc} ({operacion.sis_curso})")

        if dry_run:
            print(Fore.MAGENTA + f"  🧪 [SIMULADO] {etiqueta} como {operacion.rol.nombre}")
            resultados.append(_fila_resultado(operacion, "Simulado", ""))
            continue

        try:
            matricula = matricular(client, operacion.curso["id"],
                                   operacion.usuario["id"], operacion.rol)
            print(Fore.GREEN + f"  ✅ {etiqueta} — matrícula {matricula['id']}")
            resultados.append(_fila_resultado(operacion, "Éxito", f"enrollment {matricula['id']}"))
        except CanvasAPIError as e:
            print(Fore.RED + f"  ❌ {etiqueta} — {e}")
            resultados.append(_fila_resultado(operacion, "Fallo", str(e)))

    return resultados


def _fila_resultado(operacion: Operacion, estado: str, detalle: str) -> dict:
    usuario = operacion.usuario
    term = operacion.curso.get("term") or {}
    return {
        "Fila": operacion.fila or "",
        "Identificador": operacion.identificador,
        "Usuario": usuario.get("name"),
        "PIDM": _texto(usuario.get("sis_user_id")),
        "Canvas user_id": usuario["id"],
        "NRC": operacion.nrc,
        "ID SIS curso": operacion.sis_curso,
        "Curso": extraer_nombre_curso(operacion.curso.get("name", "")),
        "Canvas course_id": operacion.curso["id"],
        "Periodo": _texto(term.get("name")),
        "Rol": operacion.rol.nombre,
        "role_id": operacion.rol.id,
        "Matrícula previa": operacion.previa or "",
        "Resultado": estado,
        "Detalle": detalle,
    }


def guardar_reporte(resultados: Sequence[dict], dry_run: bool) -> Optional[Path]:
    """Deja el resultado en data/01_enrollments/, como los demás scripts."""
    if not resultados:
        return None
    sufijo = "_simulado" if dry_run else ""
    destino = get_output_dir(__file__) / f"matriculas_nrc_{generate_timestamp()}{sufijo}.xlsx"
    save_excel(list(resultados), destino, sheet_name="Resultados")
    return destino


def ejecutar_solicitudes(client: CanvasClient, solicitudes: Sequence[dict],
                         vigentes: Dict[int, str], dry_run: bool) -> None:
    """El tramo común a los dos modos: resolver, mostrar, confirmar, aplicar."""
    if not solicitudes:
        print(Fore.YELLOW + "\n⚠️  No hay nada que procesar.")
        return

    print(Fore.CYAN + "\n🔎 Resolviendo usuarios y cursos…")
    operaciones, errores = construir_plan(client, solicitudes, vigentes)
    por_matricular, _ = mostrar_plan(operaciones, errores, vigentes)

    if not por_matricular:
        print(Fore.YELLOW + "\n⚠️  No queda ninguna matrícula por hacer.")
        return

    modo = "🧪 SIMULACIÓN" if dry_run else "🚀 EJECUCIÓN REAL"
    if not confirmar(f"\n❓ {modo}: ¿confirmas estas {len(por_matricular)} matrículas?"):
        print(Fore.YELLOW + "Cancelado, no se tocó nada.")
        return

    print()
    resultados = aplicar(client, por_matricular, dry_run)

    exitos = sum(1 for r in resultados if r["Resultado"] in ("Éxito", "Simulado"))
    print(Fore.CYAN + f"\n{BAR}")
    print(Fore.CYAN + f"  Matrículas realizadas: {exitos}/{len(resultados)}")
    reporte = guardar_reporte(resultados, dry_run)
    if reporte:
        print(Fore.GREEN + f"  📄 Reporte: {reporte}")


# ==================== MODO INDIVIDUAL ====================

def flujo_individual(client: CanvasClient, roles: Sequence[Rol], origen_roles: str,
                     vigentes: Dict[int, str], dry_run: bool) -> None:
    titulo("🎓 MATRÍCULA INDIVIDUAL POR NRC")

    identificador = input(Fore.YELLOW + "\n👤 PIDM o correo del usuario: " + Style.RESET_ALL).strip()
    if not identificador:
        print(Fore.RED + "❌ Se necesita el PIDM o el correo.")
        return

    crudo = input(Fore.YELLOW + "📘 NRC (uno o varios, separados por coma): " + Style.RESET_ALL)
    nrcs = leer_nrcs(crudo)
    if not nrcs:
        print(Fore.RED + "❌ No se leyó ningún NRC válido.")
        return

    rol = pedir_rol(roles, origen_roles)
    if not rol:
        return

    ejecutar_solicitudes(client, [{
        "fila": None, "identificador": identificador, "nrcs": nrcs, "rol": rol,
    }], vigentes, dry_run)


# ==================== MODO MASIVO ====================

def _mapear_columnas(encabezados) -> Dict[str, str]:
    """Encabezados reales → nombre canónico, con los alias de COLUMNAS_ARCHIVO."""
    normalizados = {" ".join(str(h).lower().split()): h for h in encabezados}
    mapa = {}
    for canonico, alias in COLUMNAS_ARCHIVO.items():
        real = next((normalizados[a] for a in alias if a in normalizados), None)
        if real is not None:
            mapa[canonico] = real
    return mapa


def leer_archivo(ruta: Path, roles: Sequence[Rol],
                 rol_default: Rol) -> Tuple[List[dict], List[str]]:
    """Lee el archivo masivo y devuelve (solicitudes, errores).

    Formato: una fila por usuario, con PIDM o CORREO (basta uno de los dos) y
    la columna NRC, que admite varios separados por coma. La columna ROL es
    opcional: sin ella se usa el rol elegido en el menú, que es el caso normal
    —un archivo suele ser 'estos estudiantes a estos cursos'—."""
    if not ruta.is_file():
        return [], [f"No se encontró el archivo: {ruta}"]

    try:
        df = pd.read_excel(ruta) if ruta.suffix.lower() in (".xlsx", ".xlsm", ".xls") \
            else pd.read_csv(ruta)
    except Exception as e:
        return [], [f"No se pudo leer {ruta.name}: {e}"]

    columnas = _mapear_columnas(df.columns)
    if "nrc" not in columnas:
        return [], [f"{ruta.name} no tiene columna NRC "
                    f"(nombres aceptados: {', '.join(COLUMNAS_ARCHIVO['nrc'])})"]
    if "pidm" not in columnas and "correo" not in columnas:
        return [], [f"{ruta.name} necesita al menos una columna PIDM o CORREO"]

    solicitudes, errores = [], []
    for posicion, fila in enumerate(df.to_dict("records"), start=2):
        # El PIDM manda cuando están las dos columnas: es el identificador
        # estable, mientras que el correo cambia si al estudiante le
        # reasignan el login.
        identificador = (_texto(fila.get(columnas.get("pidm")))
                         or _texto(fila.get(columnas.get("correo"))))
        nrcs = leer_nrcs(fila.get(columnas["nrc"]))

        if not identificador and not nrcs:
            continue   # Fila en blanco: Excel deja muchas al final del archivo.
        if not identificador:
            errores.append(f"Fila {posicion}: sin PIDM ni correo")
            continue
        if not nrcs:
            errores.append(f"Fila {posicion}: {identificador} sin NRC válidos")
            continue

        rol = rol_default
        if "rol" in columnas:
            nombre_rol = _texto(fila.get(columnas["rol"]))
            if nombre_rol:
                rol = resolver_rol(nombre_rol, roles)
                if rol is None:
                    errores.append(f"Fila {posicion}: rol '{nombre_rol}' desconocido "
                                   f"(usa uno de: {', '.join(r.nombre for r in roles)} "
                                   f"o un role_id)")
                    continue

        solicitudes.append({"fila": posicion, "identificador": identificador,
                            "nrcs": nrcs, "rol": rol})

    return solicitudes, errores


def flujo_masivo(client: CanvasClient, roles: Sequence[Rol], origen_roles: str,
                 vigentes: Dict[int, str], dry_run: bool) -> None:
    titulo("📂 MATRÍCULA MASIVA DESDE ARCHIVO")

    print(Fore.WHITE + f"\n  Archivo por defecto: {ARCHIVO_MASIVO}")
    print(Fore.WHITE + "  Columnas: PIDM o CORREO · NRC (uno o varios separados por coma) · "
                       "ROL (opcional)")
    otra = input(Fore.YELLOW + "\n📄 Ruta del archivo [ENTER = el de arriba]: " + Style.RESET_ALL).strip()
    ruta = Path(otra.strip('"')) if otra else ARCHIVO_MASIVO

    print(Fore.CYAN + "\n🎭 Rol por defecto (se usa en las filas sin columna ROL):")
    rol_default = pedir_rol(roles, origen_roles)
    if not rol_default:
        return

    solicitudes, errores = leer_archivo(ruta, roles, rol_default)
    if errores:
        print(Fore.RED + f"\n❌ Problemas en el archivo ({len(errores)}):")
        for error in errores[:10]:
            print(Fore.RED + f"   • {error}")
        if len(errores) > 10:
            print(Fore.RED + f"   … y {len(errores) - 10} más")

    if not solicitudes:
        return

    total_nrcs = sum(len(s["nrcs"]) for s in solicitudes)
    print(Fore.GREEN + f"\n✅ {ruta.name}: {len(solicitudes)} usuario(s), "
                       f"{total_nrcs} matrícula(s) solicitada(s)")

    ejecutar_solicitudes(client, solicitudes, vigentes, dry_run)


# ==================== MENÚ ====================

def menu() -> None:
    print(Fore.CYAN + Style.BRIGHT + "\n🎓 Canvas LMS — Matrícula por NRC")
    print(Fore.CYAN + BAR)
    print(Fore.WHITE + "  El usuario se identifica por PIDM o correo; el curso, por su NRC")
    print(Fore.WHITE + "  (el último tramo del ID SIS: ART-41318-202660-B1-" + Fore.GREEN + "10190" + Fore.WHITE + ")")
    print(Fore.CYAN + BAR)

    if not config.validate():
        sys.exit(1)

    client = CanvasClient()
    dry_run = preguntar_modo()
    roles, origen_roles = roles_disponibles(client)
    vigentes = _terms_vigentes()

    if not vigentes:
        print(Fore.YELLOW + "\n⚠️  No se pudo leer terms_power_bi.csv: los cursos de un NRC "
                            "se listarán sin la marca de periodo vigente.")

    while True:
        modo = "🧪 SIMULACIÓN — sin cambios reales" if dry_run else "🚀 EJECUCIÓN REAL"
        opcion = elegir_opcion(f"🧭 MENÚ   [{modo}]", [
            "Matricular un usuario (PIDM o correo + NRC por consola)",
            f"Matricular en lote desde archivo ({ARCHIVO_MASIVO.name})",
            "Salir",
        ])

        try:
            if opcion == "1":
                flujo_individual(client, roles, origen_roles, vigentes, dry_run)
            elif opcion == "2":
                flujo_masivo(client, roles, origen_roles, vigentes, dry_run)
            else:
                print(Fore.GREEN + "\n👋 ¡Hasta luego!")
                return
        except CanvasAPIError as e:
            print(Fore.RED + f"\n❌ Error de la API de Canvas — la operación se detuvo: {e}")


if __name__ == "__main__":
    try:
        menu()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

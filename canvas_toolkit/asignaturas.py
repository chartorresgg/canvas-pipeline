"""Asignaturas del catálogo y emparejamiento con los cursos de Canvas.

Varios procesos (subgrupos, foros) trabajan sobre "las asignaturas que llevan
X", una lista corta que mantiene a mano una persona del equipo. Este módulo
lee esa lista y resuelve qué cursos de un periodo le corresponden.

El archivo vive en data/00_asignaturas/. Empezó siendo un .csv y hoy es un
.xlsx con una hoja por proceso, porque cada proceso cubre asignaturas
distintas y tenerlas en archivos separados garantizaba que se
desincronizaran. Se siguen leyendo ambos formatos: el .csv es el que existe
en las máquinas donde todavía no se copió el .xlsx.

Este módulo es solo datos: no imprime menús ni pregunta nada. Lo interactivo
vive en canvas_toolkit.cli.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Sequence

import pandas as pd

# IPA-51176-202680-PL2-10092
#  └─ código ─┘ └ingreso┘ └NRC
# El NRC final es lo que distingue un curso real de un aula máster
# (IPA-51176-000000), que no tiene estudiantes y no debe procesarse.
PATRON_SIS_CURSO = re.compile(
    r"^(?P<codigo>[A-Za-z]+-\d+)-(?P<ingreso>\d{6}-[A-Za-z0-9]+)-(?P<nrc>\d+)$"
)

PATRON_CODIGO = re.compile(r"^[A-Za-z]+-\d+$")

COLUMNAS = ("CODIGO", "NOMBRE", "ACTIVO")

# FACULTAD no entra en COLUMNAS a proposito: la hoja de subgrupos ya la trae,
# pero la de foros no, y exigirla romperia ese proceso. Cuando falta, la
# asignatura queda con facultad vacia y quien informa decide como mostrarlo.
COLUMNA_FACULTAD = "FACULTAD"

# Lo que cuenta como "sí" en la columna ACTIVO. El archivo lo llenan personas
# distintas y unas escriben S y otras 1.
VALORES_ACTIVOS = ("S", "SI", "SÍ", "1", "TRUE", "X")


@dataclass(frozen=True)
class Asignatura:
    codigo: str
    nombre: str
    # Vacia cuando el archivo no trae la columna (ver COLUMNA_FACULTAD).
    facultad: str = ""

    def __str__(self) -> str:
        return f"{self.codigo} — {self.nombre}" if self.nombre else self.codigo


class AsignaturasNoEncontradas(Exception):
    pass


def _codificacion(path: Path) -> str:
    """La codificación con la que un .csv se deja leer.

    "Guardar como CSV" en Excel produce Windows-1252, no UTF-8, así que una
    tilde en el nombre de una asignatura bastaba para tumbar la carga con un
    UnicodeDecodeError que no decía nada útil. cp1252 nunca falla al
    decodificar (todo byte es un carácter válido), por eso va de último: si el
    archivo sí era UTF-8, ya se resolvió antes y no se corrompen los acentos.
    """
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            path.read_text(encoding=codificacion)
            return codificacion
        except UnicodeDecodeError:
            continue
    return "cp1252"


def _separador(path: Path, codificacion: str) -> str:
    """El separador real de un .csv: coma o punto y coma.

    Excel en configuración regional española guarda con punto y coma, así que
    el archivo cambia de separador según quién lo haya tocado por última vez.
    Se decide mirando la primera línea con contenido, ignorando los
    comentarios: un # con comas dentro no debe hacer creer que los datos
    vienen separados por comas.
    """
    with path.open(encoding=codificacion) as f:
        for linea in f:
            linea = linea.strip()
            if linea and not linea.startswith("#"):
                return ";" if linea.count(";") > linea.count(",") else ","
    return ","


def _leer_tabla(path: Path, hoja: Optional[str]) -> pd.DataFrame:
    """El DataFrame crudo del archivo, sea .xlsx (con hoja) o .csv."""
    if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        try:
            return pd.read_excel(path, sheet_name=hoja or 0, dtype=str)
        except ValueError as e:
            hojas = pd.ExcelFile(path).sheet_names
            raise AsignaturasNoEncontradas(
                f"{path.name} no tiene una hoja llamada '{hoja}'. "
                f"Hojas disponibles: {', '.join(hojas)}"
            ) from e

    codificacion = _codificacion(path)
    return pd.read_csv(path, comment="#", encoding=codificacion, dtype=str,
                       sep=_separador(path, codificacion))


def cargar_asignaturas(path: Path, hoja: Optional[str] = None,
                       avisar: Optional[Callable[[str], None]] = None
                       ) -> List[Asignatura]:
    """Las asignaturas activas del archivo, en el orden en que aparecen.

    Los códigos mal formados se descartan y no tumban la carga: el archivo lo
    mantiene una persona a mano y una fila con un dedazo no debe impedir
    procesar las otras veinte. Se avisa de cada uno por `avisar` para que
    quien llama decida cómo mostrarlo; sin callback, el descarte es silencioso
    salvo que no quede ninguna asignatura, caso en el que sale en el error.
    """
    if not Path(path).is_file():
        raise AsignaturasNoEncontradas(
            f"No se encontró el archivo de asignaturas en {path}.\n"
            f"Debe tener las columnas {', '.join(COLUMNAS)}."
        )

    path = Path(path)
    df = _leer_tabla(path, hoja)
    df.columns = [str(c).strip().upper() for c in df.columns]
    faltantes = [c for c in COLUMNAS if c not in df.columns]
    if faltantes:
        donde = f"{path.name}" + (f" (hoja '{hoja}')" if hoja else "")
        raise AsignaturasNoEncontradas(
            f"A {donde} le faltan columnas: {', '.join(faltantes)}"
        )

    asignaturas: List[Asignatura] = []
    vistos: set = set()
    descartados: List[str] = []
    for _, fila in df.iterrows():
        codigo = str(fila.get("CODIGO") or "").strip().upper()
        if not codigo or codigo == "NAN":
            continue
        # Ausente o vacío se interpreta como activa: lo natural al agregar una
        # fila a mano es escribir el código y olvidar la última columna.
        activo = str(fila.get("ACTIVO") or "S").strip().upper()
        if activo not in VALORES_ACTIVOS:
            continue
        if not PATRON_CODIGO.match(codigo):
            descartados.append(codigo)
            if avisar:
                avisar(f"Código ignorado por formato inválido: '{codigo}' "
                       "(se espera algo como IPA-51176)")
            continue
        if codigo in vistos:
            if avisar:
                avisar(f"Código repetido, se usa una sola vez: {codigo}")
            continue
        vistos.add(codigo)
        nombre = str(fila.get("NOMBRE") or "").strip()
        facultad = str(fila.get(COLUMNA_FACULTAD) or "").strip().upper()
        asignaturas.append(Asignatura(
            codigo=codigo,
            nombre="" if nombre.upper() == "NAN" else nombre,
            facultad="" if facultad == "NAN" else facultad))

    if not asignaturas:
        donde = f"{path.name}" + (f" (hoja '{hoja}')" if hoja else "")
        pista = (f" Se descartaron {len(descartados)} código(s) por formato: "
                 f"{', '.join(descartados[:5])}." if descartados else "")
        raise AsignaturasNoEncontradas(
            f"{donde} no tiene ninguna asignatura activa.{pista}"
        )
    return asignaturas


def codigo_de(curso: dict) -> Optional[str]:
    """El código <PROGRAMA>-<MATERIA> de un curso, o None si su sis_course_id
    no es el de un curso real (aula máster, curso sin SIS, formato raro)."""
    coincidencia = PATRON_SIS_CURSO.match(str(curso.get("sis_course_id") or "").strip())
    return coincidencia.group("codigo").upper() if coincidencia else None


def nrc_de(curso: dict) -> str:
    """El NRC (último tramo del sis_course_id), o cadena vacía si no lo tiene."""
    coincidencia = PATRON_SIS_CURSO.match(str(curso.get("sis_course_id") or "").strip())
    return coincidencia.group("nrc") if coincidencia else ""


def filtrar_cursos(cursos: Sequence[dict],
                   asignaturas: Sequence[Asignatura]) -> List[dict]:
    """Los cursos que pertenecen a alguna de las asignaturas.

    El emparejamiento es por el código completo del sis_course_id y no por
    'contiene': con una búsqueda de subcadena, el código IPA-5117 arrastraría
    también IPA-51176 y IPA-51170.
    """
    codigos = {a.codigo for a in asignaturas}
    return [c for c in cursos if codigo_de(c) in codigos]

"""Utilidades de lectura/escritura de Excel/CSV y manejo de archivos."""

import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union

import pandas as pd

# Nombre de la carpeta de OneDrive del tenant institucional. Cuando OneDrive
# vuelve a sincronizar la cuenta sobre un perfil que ya tenía la carpeta, crea
# una variante "OneDrive - ... (1)" y deja la original vacía, así que el mismo
# usuario puede tenerla con distinto nombre en cada equipo.
CARPETA_ONEDRIVE = "OneDrive - Politécnico Grancolombiano"


def load_excel(file_path: Union[str, Path], sheet_name: str | None = None) -> pd.DataFrame:
    if sheet_name:
        return pd.read_excel(file_path, sheet_name=sheet_name)
    return pd.read_excel(file_path)


def load_csv(file_path: Union[str, Path], encoding: str = "utf-8") -> pd.DataFrame:
    return pd.read_csv(file_path, encoding=encoding)


def save_excel(data: Union[pd.DataFrame, list[dict]], file_path: Union[str, Path], sheet_name: str = "Sheet1") -> None:
    df = pd.DataFrame(data) if isinstance(data, list) else data
    df.to_excel(file_path, sheet_name=sheet_name, index=False)


def save_csv(data: Union[pd.DataFrame, list[dict]], file_path: Union[str, Path], encoding: str = "utf-8") -> None:
    df = pd.DataFrame(data) if isinstance(data, list) else data
    df.to_csv(file_path, index=False, encoding=encoding)


def clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Elimina filas/columnas completamente vacías y limpia espacios en columnas de texto."""
    df = df.dropna(how="all")
    df = df.dropna(axis=1, how="all")
    for col in df.select_dtypes(include=["object"]):
        df[col] = df[col].astype(str).str.strip()
    return df


def validate_columns(df: pd.DataFrame, required_columns: list[str]) -> list[str]:
    """Devuelve la lista de columnas requeridas que faltan en el DataFrame."""
    return [col for col in required_columns if col not in df.columns]


def generate_timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _carpeta_exe() -> Optional[Path]:
    """Carpeta del .exe, o None si se ejecuta desde el código fuente.

    Dentro de un .exe, __file__ apunta a una carpeta temporal que se borra al
    cerrar: ni los insumos ni los informes pueden vivir ahí."""
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None


def carpeta_script(script_file) -> Path:
    """Donde van los archivos que alimentan al script: su carpeta, o la del .exe."""
    return _carpeta_exe() or Path(script_file).resolve().parent


def find_project_root(start: Union[str, Path, None] = None) -> Path:
    """Raíz del proyecto: el primer directorio hacia arriba que contiene
    canvas_toolkit/. Funciona desde cualquier profundidad y cwd. Si no se
    encuentra el marcador, devuelve la raíz del propio paquete instalado."""
    if _carpeta_exe():
        return _carpeta_exe()
    start_path = Path(start).resolve() if start else Path(__file__).resolve()
    candidatos = [start_path] if start_path.is_dir() else []
    candidatos += list(start_path.parents)
    for parent in candidatos:
        if (parent / "canvas_toolkit").is_dir():
            return parent
    return Path(__file__).resolve().parent.parent


def get_output_dir(script_file: Union[str, Path]) -> Path:
    """Devuelve (y crea si no existe) data/<carpeta_del_script>/ en la raíz
    del proyecto, para que los reportes generados queden en una ruta fija
    sin importar desde dónde se ejecute el script."""
    script_path = Path(script_file).resolve()
    output_dir = find_project_root(script_path) / "data"
    if not _carpeta_exe():
        output_dir /= script_path.parent.name
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def backup_file(file_path: Union[str, Path]) -> Path | None:
    """Crea una copia con timestamp del archivo dado. Devuelve la ruta de la copia o None si no existe."""
    path = Path(file_path)
    if not path.exists():
        return None
    backup_path = path.parent / f"{path.stem}_backup_{generate_timestamp()}{path.suffix}"
    shutil.copy2(path, backup_path)
    return backup_path


def carpetas_onedrive() -> List[Path]:
    """Las carpetas de OneDrive del tenant en este equipo, la preferida primero.

    Devuelve la carpeta sin sufijo (el caso normal) y después las variantes
    "(1)", "(2)"... Existan o no: quien llame decide, porque para un mensaje de
    error hace falta saber cuál se esperaba aunque no esté.
    """
    home = Path.home()
    carpetas = [home / CARPETA_ONEDRIVE]
    try:
        carpetas += sorted(d for d in home.glob(CARPETA_ONEDRIVE + " (*)") if d.is_dir())
    except OSError:
        # Un home en red que no responde no debe tumbar al script entero.
        pass
    return carpetas


def resolver_en_onedrive(*tramos: Union[str, Path]) -> Optional[Path]:
    """La primera ruta que exista al colgar `tramos` de una carpeta de OneDrive.

    None si no está en ninguna. Para el mensaje de error, `candidatas_onedrive`
    da la lista completa de dónde se buscó.

        >>> resolver_en_onedrive("Repositorio", "base.xlsx")
        WindowsPath('C:/.../OneDrive - ... (1)/Repositorio/base.xlsx')
    """
    for candidata in candidatas_onedrive(*tramos):
        if candidata.exists():
            return candidata
    return None


def candidatas_onedrive(*tramos: Union[str, Path]) -> List[Path]:
    """Todas las rutas donde podría estar `tramos`, en orden de preferencia."""
    return [carpeta.joinpath(*tramos) for carpeta in carpetas_onedrive()]

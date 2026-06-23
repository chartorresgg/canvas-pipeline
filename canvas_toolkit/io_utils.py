"""Utilidades de lectura/escritura de Excel/CSV y manejo de archivos."""

import shutil
from datetime import datetime
from pathlib import Path
from typing import Union

import pandas as pd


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


def get_output_dir(script_file: Union[str, Path]) -> Path:
    """Devuelve (y crea si no existe) data/<carpeta_del_script>/ en la raíz
    del proyecto, para que los reportes generados queden en una ruta fija
    sin importar desde dónde se ejecute el script."""
    script_path = Path(script_file).resolve()
    project_root = script_path.parents[2]
    output_dir = project_root / "data" / script_path.parent.name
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

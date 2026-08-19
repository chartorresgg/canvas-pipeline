"""Logger reutilizable con rotación de archivos para los scripts de Canvas."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def get_logger(name: str, log_dir: str | Path | None = None, max_bytes: int = 5 * 1024 * 1024,
                backup_count: int = 3) -> logging.Logger:
    """Crea (o reutiliza) un logger con salida a archivo rotativo y consola.

    Args:
        name: nombre del logger, también usado como nombre del archivo de log (<name>.log).
        log_dir: directorio donde se guarda el archivo de log. Por defecto,
            logs/ en la raíz del proyecto (antes era el cwd, lo que regaba
            archivos .log según desde dónde se ejecutara cada script).
        max_bytes: tamaño máximo del archivo antes de rotar.
        backup_count: número de archivos de respaldo a conservar.
    """
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    # Los nombres con punto ("canvas_toolkit.warehouse") son hijos de otro
    # logger en la jerarquía de logging: sin cortar la propagación, cada
    # mensaje se emite por los handlers del hijo Y por los del padre, y todo
    # sale duplicado en consola y en el archivo.
    logger.propagate = False

    if log_dir:
        log_dir = Path(log_dir)
    else:
        from .io_utils import find_project_root
        log_dir = find_project_root() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"{name}.log"

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger

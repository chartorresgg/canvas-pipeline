"""Logger reutilizable con rotación de archivos para los scripts de Canvas."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def get_logger(name: str, log_dir: str | Path | None = None, max_bytes: int = 5 * 1024 * 1024,
                backup_count: int = 3) -> logging.Logger:
    """Crea (o reutiliza) un logger con salida a archivo rotativo y consola.

    Args:
        name: nombre del logger, también usado como nombre del archivo de log (<name>.log).
        log_dir: directorio donde se guarda el archivo de log. Por defecto, el directorio
            desde donde se ejecuta el script.
        max_bytes: tamaño máximo del archivo antes de rotar.
        backup_count: número de archivos de respaldo a conservar.
    """
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    log_dir = Path(log_dir) if log_dir else Path(".")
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

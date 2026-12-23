"""Configuración centralizada para los scripts de automatización de Canvas."""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

# Carga el .env de la raíz del proyecto (si existe), sin sobreescribir
# variables de entorno ya definidas en el sistema.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

# Empaquetado como .exe (PyInstaller): __file__ vive dentro del bundle
# temporal, no junto al ejecutable, así que el .env de la carpeta del
# proyecto nunca existe ahí. Se busca además un .env junto al propio
# ejecutable, sin pisar variables ya cargadas arriba.
if getattr(sys, "frozen", False):
    load_dotenv(Path(sys.executable).resolve().parent / ".env")
    # Un solo .env para todos los ejecutables, en la carpeta que los contiene.
    load_dotenv(Path(sys.executable).resolve().parent.parent / ".env")


class Config:
    """Configuración de acceso a la API de Canvas."""

    CANVAS_API_URL = os.getenv("CANVAS_API_URL", "https://poli.instructure.com/api/v1/")
    CANVAS_ACCOUNT_ID = os.getenv("CANVAS_ACCOUNT_ID", "1")

    # Nombres alternativos históricos de la variable del token, por
    # compatibilidad con scripts existentes (ACCESS_TOKEN / Access_Token).
    _TOKEN_VARS = ("ACCESS_TOKEN", "Access_Token", "CANVAS_ACCESS_TOKEN")

    @classmethod
    def get_access_token(cls) -> str | None:
        for var in cls._TOKEN_VARS:
            token = os.getenv(var)
            if token:
                return token
        return None

    @classmethod
    def get_headers(cls) -> dict:
        token = cls.get_access_token()
        if not token:
            raise ValueError(
                "No se encontró el token de acceso a Canvas. "
                f"Define una de estas variables de entorno: {', '.join(cls._TOKEN_VARS)}"
            )
        return {
            "Authorization": f"Bearer {token}",
            "User-Agent": "PoligranCanvasToolkit/1.0",
        }

    @classmethod
    def validate(cls) -> bool:
        if not cls.get_access_token():
            print(f"Error: token de Canvas no encontrado. Define {cls._TOKEN_VARS[0]} en tu .env")
            return False
        return True


config = Config()

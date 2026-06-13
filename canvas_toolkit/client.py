"""Cliente HTTP para la API de Canvas: sesión con pool de conexiones,
reintentos con backoff y paginación automática."""

import time
from functools import wraps
from typing import Any, Iterator, Optional

import requests

from .config import config
from .logging_setup import get_logger

logger = get_logger("canvas_toolkit")


def retry_con_backoff(max_intentos: int = 3, backoff_base: int = 2):
    """Reintenta una función ante errores de red, con espera exponencial."""

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for intento in range(max_intentos):
                try:
                    return func(*args, **kwargs)
                except requests.exceptions.RequestException as e:
                    if intento == max_intentos - 1:
                        logger.error(f"{func.__name__} falló después de {max_intentos} intentos: {e}")
                        raise
                    espera = backoff_base ** intento
                    logger.warning(
                        f"{func.__name__} error, reintentando en {espera}s "
                        f"(intento {intento + 1}/{max_intentos}): {e}"
                    )
                    time.sleep(espera)

        return wrapper

    return decorator


class CanvasClient:
    """Cliente para la API de Canvas con sesión reutilizable y paginación."""

    def __init__(self, base_url: Optional[str] = None, timeout: int = 10):
        self.base_url = base_url or config.CANVAS_API_URL
        self.timeout = timeout

        self.session = requests.Session()
        self.session.headers.update(config.get_headers())

        adapter = requests.adapters.HTTPAdapter(
            pool_connections=10,
            pool_maxsize=20,
            max_retries=3,
        )
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

    def _url(self, endpoint: str) -> str:
        if endpoint.startswith("http"):
            return endpoint
        return f"{self.base_url}{endpoint.lstrip('/')}"

    def validate_token(self) -> bool:
        """Verifica que el token sea válido consultando /users/self."""
        try:
            response = self.session.get(self._url("users/self"), timeout=5)
        except requests.exceptions.RequestException as e:
            logger.error(f"Error de conexión al validar token: {e}")
            return False

        if response.status_code == 200:
            user = response.json()
            logger.info(f"Token válido - Usuario: {user.get('name')} (ID: {user.get('id')})")
            return True

        logger.error(f"Token inválido o expirado (status {response.status_code})")
        return False

    @retry_con_backoff()
    def get(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        url = self._url(endpoint)
        response = self.session.get(url, params=params, timeout=self.timeout)
        return self._handle_response(response, operation)

    @retry_con_backoff()
    def post(self, endpoint: str, data: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        url = self._url(endpoint)
        response = self.session.post(url, data=data, timeout=self.timeout)
        return self._handle_response(response, operation)

    @retry_con_backoff()
    def put(self, endpoint: str, data: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        url = self._url(endpoint)
        response = self.session.put(url, data=data, timeout=self.timeout)
        return self._handle_response(response, operation)

    @retry_con_backoff()
    def delete(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        url = self._url(endpoint)
        response = self.session.delete(url, params=params, timeout=self.timeout)
        if response.status_code in (200, 204):
            return {"success": True}
        logger.error(f"DELETE falló ({operation}) {response.status_code}: {response.text}")
        return None

    def paginate(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Iterator[Any]:
        """Itera sobre todas las páginas de un endpoint, devolviendo cada elemento."""
        url = self._url(endpoint)
        current_params = params

        while url:
            response = self.session.get(url, params=current_params, timeout=self.timeout)
            data = self._handle_response(response, operation)
            if data is None:
                return

            for item in data:
                yield item

            if "next" in response.links:
                url = response.links["next"]["url"]
                current_params = None
            else:
                url = None

    def _handle_response(self, response: requests.Response, operation: str = "") -> Optional[Any]:
        if response.status_code == 200:
            try:
                return response.json()
            except ValueError:
                return {"success": True}

        logger.error(f"Error API ({operation}) {response.status_code}: {response.text}")
        return None

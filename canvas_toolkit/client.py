"""Cliente HTTP para la API de Canvas: sesión con pool de conexiones,
reintentos con backoff (errores de red y límite de tasa 429) y
paginación automática."""

import time
from typing import Any, Iterator, Optional

import requests

from .config import config
from .logging_setup import get_logger

logger = get_logger("canvas_toolkit")

MAX_INTENTOS_DEFAULT = 5
BACKOFF_BASE_DEFAULT = 2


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

    def _send(self, method: str, endpoint: str,
              max_intentos: int = MAX_INTENTOS_DEFAULT,
              backoff_base: int = BACKOFF_BASE_DEFAULT,
              **kwargs) -> requests.Response:
        """Envía una petición HTTP reintentando ante errores de red y ante
        límite de tasa excedido (429), con espera exponencial (o el valor
        de la cabecera Retry-After, si Canvas la envía)."""
        url = self._url(endpoint)

        for intento in range(max_intentos):
            try:
                response = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except requests.exceptions.RequestException as e:
                if intento == max_intentos - 1:
                    logger.error(f"{method} {url} falló después de {max_intentos} intentos: {e}")
                    raise
                espera = backoff_base ** intento
                logger.warning(
                    f"{method} {url} error de red, reintentando en {espera}s "
                    f"(intento {intento + 1}/{max_intentos}): {e}"
                )
                time.sleep(espera)
                continue

            if response.status_code == 429:
                if intento == max_intentos - 1:
                    logger.error(f"{method} {url}: límite de tasa excedido tras {max_intentos} intentos")
                    return response
                espera = self._espera_rate_limit(response, intento, backoff_base)
                logger.warning(
                    f"{method} {url}: límite de tasa alcanzado (429), reintentando en "
                    f"{espera:.1f}s (intento {intento + 1}/{max_intentos})"
                )
                time.sleep(espera)
                continue

            return response

        return response

    @staticmethod
    def _espera_rate_limit(response: requests.Response, intento: int, backoff_base: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
        return float(backoff_base ** (intento + 1))

    def get(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        response = self._send("GET", endpoint, params=params)
        return self._handle_response(response, operation)

    def post(self, endpoint: str, data: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        response = self._send("POST", endpoint, data=data)
        return self._handle_response(response, operation)

    def put(self, endpoint: str, data: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        response = self._send("PUT", endpoint, data=data)
        return self._handle_response(response, operation)

    def delete(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Optional[Any]:
        response = self._send("DELETE", endpoint, params=params)
        if response.status_code in (200, 204):
            return {"success": True}
        logger.error(f"DELETE falló ({operation}) {response.status_code}: {response.text}")
        return None

    def paginate(self, endpoint: str, params: Optional[dict] = None, operation: str = "") -> Iterator[Any]:
        """Itera sobre todas las páginas de un endpoint, devolviendo cada elemento."""
        url = endpoint
        current_params = params

        while url:
            response = self._send("GET", url, params=current_params)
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

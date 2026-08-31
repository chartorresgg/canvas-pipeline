"""Cliente HTTP para la API de Canvas: sesión con pool de conexiones,
reintentos con backoff (errores de red y límite de tasa 429) y
paginación automática."""

import atexit
import threading
import time
from typing import Any, Iterator, Optional
from urllib.parse import quote

import requests

from .config import config
from .logging_setup import get_logger

logger = get_logger("canvas_toolkit")


class CanvasAPIError(Exception):
    """Error de la API de Canvas con contexto para diagnóstico."""

    def __init__(self, endpoint: str, status_code: Optional[int] = None,
                 body: str = "", operation: str = ""):
        self.endpoint = endpoint
        self.status_code = status_code
        self.body = body[:500]
        self.operation = operation
        detalle = f"status {status_code}" if status_code is not None else "sin respuesta"
        super().__init__(
            f"Canvas API error ({operation or endpoint}): {detalle} — {self.body}"
        )


def _resumen_cuerpo_error(response: requests.Response) -> str:
    """Cuerpo del error apto para log: los endpoints inexistentes devuelven
    la página HTML completa de Canvas ("Página no encontrada"), que inundaba
    la consola; se resume en una línea y el resto se trunca a 300 chars."""
    content_type = response.headers.get("Content-Type", "")
    if "text/html" in content_type:
        return "respuesta HTML de Canvas (¿endpoint inexistente o URL mal formada?)"
    return response.text[:300]


MAX_INTENTOS_DEFAULT = 5
BACKOFF_BASE_DEFAULT = 2

# Umbral de cuota restante (header X-Rate-Limit-Remaining) bajo el cual se
# advierte en el log; no hay forma de saber la cuota máxima (Canvas no la
# expone), así que es un aviso de "se está agotando", no un porcentaje.
QUOTA_WARNING_THRESHOLD = 200.0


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

        # El contador de consumo se toca desde varios hilos cuando un script
        # pide cursos en paralelo (03_informe_actividades): sin lock, dos
        # "+=" simultáneos pierden uno de los dos costos y el total del log
        # queda por debajo del real.
        self._lock_consumo = threading.Lock()
        self._costo_acumulado = 0.0
        self._cuota_baja_advertida = False
        atexit.register(self._loguear_resumen_consumo)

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
        límite de tasa excedido, con espera exponencial (o el valor de la
        cabecera Retry-After, si Canvas la envía).

        Canvas señaliza el throttling con 429 o con 403 (su doc oficial de
        "Throttling" dice textualmente 403 Forbidden / Rate Limit Exceeded;
        algunos despliegues devuelven 429). OJO: la cabecera
        X-Rate-Limit-Remaining viene en TODAS las respuestas (también en un
        403 de permisos), así que lo que distingue el throttling real es el
        cuerpo "Rate Limit Exceeded"."""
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

            self._registrar_consumo(response)

            if self._es_rate_limit(response):
                if intento == max_intentos - 1:
                    logger.error(
                        f"{method} {url}: límite de tasa excedido tras {max_intentos} intentos "
                        f"(status {response.status_code})"
                    )
                    return response
                espera = self._espera_rate_limit(response, intento, backoff_base)
                logger.warning(
                    f"{method} {url}: límite de tasa alcanzado ({response.status_code}), reintentando en "
                    f"{espera:.1f}s (intento {intento + 1}/{max_intentos})"
                )
                time.sleep(espera)
                continue

            return response

        return response

    @staticmethod
    def _es_rate_limit(response: requests.Response) -> bool:
        if response.status_code == 429:
            return True
        # Un 403 de permisos también trae X-Rate-Limit-Remaining; solo el
        # throttling real responde "403 Forbidden (Rate Limit Exceeded)".
        return (response.status_code == 403
                and "rate limit exceeded" in (response.text or "").lower())

    def _registrar_consumo(self, response: requests.Response) -> None:
        """Acumula el costo de cada request (X-Request-Cost) y advierte una
        sola vez (hasta que la cuota se recupere) si la cuota restante
        (X-Rate-Limit-Remaining) cae bajo el umbral, para detectar a tiempo
        un script que esté a punto de ser limitado por Canvas."""
        costo = response.headers.get("X-Request-Cost")
        if costo:
            try:
                valor = float(costo)
            except ValueError:
                valor = None
            if valor is not None:
                with self._lock_consumo:
                    self._costo_acumulado += valor

        restante = response.headers.get("X-Rate-Limit-Remaining")
        if restante is None:
            return
        try:
            restante_val = float(restante)
        except ValueError:
            return

        # El aviso se emite una sola vez aunque varios hilos vean la cuota
        # baja a la vez: quien entra primero deja la marca puesta.
        avisar = False
        with self._lock_consumo:
            if restante_val < QUOTA_WARNING_THRESHOLD:
                avisar = not self._cuota_baja_advertida
                self._cuota_baja_advertida = True
            else:
                self._cuota_baja_advertida = False

        if avisar:
            logger.warning(
                f"Cuota de la API de Canvas baja: quedan {restante_val:.1f} puntos "
                f"(umbral de aviso: {QUOTA_WARNING_THRESHOLD:.0f}). Si sigue bajando, "
                "Canvas empezará a rechazar requests con 403/429."
            )

    def _loguear_resumen_consumo(self) -> None:
        if self._costo_acumulado > 0:
            logger.info(
                f"Consumo total de cuota de la API de Canvas en esta corrida: "
                f"{self._costo_acumulado:.1f} puntos"
            )

    @staticmethod
    def _espera_rate_limit(response: requests.Response, intento: int, backoff_base: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return float(retry_after)
            except ValueError:
                pass
        return float(backoff_base ** (intento + 1))

    def request(self, method: str, endpoint: str, **kwargs) -> requests.Response:
        """Envía una petición y devuelve la Response cruda (con los mismos
        reintentos/backoff de todo el cliente). Para los casos donde el caller
        necesita el status code o el cuerpo del error — antes esos scripts
        llamaban al método privado _send."""
        return self._send(method, endpoint, **kwargs)

    def get_by_sis_user_id(self, sis_user_id: str, operation: str = "") -> Optional[Any]:
        """Busca un usuario por su sis_user_id (PIDM) con el lookup exacto de
        Canvas (users/sis_user_id:{id}). A diferencia de search_term, no
        depende de paginación ni de coincidencias parciales."""
        return self.get(
            f"users/sis_user_id:{sis_user_id}",
            operation=operation or f"Buscar usuario por SIS_ID {sis_user_id}",
        )

    def get_by_sis_login_id(self, login_id: str, operation: str = "") -> Optional[Any]:
        """Busca un usuario por su login (el correo institucional) con el
        lookup exacto de Canvas (users/sis_login_id:{login}).

        Hermano de get_by_sis_user_id, para las fuentes que traen el correo y
        no el PIDM. La alternativa —accounts/{id}/users?search_term=correo—
        hace coincidencia parcial: para 'smorenol@poligran.edu.co' devuelve
        también a 'desmorenol@poligran.edu.co', y quedarse con el primero de
        la lista es aplicarle la ampliación a otra persona.

        El login puede traer caracteres que hay que escapar en la URL (la @ no,
        pero un correo mal escrito sí), así que se codifica."""
        return self.get(
            f"users/sis_login_id:{quote(str(login_id), safe='')}",
            operation=operation or f"Buscar usuario por login {login_id}",
        )

    def get_by_sis_course_id(self, sis_course_id: str, params: Optional[dict] = None,
                             operation: str = "") -> Optional[Any]:
        """Busca un curso por su sis_course_id (ID SIS) con el lookup exacto de
        Canvas (courses/sis_course_id:{id}), hermano de get_by_sis_user_id.

        Evita tener que listar los cientos de cursos de un término y buscar la
        coincidencia a mano: una sola llamada por curso en vez de un barrido
        completo. El ID SIS puede traer caracteres que hay que escapar en la
        URL (los guiones no, pero un ID mal formado sí), así que se codifica."""
        return self.get(
            f"courses/sis_course_id:{quote(str(sis_course_id), safe='')}",
            params=params,
            operation=operation or f"Buscar curso por SIS_ID {sis_course_id}",
        )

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
        logger.error(f"DELETE falló ({operation}) {response.status_code}: {_resumen_cuerpo_error(response)}")
        return None

    def paginate(self, endpoint: str, params: Optional[dict] = None, operation: str = "",
                 strict: bool = True) -> Iterator[Any]:
        """Itera sobre todas las páginas de un endpoint, devolviendo cada elemento.

        Si una página intermedia falla, con strict=True (default) lanza
        CanvasAPIError: un consumidor nunca debe confundir una lista parcial
        con el conjunto completo (informes truncados en silencio). Con
        strict=False se recupera el comportamiento anterior: detenerse y
        devolver lo acumulado."""
        url = endpoint
        current_params = params

        while url:
            response = self._send("GET", url, params=current_params)
            data = self._handle_response(response, operation)
            if data is None:
                if strict:
                    raise CanvasAPIError(
                        endpoint=url, status_code=response.status_code,
                        body=response.text, operation=operation,
                    )
                return

            for item in data:
                yield item

            if "next" in response.links:
                url = response.links["next"]["url"]
                current_params = None
            else:
                url = None

    def _handle_response(self, response: requests.Response, operation: str = "") -> Optional[Any]:
        if 200 <= response.status_code < 300:
            try:
                return response.json()
            except ValueError:
                return {"success": True}

        logger.error(f"Error API ({operation}) {response.status_code}: {_resumen_cuerpo_error(response)}")
        return None

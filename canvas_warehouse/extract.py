"""Cliente de la Reports API de Canvas: dispara un reporte de cuenta, espera a
que Canvas lo genere y descarga el archivo resultante.

Es la vía masiva del pipeline. Un `provisioning_csv` devuelve en UN archivo las
tablas completas de un período (users, courses, enrollments, terms, sections…),
frente a las decenas de miles de requests paginados que costaría reconstruirlas
con la API REST. Es exactamente el mismo mecanismo que usa la interfaz web de
Canvas en Cuenta > Configuración > Informes: aquí se automatiza el botón.

Flujo (asíncrono por diseño de Canvas):
    1. POST  accounts/{id}/reports/{tipo}   -> crea el trabajo, devuelve id
    2. GET   accounts/{id}/reports/{tipo}/{report_id} -> polling del estado
    3. GET   attachment.url                 -> descarga cuando status=complete
"""

import io
import time
import zipfile
from pathlib import Path
from typing import Any, Optional

import requests

from canvas_toolkit.client import CanvasClient, CanvasAPIError
from canvas_toolkit.config import config
from canvas_toolkit.logging_setup import get_logger

logger = get_logger("canvas_warehouse")

# Estados terminales que Canvas reporta para un trabajo de informe.
ESTADO_OK = "complete"
ESTADOS_FALLIDOS = ("error", "aborted", "deleted")

# Un provisioning de un período grande puede tardar varios minutos; el polling
# arranca corto (para reportes pequeños que salen en segundos) y se estira hasta
# INTERVALO_MAX para no castigar la cuota mientras Canvas trabaja.
INTERVALO_INICIAL = 5.0
INTERVALO_MAX = 30.0
TIMEOUT_DEFAULT = 1800  # 30 min


class ReporteError(Exception):
    """El trabajo de informe terminó en un estado fallido o expiró el tiempo."""


class CanvasReports:
    """Dispara y descarga informes de cuenta de Canvas.

    Se apoya en CanvasClient para heredar reintentos, manejo de 429/403 y
    contabilidad de cuota; solo la descarga final del adjunto sale de esa ruta
    porque apunta a un dominio de archivos (S3) que no acepta el header
    Authorization de Canvas.
    """

    def __init__(self, client: Optional[CanvasClient] = None,
                 account_id: Optional[str] = None):
        self.client = client or CanvasClient()
        self.account_id = str(account_id or config.CANVAS_ACCOUNT_ID)

    def listar_disponibles(self) -> list[dict]:
        """Informes que esta cuenta puede generar, con sus parámetros."""
        data = self.client.get(
            f"accounts/{self.account_id}/reports",
            operation="Listar informes disponibles",
        )
        return data or []

    def lanzar(self, tipo: str, parameters: Optional[dict] = None) -> int:
        """Encola un informe y devuelve su id.

        Los parámetros viajan anidados como `parameters[clave]`: es la forma
        que exige Canvas para este endpoint y la razón por la que no se puede
        pasar un dict plano.
        """
        data: dict[str, Any] = {}
        for clave, valor in (parameters or {}).items():
            # Canvas espera los booleanos como cadenas "true"/"false".
            if isinstance(valor, bool):
                valor = "true" if valor else "false"
            data[f"parameters[{clave}]"] = valor

        respuesta = self.client.post(
            f"accounts/{self.account_id}/reports/{tipo}",
            data=data,
            operation=f"Lanzar informe {tipo}",
        )
        if not respuesta or "id" not in respuesta:
            raise ReporteError(
                f"Canvas no devolvió un id de informe al lanzar '{tipo}'. "
                f"Respuesta: {str(respuesta)[:300]}"
            )

        report_id = respuesta["id"]
        logger.info(f"Informe '{tipo}' encolado (id {report_id}) con parámetros {parameters or {}}")
        return report_id

    def estado(self, tipo: str, report_id: int) -> dict:
        data = self.client.get(
            f"accounts/{self.account_id}/reports/{tipo}/{report_id}",
            operation=f"Estado del informe {tipo}#{report_id}",
        )
        if data is None:
            raise ReporteError(f"No se pudo consultar el estado de {tipo}#{report_id}")
        return data

    def esperar(self, tipo: str, report_id: int,
                timeout: int = TIMEOUT_DEFAULT) -> dict:
        """Hace polling hasta que el informe termina; devuelve su estado final.

        Lanza ReporteError si Canvas marca el trabajo como fallido o si se
        agota el tiempo: un informe a medias nunca debe pasar por bueno y
        acabar cargándose como si fuera el conjunto completo.
        """
        limite = time.monotonic() + timeout
        intervalo = INTERVALO_INICIAL
        ultimo_progreso = -1

        while True:
            info = self.estado(tipo, report_id)
            status = (info.get("status") or "").lower()

            progreso = info.get("progress")
            if progreso is not None and progreso != ultimo_progreso:
                logger.info(f"Informe {tipo}#{report_id}: {status} ({progreso}%)")
                ultimo_progreso = progreso

            if status == ESTADO_OK:
                logger.info(f"Informe {tipo}#{report_id} completado")
                return info

            if status in ESTADOS_FALLIDOS:
                raise ReporteError(
                    f"Informe {tipo}#{report_id} terminó en estado '{status}'. "
                    f"Mensaje de Canvas: {info.get('message') or 'sin detalle'}"
                )

            if time.monotonic() >= limite:
                raise ReporteError(
                    f"Informe {tipo}#{report_id} no terminó en {timeout}s "
                    f"(último estado: '{status}'). Canvas sigue procesándolo; "
                    "puedes reintentar con un timeout mayor."
                )

            time.sleep(intervalo)
            intervalo = min(intervalo * 1.5, INTERVALO_MAX)

    def descargar(self, info_reporte: dict, destino: Path) -> list[Path]:
        """Descarga el adjunto del informe y devuelve los archivos resultantes.

        Canvas entrega un CSV suelto cuando el informe tiene una sola tabla y
        un ZIP cuando trae varias (un provisioning con users+courses+…), así
        que aquí se normaliza: siempre se devuelve la lista de CSV en disco.
        """
        adjunto = info_reporte.get("attachment")
        if not adjunto or not adjunto.get("url"):
            raise ReporteError(
                "El informe terminó sin adjunto descargable "
                f"(id {info_reporte.get('id')}). ¿El período no tiene datos?"
            )

        destino.mkdir(parents=True, exist_ok=True)
        url = adjunto["url"]
        nombre = adjunto.get("filename") or "reporte.csv"

        # El adjunto vive en un dominio de archivos con URL prefirmada: mandar
        # el header Authorization de Canvas ahí provoca un rechazo, así que se
        # descarga con una sesión limpia.
        logger.info(f"Descargando adjunto '{nombre}' ({adjunto.get('size', '?')} bytes)")
        respuesta = requests.get(url, timeout=300)
        if respuesta.status_code != 200:
            raise CanvasAPIError(
                endpoint=url, status_code=respuesta.status_code,
                body=respuesta.text, operation="Descargar adjunto de informe",
            )

        contenido = respuesta.content

        if zipfile.is_zipfile(io.BytesIO(contenido)):
            archivos = []
            with zipfile.ZipFile(io.BytesIO(contenido)) as zf:
                for miembro in zf.namelist():
                    if miembro.endswith("/"):
                        continue
                    ruta = destino / Path(miembro).name
                    ruta.write_bytes(zf.read(miembro))
                    archivos.append(ruta)
            logger.info(f"ZIP extraído: {len(archivos)} archivo(s) en {destino}")
            return sorted(archivos)

        ruta = destino / nombre
        ruta.write_bytes(contenido)
        logger.info(f"Archivo guardado en {ruta}")
        return [ruta]

    def generar(self, tipo: str, destino: Path,
                parameters: Optional[dict] = None,
                timeout: int = TIMEOUT_DEFAULT) -> list[Path]:
        """Atajo del ciclo completo: lanzar -> esperar -> descargar."""
        report_id = self.lanzar(tipo, parameters)
        info = self.esperar(tipo, report_id, timeout=timeout)
        return self.descargar(info, destino)

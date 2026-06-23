"""
Diagnóstico: verifica si el endpoint de Page Views de Canvas
(GET /users/:id/page_views) está habilitado y devuelve datos útiles
para un usuario real, antes de construir el script completo de
historial de acceso.

Uso:
    python 00_diagnostico_page_views.py
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from canvas_toolkit import config, CanvasClient

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID


def buscar_estudiante_por_sis_id(client: CanvasClient, sis_id: str):
    resultados = client.get(
        f"accounts/{ACCOUNT_ID}/users",
        params={"search_term": sis_id},
        operation=f"Buscar usuario por SIS_ID/PIDM {sis_id}",
    )
    if not resultados:
        return None
    for usuario in resultados:
        if usuario.get("sis_user_id") == sis_id:
            return usuario
    return None


def main():
    if not config.validate():
        sys.exit(1)

    sis_id = input("SIS_ID o PIDM del estudiante de prueba: ").strip()
    if not sis_id:
        print("Debes ingresar un valor.")
        sys.exit(1)

    dias_str = input("Días hacia atrás a consultar (30/60) [30]: ").strip() or "30"
    try:
        dias = int(dias_str)
    except ValueError:
        dias = 30

    client = CanvasClient()

    print(f"\nBuscando usuario con SIS_ID/PIDM = {sis_id} ...")
    estudiante = buscar_estudiante_por_sis_id(client, sis_id)
    if not estudiante:
        print("❌ No se encontró el usuario. Revisa el SIS_ID/PIDM.")
        sys.exit(1)

    print(f"✅ Usuario encontrado: {estudiante['name']} (Canvas ID: {estudiante['id']})")

    end_time = datetime.now(timezone.utc)
    start_time = end_time - timedelta(days=dias)

    print(f"\nConsultando page_views desde {start_time.isoformat()} hasta {end_time.isoformat()} ...")

    params = {
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "per_page": 50,
    }

    response = client.get(
        f"users/{estudiante['id']}/page_views",
        params=params,
        operation="Diagnóstico Page Views",
    )

    if response is None:
        print("\n❌ La API respondió con error (revisa canvas_toolkit.log para el detalle HTTP).")
        print("   Posibles causas: el endpoint está deshabilitado en esta cuenta, o el token no tiene permiso.")
        sys.exit(1)

    if not response:
        print("\n⚠️  La API respondió 200 OK pero sin registros.")
        print("   Puede ser que el usuario no tenga actividad en el rango, o que Page Views esté vacío para esta cuenta.")
        sys.exit(0)

    print(f"\n✅ Se recibieron {len(response)} registros (primera página). Mostrando los primeros 3:\n")
    for pv in response[:3]:
        print("-" * 60)
        for k, v in pv.items():
            print(f"  {k}: {v}")

    print("\nClaves disponibles en cada registro:", list(response[0].keys()))


if __name__ == "__main__":
    main()

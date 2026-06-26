import sys
import json
import pandas as pd
from pathlib import Path
from colorama import Fore, init

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient

init(autoreset=True)
client = CanvasClient()


def obtener_perfil_usuario(user_id: str):
    perfil = client.get(f"users/{user_id}/profile")
    if perfil is None:
        print(Fore.RED + f"❌ No se encontró el usuario con ID: {user_id}")
        return None
    print(Fore.GREEN + f"✅ {perfil.get('name', 'Sin nombre')}  (ID: {perfil.get('id')})")
    print(json.dumps(perfil, indent=2, ensure_ascii=False))
    return perfil


def exportar_perfil_excel(perfil: dict, user_id: str):
    output_dir = Path(__file__).resolve().parents[3] / "data" / "03_users" / "profile"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"profile_{user_id}.xlsx"
    pd.DataFrame([perfil]).to_excel(output_path, index=False)
    print(Fore.GREEN + f"📤 Exportado: {output_path}")


if __name__ == "__main__":
    user_id = input("🆔 Canvas ID del usuario: ").strip()
    if not user_id:
        print(Fore.RED + "❌ ID requerido.")
        sys.exit(1)
    perfil = obtener_perfil_usuario(user_id)
    if perfil and input("💾 ¿Exportar a Excel? (s/n): ").strip().lower() in ('s', 'si', 'sí', 'y', 'yes'):
        exportar_perfil_excel(perfil, user_id)

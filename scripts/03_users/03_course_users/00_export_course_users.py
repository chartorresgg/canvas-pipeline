#!/usr/bin/env python3
"""Exporta a Excel los usuarios matriculados en un curso de Canvas.

Solo lectura. Pide el ID de Canvas del curso por consola y descarga todos sus
usuarios, sin importar el rol, con todos los campos que devuelve la API.

Salida:
    data/03_users/course_users/usuarios_<curso>_<fecha>.xlsx

Uso:
    python scripts/03_users/03_course_users/00_export_course_users.py
"""
import sys
import pandas as pd
from pathlib import Path
from colorama import Fore, Style, init

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient, config
from canvas_toolkit.io_utils import generate_timestamp

init(autoreset=True)

BAR = "─" * 60


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


def exportar_usuarios_curso(course_id: str) -> None:
    client = CanvasClient()

    titulo(f"📋 Exportando usuarios del curso {course_id}")

    usuarios = list(client.paginate(
        f"courses/{course_id}/users",
        params={"per_page": 100, "sort": "email"},
        operation=f"Listar usuarios del curso {course_id}",
    ))

    if not usuarios:
        print(Fore.YELLOW + "⚠️  No se encontraron usuarios o el curso no es accesible.")
        return

    print(Fore.WHITE + f"  Usuarios encontrados: {len(usuarios)}")

    output_dir = Path(__file__).resolve().parents[3] / "data" / "03_users" / "course_users"
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = generate_timestamp()
    output_path = output_dir / f"usuarios_{course_id}_{timestamp}.xlsx"

    pd.DataFrame(usuarios).to_excel(output_path, index=False)

    print(Fore.GREEN + f"\n✅ Exportado: {output_path}")
    print(Fore.WHITE + f"   {len(usuarios)} usuario(s)")


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Exportar usuarios de un curso")
    course_id = input(Fore.YELLOW + "\nID del curso en Canvas: " + Style.RESET_ALL).strip()
    if not course_id:
        print(Fore.RED + "❌ ID requerido.")
        sys.exit(1)
    exportar_usuarios_curso(course_id)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

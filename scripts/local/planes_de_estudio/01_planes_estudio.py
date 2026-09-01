#!/usr/bin/env python3
"""Copia la hoja 'Estructura' de un template a los planes de estudio.

Recorre los .xlsx de la carpeta de planeación y les inserta (o reemplaza) la
hoja de estructura tomada del template, para que todos compartan el mismo
esqueleto.

No toca Canvas: es un proceso de ofimática sobre archivos de OneDrive.

DÓNDE BUSCA LOS ARCHIVOS
------------------------
Bajo "OneDrive - Politécnico Grancolombiano/Repositorio - Planes de Estudio".
Esa carpeta puede llamarse "... (1)" en un equipo y sin sufijo en otro (pasa
cuando OneDrive resincroniza la cuenta sobre un perfil que ya la tenía), así
que se prueban todas y gana la que exista. PLANES_ESTUDIO_DIR fuerza otra
ubicación.

QUÉ SOBRESCRIBE
---------------
Reemplazar la hoja 'Estructura' de un archivo BORRA lo que hubiera en ella, y
openpyxl reescribe el .xlsx entero al guardarlo. Por eso el script no actúa
solo: lista lo que va a tocar, pide confirmación y respalda cada archivo antes
de modificarlo. Las copias quedan junto al original como
"<nombre>_backup_<fecha>.xlsx".
"""

import os
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

# La consola de Windows arranca en cp1252 y los emojis de los mensajes la
# hacen reventar con UnicodeEncodeError a mitad de corrida. Mismo patrón que
# el resto de scripts del repositorio.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit.io_utils import (
    backup_file, candidatas_onedrive, resolver_en_onedrive,
)

CARPETA_PLANES = "Repositorio - Planes de Estudio"
SUBCARPETA_DESTINO = "Planeación de Aulas Master"
NOMBRE_TEMPLATE = "Template.xlsx"
HOJA = "Estructura"


def carpeta_planes() -> Path:
    """La carpeta de planes de estudio, o un error que dice dónde se buscó."""
    forzada = os.getenv("PLANES_ESTUDIO_DIR")
    if forzada:
        ruta = Path(forzada)
        if not ruta.is_dir():
            sys.exit(f"❌ PLANES_ESTUDIO_DIR no apunta a una carpeta: {ruta}")
        return ruta

    ruta = resolver_en_onedrive(CARPETA_PLANES)
    if ruta is None:
        print("❌ No se encontró la carpeta de planes de estudio. Se buscó en:")
        for candidata in candidatas_onedrive(CARPETA_PLANES):
            print(f"   · {candidata}")
        sys.exit("   Defina PLANES_ESTUDIO_DIR si está en otra ruta.")
    return ruta


def hoja_del_template(base: Path):
    """La hoja de estructura del template, o un error accionable."""
    ruta = base / NOMBRE_TEMPLATE
    if not ruta.is_file():
        sys.exit(f"❌ No se encontró el template: {ruta}")

    libro = load_workbook(ruta)
    if HOJA not in libro.sheetnames:
        sys.exit(f"❌ El template no tiene una hoja '{HOJA}'. "
                 f"Tiene: {', '.join(libro.sheetnames)}")
    return libro[HOJA]


def archivos_destino(carpeta: Path) -> list:
    """Los .xlsx a modificar, sin los temporales de Excel ni el template.

    Excel deja archivos "~$nombre.xlsx" mientras un libro está abierto; no son
    libros de verdad y abrirlos falla.
    """
    return sorted(
        f for f in carpeta.glob("*.xlsx")
        if not f.name.startswith("~$") and f.name != NOMBRE_TEMPLATE
    )


def copiar_hoja(origen, destino_path: Path) -> None:
    """Reemplaza la hoja HOJA de un archivo con el contenido de `origen`."""
    libro = load_workbook(destino_path)
    if HOJA in libro.sheetnames:
        libro.remove(libro[HOJA])

    nueva = libro.create_sheet(title=HOJA)
    for i, fila in enumerate(origen.iter_rows(values_only=True), start=1):
        for j, valor in enumerate(fila, start=1):
            nueva[f"{get_column_letter(j)}{i}"] = valor
    libro.save(destino_path)


def main() -> None:
    base = carpeta_planes()
    destino = base / SUBCARPETA_DESTINO
    if not destino.is_dir():
        sys.exit(f"❌ No existe la carpeta de destino: {destino}")

    origen = hoja_del_template(base)
    archivos = archivos_destino(destino)
    if not archivos:
        sys.exit(f"❌ No hay archivos .xlsx en {destino}")

    print(f"\n📁 Carpeta:  {destino}")
    print(f"📄 Template: {base / NOMBRE_TEMPLATE}  (hoja '{HOJA}')")
    print(f"\nSe va a reemplazar la hoja '{HOJA}' en {len(archivos)} archivo(s):")
    for archivo in archivos:
        marca = "reemplaza" if HOJA in load_workbook(archivo).sheetnames else "añade"
        print(f"   · {archivo.name}  ({marca})")

    print(f"\n⚠️  Se sobrescribe la hoja '{HOJA}' de cada archivo. Se guarda una "
          "copia de seguridad de cada uno antes de tocarlo.")
    if input("\n¿Continuar? (s/n): ").strip().lower() not in ("s", "si", "sí"):
        sys.exit("Cancelado. No se modificó nada.")

    procesados, errores = 0, []
    for archivo in archivos:
        try:
            copia = backup_file(archivo)
            copiar_hoja(origen, archivo)
            procesados += 1
            print(f"✅ {archivo.name}   (respaldo: {copia.name})")
        except Exception as e:                       # noqa: BLE001
            # Un archivo bloqueado por Excel no debe detener a los demás.
            errores.append(f"{archivo.name}: {e}")
            print(f"❌ {archivo.name}: {e}")

    print(f"\n🎉 Hoja '{HOJA}' copiada a {procesados} de {len(archivos)} archivo(s).")
    if errores:
        print(f"⚠️  {len(errores)} con error; sus respaldos siguen en la carpeta.")


if __name__ == "__main__":
    main()

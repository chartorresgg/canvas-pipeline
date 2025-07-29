import os
import requests
import json
import pandas as pd
from colorama import Fore, init

# Inicializar colorama
init(autoreset=True)

# Token de autenticación
ACCESS_TOKEN = os.getenv('ACCESS_TOKEN')
api_url = 'https://poli.instructure.com/api/v1/'
account_id = 208
headers = {
    "Authorization": f"Bearer {ACCESS_TOKEN}"
}

# Ruta del archivo Excel (misma carpeta que el script)
script_dir = os.path.dirname(os.path.abspath(__file__))
archivo_excel = os.path.join(script_dir, 'GruposPorFranja.xlsx')

# Validar que el archivo exista
if not os.path.isfile(archivo_excel):
    raise FileNotFoundError(f"❌ No se encontró el archivo: {archivo_excel}")

# Leer Excel y eliminar duplicados
df = pd.read_excel(archivo_excel)
print(f"📘 Cursos encontrados en el Excel: {len(df)}")

lista_cursos = list(dict.fromkeys(df['NOMBRE_CURSO']))
print(f"🎓 Cursos únicos a crear: {len(lista_cursos)}\n")

# ID del curso fuente desde donde se copiará el contenido
source_course_id = 65022

# Recorrer las filas del DataFrame
for index, row in df.iterrows():
    curso = row['NOMBRE_CURSO']
    sis_course_id = row['ID SIS'][:25]
    print(f"\n➡️ Creando curso: {curso} ({sis_course_id})")

    # Crear curso en Canvas
    url = f'{api_url}accounts/{account_id}/courses'
    payload = {
        "course[name]": curso,
        "course[course_code]": curso,
        "course[sis_course_id]": sis_course_id,
        "course[enroll_me]": "false",
        "course[term_id]": 1138,
        "offer": "true"
    }

    r = requests.post(url=url, headers=headers, data=payload)
    status_color = Fore.GREEN if r.status_code == 200 else Fore.RED
    print(status_color + f"{r.status_code} >> {r.reason}")

    if r.status_code == 200:
        response = r.json()
        course_id = response["id"]
        print(f"✅ Curso creado: {curso} - ID: {course_id}")

        # Guardar en archivo.txt en misma carpeta del script
        archivo_txt = os.path.join(script_dir, 'archivo.txt')
        with open(archivo_txt, 'a', encoding='utf-8') as archivo:
            archivo.write(f"{curso}, {course_id}\n")

        # Iniciar la migración de contenido
        url = f'{api_url}courses/{course_id}/content_migrations'
        payload = {
            "migration_type": "course_copy_importer",
            "settings[source_course_id]": str(source_course_id)
        }

        r = requests.post(url=url, headers=headers, data=payload)
        status_color = Fore.GREEN if r.status_code == 200 else Fore.RED
        print(status_color + f"{r.status_code} >> {r.reason}")

        if r.status_code == 200:
            response = r.json()
            print(f"📦 Migración iniciada para el curso: {curso}")
        else:
            print(f"⚠️ Falló la migración para el curso: {curso}")
    else:
        print(f"❌ No se pudo crear el curso: {curso}")

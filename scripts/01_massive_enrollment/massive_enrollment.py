import os
import requests
import pandas as pd
from colorama import Fore, Style, init

# Inicializar colorama
init(autoreset=True)

# === CONFIGURACIÓN ===
API_URL = 'https://poli.instructure.com/api/v1'
ACCESS_TOKEN = os.getenv('ACCESS_TOKEN')  # Usa variables de entorno por seguridad

if not ACCESS_TOKEN:
    print(Fore.RED + "❌ No se encontró el token de acceso. Define la variable de entorno ACCESS_TOKEN.")
    exit(1)

HEADERS = {
    "Authorization": f"Bearer {ACCESS_TOKEN}"
}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_FILE = os.path.join(SCRIPT_DIR, "matriculaciones.xlsx")


# === FUNCIONES ===

def matricular_usuario(course_id, user_id, role_id):
    url = f"{API_URL}/courses/{course_id}/enrollments"
    data = {
        "enrollment[user_id]": user_id,
        "enrollment[enrollment_state]": "active",
        "enrollment[role_id]": role_id
    }

    response = requests.post(url, headers=HEADERS, data=data)
    return response

def desmatricular_usuario(course_id, user_id):
    url = f"{API_URL}/courses/{course_id}/enrollments?user_id={user_id}"
    response = requests.get(url, headers=HEADERS)

    if response.status_code == 200:
        enrollments = response.json()
        for enr in enrollments:
            enrollment_id = enr["id"]
            del_url = f"{API_URL}/courses/{course_id}/enrollments/{enrollment_id}"
            del_resp = requests.delete(del_url, headers=HEADERS, params={"task": "delete"})
            return del_resp
    return response

# === FLUJO PRINCIPAL ===

def main():
    try:
        df = pd.read_excel(EXCEL_FILE)
    except Exception as e:
        print(Fore.RED + f"❌ Error al leer el archivo Excel: {e}")
        return

    for i, row in df.iterrows():
        try:
            action = int(row["Matriculación"])
            role_id = int(row["role"])
            user_id = int(row["id_user"])
            course_id = int(row["url_course"])
        except Exception as e:
            print(Fore.YELLOW + f"⚠️ Fila {i+2}: Datos inválidos - {e}")
            continue

        if action == 1:
            print(Fore.CYAN + f"📥 Matriculando usuario {user_id} en curso {course_id} con rol {role_id}...")
            res = matricular_usuario(course_id, user_id, role_id)
        else:
            print(Fore.MAGENTA + f"📤 Desmatriculando usuario {user_id} del curso {course_id}...")
            res = desmatricular_usuario(course_id, user_id)

        if res.status_code in [200, 201, 204]:
            print(Fore.GREEN + "✅ Éxito")
        else:
            print(Fore.RED + f"❌ Error {res.status_code}: {res.text}")

if __name__ == "__main__":
    main()

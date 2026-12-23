"""
Cargue de contenidos de Aulas Máster a Canvas (v3, sobre canvas_toolkit).

Pipeline: (curso nuevo desde plantilla | curso existente) → extraer ZIP →
normalizar estructura de carpetas → subir archivos → detectar contenido
interactivo → actualizar páginas → vincular PDFs a actividades.

Insumos:
- ZIP del aula: se busca en AULAS_MASTER_ZIP_DIR (variable de entorno);
  por defecto, la carpeta Documentos del usuario actual.
- Recursos del proceso (versionados junto a este script):
  templates_aulasmaster.xlsx, GM_ESC562.xlsx, course_front.html.
  La hoja "Cargar" de GM_ESC562.xlsx se llena para CADA módulo.

Arranca preguntando simulación (dry-run) o ejecución real. La simulación
recorre todo el proceso leyendo de Canvas (la plantilla elegida o el curso
existente) sin escribir, y deja en data/03_aulas_master/ un Excel con cada
cambio que haría.

NO CONFUNDIR con contents_migration.py, en esta misma carpeta: aquel copia un
aula máster que YA existe en Canvas hacia sus NRC hijos, sin ZIP de por medio.
Este construye el aula máster a partir del ZIP del proveedor. Ver README.md.
"""

import os
import re
import shutil
import sys
import time
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd
import requests
from colorama import Fore, init

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit.cli import preguntar_modo
from canvas_toolkit.io_utils import (
    carpeta_script, generate_timestamp, get_output_dir, save_excel,
)
from canvas_toolkit import CanvasClient, CanvasAPIError, config

init(autoreset=True)

ACCOUNT_ID = int(config.CANVAS_ACCOUNT_ID)

# Carpeta donde el operador deja el ZIP del aula. Configurable por entorno
# para no depender de la máquina/usuario (antes: C:\Users\ceguzman\Documents).
ZIP_DIR = Path(os.getenv("AULAS_MASTER_ZIP_DIR", str(Path.home() / "Documents")))

SCRIPT_DIR = str(carpeta_script(__file__))
plantilla_excel_path = os.path.join(SCRIPT_DIR, 'templates_aulasmaster.xlsx')

# ID que hace de curso nuevo en una simulación: no existe en Canvas.
CURSO_SIMULADO = 0


class _RespuestaSimulada:
    status_code = 200
    ok = True
    text = ""

    def __init__(self, datos):
        self._datos = datos

    def json(self):
        return self._datos


class ClienteSimulado:
    """Lee de Canvas y anota las escrituras en vez de hacerlas.

    El curso nuevo no existe en una simulación, así que sus lecturas se
    responden con la plantilla de la que se copiaría: es lo que tendría."""

    def __init__(self, real):
        self._real = real
        self._origen = None
        self._archivos = []
        self.escrituras = []

    def _lectura(self, endpoint):
        prefijo = f"courses/{CURSO_SIMULADO}/"
        if endpoint.startswith(prefijo):
            return f"courses/{self._origen}/{endpoint[len(prefijo):]}"
        return endpoint

    def anotar(self, accion, destino):
        self.escrituras.append({"Acción": accion, "Destino": destino})

    def request(self, method, endpoint, **kwargs):
        if method.upper() == "GET":
            if "/content_migrations/" in endpoint:
                return _RespuestaSimulada({"workflow_state": "completed"})
            return self._real.request(method, self._lectura(endpoint), **kwargs)

        partes = endpoint.split("/")
        recurso = partes[-1]
        datos = kwargs.get("json") or kwargs.get("data") or {}
        if partes[0] == "accounts":
            nombre = datos.get("course[name]", "")
            self.anotar("Crear curso", nombre)
            return _RespuestaSimulada({"id": CURSO_SIMULADO, "name": nombre})
        if recurso == "content_migrations":
            self._origen = datos["settings"]["source_course_id"]
            self.anotar("Copiar plantilla", f"curso {self._origen}")
            return _RespuestaSimulada({"id": 0})
        if recurso == "pages":
            titulo = datos["wiki_page"]["title"]
            self.anotar("Crear página", titulo)
            return _RespuestaSimulada(
                {"url": titulo.lower().replace(" - ", "-").replace(" ", "-")})
        tipo = {"pages": "Actualizar página", "assignments": "Actualizar actividad",
                "discussion_topics": "Actualizar foro"}.get(partes[-2], method)
        self.anotar(tipo, recurso)
        return _RespuestaSimulada({"id": recurso})

    def paginate(self, endpoint, **kwargs):
        yield from self._real.paginate(self._lectura(endpoint), **kwargs)
        if endpoint.endswith("/files"):
            yield from self._archivos

    def subir(self, nombre, ruta_relativa):
        archivo = {"id": len(self._archivos) + 1, "display_name": nombre}
        self._archivos.append(archivo)
        self.anotar("Subir archivo", ruta_relativa)
        return archivo["id"]


# Cliente compartido; se inicializa en main() (permite importar el módulo
# sin token, p. ej. para pruebas de las funciones puras).
client: CanvasClient = None


def api(method, endpoint, **kwargs):
    """Petición a Canvas vía CanvasClient (reintentos + backoff 429).
    Lanza CanvasAPIError si la respuesta no es 2xx — equivalente al
    raise_for_status() del código anterior."""
    response = client.request(method, endpoint, **kwargs)
    if not (200 <= response.status_code < 300):
        raise CanvasAPIError(endpoint=endpoint, status_code=response.status_code,
                             body=response.text)
    return response

# ---------------------- FUNCIONES ----------------------

def cargar_plantillas(path_excel):
    df = pd.read_excel(path_excel)
    df.columns = [col.strip().upper() for col in df.columns]
    return df

def solicitar_seleccion(df):
    print(Fore.YELLOW + "\nSeleccione el DISEÑO INSTRUCCIONAL:")
    disenos = df['DISEÑO INSTRUCCIONAL'].unique()
    for i, d in enumerate(disenos, 1):
        print(f"{i}. {d}")
    diseno = disenos[int(input("Opción: ")) - 1]

    print(Fore.YELLOW + "\nSeleccione el NIVEL DE FORMACIÓN:")
    niveles = df['NIVEL DE FORMACIÓN'].unique()
    for i, n in enumerate(niveles, 1):
        print(f"{i}. {n}")
    nivel = niveles[int(input("Opción: ")) - 1]

    print(Fore.YELLOW + "\nSeleccione la TIPOLOGÍA:")
    tipologias = df[(df['DISEÑO INSTRUCCIONAL'] == diseno)]['TIPOLOGÍA'].unique()
    for i, t in enumerate(tipologias, 1):
        print(f"{i}. {t}")
    tipologia = tipologias[int(input("Opción: ")) - 1]

    plantilla = df[
        (df['DISEÑO INSTRUCCIONAL'] == diseno) &
        (df['NIVEL DE FORMACIÓN'] == nivel) &
        (df['TIPOLOGÍA'] == tipologia)
    ].iloc[0]

    print(Fore.GREEN + f"\nPlantilla seleccionada: {plantilla['NOMBRE DE LA PLANTILLA']} (ID: {plantilla['ID URL DE LA PLANTILLA']})")
    return plantilla['ID URL DE LA PLANTILLA']

def solicitar_opcion_curso():
    """
    Solicita al usuario si desea crear un curso nuevo o usar uno existente
    """
    print(Fore.YELLOW + "\n¿Qué desea hacer?")
    print("1. Crear un CURSO NUEVO duplicando la plantilla")
    print("2. Usar un CURSO EXISTENTE (solo subir contenido)")
    
    while True:
        try:
            opcion = int(input("Opción (1 o 2): "))
            if opcion in [1, 2]:
                return opcion
            else:
                print(Fore.RED + "❌ Por favor, ingrese 1 o 2")
        except ValueError:
            print(Fore.RED + "❌ Por favor, ingrese un número válido")

def solicitar_course_id():
    """
    Solicita al usuario el ID del curso existente
    """
    print(Fore.YELLOW + "\nIngrese el ID del curso existente:")
    while True:
        try:
            course_id = int(input("ID del curso: "))
            return course_id
        except ValueError:
            print(Fore.RED + "❌ Por favor, ingrese un ID numérico válido")

def crear_curso(nombre_curso):
    data = {
        "course[name]": nombre_curso,
        "course[course_code]": nombre_curso,
        "course[is_public]": False,
        "course[license]": "private",
        "enroll_me": True
    }
    response = api("POST", f"accounts/{ACCOUNT_ID}/courses", data=data)
    nuevo_curso = response.json()
    print(Fore.GREEN + f"✅ Curso creado: {nuevo_curso['name']} (ID: {nuevo_curso['id']})")
    return nuevo_curso['id']

def copiar_contenido_plantilla(origen_id, destino_id):
    json_data = {
        "migration_type": "course_copy_importer",
        "settings": {
            "source_course_id": int(origen_id)
        }
    }
    response = api("POST", f"courses/{destino_id}/content_migrations", json=json_data)
    migration = response.json()
    print(Fore.YELLOW + f"📦 Copiando contenido desde plantilla (Migration ID: {migration['id']})")
    return migration['id']

def esperar_migracion(course_id, migration_id):
    while True:
        estado = api("GET", f"courses/{course_id}/content_migrations/{migration_id}").json()
        if estado['workflow_state'] == 'completed':
            print(Fore.GREEN + "✅ Migración completada.")
            break
        elif estado['workflow_state'] == 'failed':
            raise Exception("❌ La migración falló.")
        print(Fore.YELLOW + "⌛ Esperando que termine la migración...")
        time.sleep(5)

def extraer_zip(local_zip, destino):
    with zipfile.ZipFile(local_zip, 'r') as zip_ref:
        zip_ref.extractall(destino)
    print(Fore.GREEN + f'ZIP extraído en: {destino}')

def corregir_estructura_contenido(ruta_base):
    print(Fore.YELLOW + "\n🔧 Verificando y corrigiendo estructura de carpetas...")

    # 1. Renombrar carpeta '1. Archivos'
    carpeta_1archivos_real = None
    for carpeta in os.listdir(ruta_base):
        if carpeta.lower().startswith("1") and "archivo" in carpeta.lower():
            carpeta_1archivos_real = os.path.join(ruta_base, carpeta)
            break

    if not carpeta_1archivos_real:
        raise FileNotFoundError("❌ No se encontró la carpeta tipo '1. Archivos'.")

    ruta_1archivos = os.path.join(ruta_base, "1. Archivos")
    if carpeta_1archivos_real != ruta_1archivos:
        os.rename(carpeta_1archivos_real, ruta_1archivos)
        print(Fore.GREEN + f"✅ Carpeta renombrada a: {ruta_1archivos}")
    else:
        print(Fore.CYAN + "ℹ Carpeta '1. Archivos' ya tiene el nombre correcto.")

    # 2. Renombrar subcarpetas internas
    nombres_correctos = {
        # Variaciones de la carpeta: Presentación.
        "presentacion": "1. Presentación",
        "presentación": "1. Presentación",
        "Presentación": "1. Presentación",
        "presentación": "1. Presentación",
        "Presentación": "1. Presentación",
        "presentación": "1. Presentación",
        "Presentación": "1. Presentación",
        "presentación": "1. Presentación",

        # Variaciones de la carpeta: Material fundamental.
        "materialfundamental": "2. Material fundamental",
        "Material Fundamental": "2. Material fundamental",
        "material fundamental": "2. Material fundamental",
        "material Fundamental": "2. Material fundamental",
        "Material fundamental": "2. Material fundamental",

        # Variaciones de la carpeta: Material de trabajo.
        "materialdetrabajo": "3. Material de trabajo",
        "Material de trabajo": "3. Material de trabajo",
        "Material de Trabajo": "3. Material de trabajo",
        "material de trabajo": "3. Material de trabajo",
        "material de Trabajo": "3. Material de trabajo",
        "Material de Trabajo": "3. Material de trabajo",
        "material de Trabajo": "3. Material de trabajo",

        # Variaciones de la carpeta: Complementos.
        "materialcomplementario": "4. Complementos",
        "materialcomplementarios": "4. Complementos",
        "MaterialComplementarios": "4. Complementos",
        "MaterialComplementario": "4. Complementos",
        "Material Complementario": "4. Complementos",
        "complemento": "4. Complementos",
        "complementos": "4. Complementos",
        "Complementos": "4. Complementos",
        "Complemento": "4. Complementos",
        "complementaria": "4. Complementos",
        "complementarias": "4. Complementos",
        "complementarios": "4. Complementos",
        "Complementarios": "4. Complementos",

        # Varaciones de la carpeta: Cierre.
        "cierre": "5. Cierre",
        "Cierre": "5. Cierre"
        
    }

    for subcarpeta in os.listdir(ruta_1archivos):
        ruta_actual = os.path.join(ruta_1archivos, subcarpeta)
        if not os.path.isdir(ruta_actual):
            continue

        nombre_limpio = subcarpeta.lower().replace(" ", "").replace("_", "").replace(".", "")
        for clave, nombre_correcto in nombres_correctos.items():
            if clave in nombre_limpio:
                ruta_nueva = os.path.join(ruta_1archivos, nombre_correcto)
                if ruta_actual != ruta_nueva:
                    os.rename(ruta_actual, ruta_nueva)
                    print(Fore.GREEN + f"🔄 Subcarpeta '{subcarpeta}' → '{nombre_correcto}'")
                break
        else:
            print(Fore.YELLOW + f"⚠ Subcarpeta no reconocida: {subcarpeta}")

    # 3. Renombrar archivos PDF en '2. Material fundamental' (MEJORADO)
    ruta_matfund = os.path.join(ruta_1archivos, "2. Material fundamental")
    if os.path.isdir(ruta_matfund):
        print(Fore.YELLOW + "\n📂 Renombrando archivos PDF en '2. Material fundamental'...")
        
        # Obtener todos los archivos PDF
        archivos_pdf = [archivo for archivo in os.listdir(ruta_matfund) if archivo.lower().endswith(".pdf")]
        
        # Diccionario para agrupar archivos por unidad y tipo
        archivos_por_unidad_tipo = {}
        
        # Primera pasada: clasificar y detectar archivos múltiples
        for archivo in archivos_pdf:
            nombre_limpio = archivo.lower()

            # Detectar unidad
            match_unidad = re.search(r'u\s?(\d)', nombre_limpio) or re.search(r'unidad\s?(\d)', nombre_limpio)
            if not match_unidad:
                print(Fore.RED + f"❌ No se detectó unidad en: {archivo}")
                continue
            unidad = match_unidad.group(1)

            # Detectar tipo
            tipo = ""
            if nombre_limpio.startswith("mf") or nombre_limpio.endswith("mf"):
                tipo = "Material_Fundamental"
            elif "material" in nombre_limpio and "fundamental" in nombre_limpio:
                tipo = "Material_Fundamental"
            elif "lectura" in nombre_limpio:
                tipo = "Lectura_Fundamental"
            elif "formativa" in nombre_limpio:
                tipo = "Actividad_Formativa"
            elif "sumativa" in nombre_limpio:
                tipo = "Actividad_Sumativa"
            elif "actividad" in nombre_limpio:
                tipo = "Actividad"
            else:
                tipo = "Desconocido"

            if tipo == "Desconocido":
                print(Fore.RED + f"⚠ Tipo no reconocido para archivo: {archivo}")
                continue

            # Detectar si ya tiene número secuencial
            numero_existente = None
            match_numero = re.search(r'(\d+)\s*\.pdf$', archivo, re.IGNORECASE)
            if match_numero:
                numero_existente = int(match_numero.group(1))
            
            # También buscar patrones como "Lectura_1", "Lectura_2", etc.
            match_numero_guion = re.search(r'_(\d+)', archivo)
            if match_numero_guion and not numero_existente:
                numero_existente = int(match_numero_guion.group(1))

            # Agrupar por unidad y tipo
            clave = f"U{unidad}_{tipo}"
            if clave not in archivos_por_unidad_tipo:
                archivos_por_unidad_tipo[clave] = []
            
            archivos_por_unidad_tipo[clave].append({
                'archivo_original': archivo,
                'numero_existente': numero_existente,
                'unidad': unidad,
                'tipo': tipo
            })

        # Segunda pasada: renombrar con numeración apropiada
        for clave, lista_archivos in archivos_por_unidad_tipo.items():
            # Ordenar por número existente si lo tienen, o por nombre
            lista_archivos.sort(key=lambda x: (x['numero_existente'] or 0, x['archivo_original']))
            
            for i, info_archivo in enumerate(lista_archivos):
                archivo_original = info_archivo['archivo_original']
                unidad = info_archivo['unidad']
                tipo = info_archivo['tipo']
                
                # Si hay múltiples archivos del mismo tipo y unidad, agregar número secuencial
                if len(lista_archivos) > 1:
                    # Usar el número existente si está disponible, sino usar índice + 1
                    numero_secuencial = info_archivo['numero_existente'] if info_archivo['numero_existente'] else i + 1
                    nombre_nuevo = f"U{unidad}_{tipo}_{numero_secuencial}.pdf"
                else:
                    # Solo un archivo, no necesita número
                    nombre_nuevo = f"U{unidad}_{tipo}.pdf"

                ruta_actual = os.path.join(ruta_matfund, archivo_original)
                ruta_nueva = os.path.join(ruta_matfund, nombre_nuevo)

                if ruta_actual != ruta_nueva and not os.path.exists(ruta_nueva):
                    os.rename(ruta_actual, ruta_nueva)
                    print(Fore.GREEN + f"🔄 '{archivo_original}' → '{nombre_nuevo}'")
                elif ruta_actual == ruta_nueva:
                    print(Fore.CYAN + f"ℹ '{archivo_original}' ya tiene el nombre correcto.")
                else:
                    print(Fore.YELLOW + f"⚠ No se pudo renombrar '{archivo_original}' → '{nombre_nuevo}' (ya existe)")

    else:
        print(Fore.YELLOW + "⚠ No existe carpeta '2. Material fundamental'. Omitiendo renombramiento de archivos.")

    # 4. Renombrar archivos PDF en '4. Complementos' (MEJORADO)
    ruta_complementos = os.path.join(ruta_1archivos, "4. Complementos")
    if os.path.isdir(ruta_complementos):
        print(Fore.YELLOW + "\n📂 Renombrando archivos PDF en '4. Complementos'...")
        
        # Obtener todos los archivos PDF
        archivos_pdf_comp = [archivo for archivo in os.listdir(ruta_complementos) if archivo.lower().endswith(".pdf")]
        
        # Diccionario para agrupar archivos por unidad
        archivos_por_unidad_comp = {}
        
        # Primera pasada: clasificar
        for archivo in archivos_pdf_comp:
            nombre_limpio = archivo.lower()
            match_unidad = re.search(r'u\s?(\d)', nombre_limpio) or re.search(r'unidad\s?(\d)', nombre_limpio)
            if not match_unidad:
                print(Fore.RED + f"❌ No se detectó unidad en: {archivo}")
                continue
            unidad = match_unidad.group(1)

            # Detectar número existente
            numero_existente = None
            match_numero = re.search(r'(\d+)\s*\.pdf$', archivo, re.IGNORECASE)
            if match_numero:
                numero_existente = int(match_numero.group(1))
            
            match_numero_guion = re.search(r'_(\d+)', archivo)
            if match_numero_guion and not numero_existente:
                numero_existente = int(match_numero_guion.group(1))

            # Agrupar por unidad
            clave_comp = f"U{unidad}"
            if clave_comp not in archivos_por_unidad_comp:
                archivos_por_unidad_comp[clave_comp] = []
            
            archivos_por_unidad_comp[clave_comp].append({
                'archivo_original': archivo,
                'numero_existente': numero_existente,
                'unidad': unidad
            })

        # Segunda pasada: renombrar complementarios
        for clave_comp, lista_archivos_comp in archivos_por_unidad_comp.items():
            # Ordenar por número existente si lo tienen, o por nombre
            lista_archivos_comp.sort(key=lambda x: (x['numero_existente'] or 0, x['archivo_original']))
            
            for i, info_archivo in enumerate(lista_archivos_comp):
                archivo_original = info_archivo['archivo_original']
                unidad = info_archivo['unidad']
                
                # Si hay múltiples archivos complementarios para la misma unidad
                if len(lista_archivos_comp) > 1:
                    numero_secuencial = info_archivo['numero_existente'] if info_archivo['numero_existente'] else i + 1
                    nombre_nuevo = f"U{unidad}_Lectura_Complementaria_{numero_secuencial}.pdf"
                else:
                    nombre_nuevo = f"U{unidad}_Lectura_Complementaria.pdf"

                ruta_actual = os.path.join(ruta_complementos, archivo_original)
                ruta_nueva = os.path.join(ruta_complementos, nombre_nuevo)

                if ruta_actual != ruta_nueva and not os.path.exists(ruta_nueva):
                    os.rename(ruta_actual, ruta_nueva)
                    print(Fore.GREEN + f"🔄 '{archivo_original}' → '{nombre_nuevo}'")
                elif ruta_actual == ruta_nueva:
                    print(Fore.CYAN + f"ℹ '{archivo_original}' ya tiene el nombre correcto.")
                else:
                    print(Fore.YELLOW + f"⚠ No se pudo renombrar '{archivo_original}' → '{nombre_nuevo}' (ya existe)")

    else:
        print(Fore.YELLOW + "⚠ No existe carpeta '4. Complementos'. Omitiendo renombramiento de archivos.")

    print(Fore.GREEN + "✅ Corrección de estructura completada.")





def encontrar_1_archivos(base_folder):
    for root, dirs, files in os.walk(base_folder):
        if "1. Archivos" in dirs:
            return os.path.join(root, "1. Archivos")
    raise FileNotFoundError("No se encontró la carpeta '1. Archivos'.")

def subir_archivo(course_id, full_path, relative_path):
    """
    Sube un archivo al curso de Canvas con manejo mejorado de errores
    """
    file_name = os.path.basename(full_path)
    parent_folder_path = os.path.dirname(relative_path).replace("\\", "/")
    
    # Validaciones previas
    if not os.path.exists(full_path):
        print(Fore.RED + f"❌ Archivo no existe: {full_path}")
        return None
        
    try:
        file_size = os.path.getsize(full_path)
    except OSError as e:
        print(Fore.RED + f"❌ Error obteniendo tamaño de archivo {file_name}: {e}")
        return None
    
    # Límite de tamaño (Canvas típicamente permite hasta 500MB)
    MAX_FILE_SIZE = 500 * 1024 * 1024  # 500MB
    if file_size > MAX_FILE_SIZE:
        print(Fore.YELLOW + f"⚠ Archivo muy grande ({file_size/1024/1024:.1f}MB): {file_name}")
        return None
    
    # Sanitizar nombre de archivo
    safe_file_name = sanitize_filename(file_name)
    
    if isinstance(client, ClienteSimulado):
        return client.subir(safe_file_name, relative_path)

    params = {
        'name': safe_file_name,
        'parent_folder_path': f'/{parent_folder_path}' if parent_folder_path else '/',
        'size': file_size,
        'on_duplicate': 'rename'
    }

    try:
        # Paso 1: Inicializar la subida (API Canvas, vía cliente con reintentos)
        response = client.request("POST", f"courses/{course_id}/files", data=params)

        if not (200 <= response.status_code < 300):
            print(Fore.RED + f"❌ Error {response.status_code} iniciando subida para {file_name}")
            print(Fore.RED + f"   Respuesta: {response.text}")
            return None

        upload_info = response.json()

        upload_url = upload_info['upload_url']
        upload_params = upload_info['upload_params']

        # Paso 2: Subir el archivo a la URL pre-firmada que entrega Canvas.
        # Esta URL es externa al API (no lleva token), por eso va con
        # requests directo y no por el CanvasClient.
        with open(full_path, 'rb') as f:
            files = {'file': (safe_file_name, f)}
            upload_response = requests.post(
                upload_url,
                data=upload_params,
                files=files,
                timeout=300  # 5 minutos para archivos grandes
            )
            
            if upload_response.status_code == 400:
                print(Fore.RED + f"❌ Error 400 subiendo {file_name}")
                print(Fore.RED + f"   Respuesta: {upload_response.text}")
                return None
                
            upload_response.raise_for_status()

        # Paso 3: Confirmar la subida
        if upload_response.status_code == 201:
            file_info = upload_response.json()
            print(Fore.CYAN + f'✅ Subido: {relative_path}')
            return file_info['id']
        else:
            # Manejo de redirección 3xx (la confirmación sí es API Canvas)
            location = upload_response.headers.get('Location')
            if location:
                confirm_response = api("GET", location)
                file_info = confirm_response.json()
                print(Fore.CYAN + f'✅ Subido: {relative_path}')
                return file_info['id']
            else:
                print(Fore.RED + f"❌ Respuesta inesperada subiendo {file_name}: {upload_response.status_code}")
                return None

    except requests.exceptions.Timeout:
        print(Fore.RED + f"❌ Timeout subiendo {file_name}")
        return None
    except requests.exceptions.RequestException as e:
        print(Fore.RED + f"❌ Error de red subiendo {file_name}: {e}")
        return None
    except Exception as e:
        print(Fore.RED + f"❌ Error inesperado subiendo {file_name}: {e}")
        return None

def sanitize_filename(filename):
    """
    Sanitiza el nombre del archivo para evitar problemas con caracteres especiales
    """
    # Caracteres problemáticos en nombres de archivo
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    
    # Limitar longitud del nombre
    if len(filename) > 255:
        name, ext = os.path.splitext(filename)
        filename = name[:250-len(ext)] + ext
    
    return filename

def actualizar_pagina_con_iframe(course_id, page_url, file_id):
    html = f"""
<p>
    <iframe style="width: 100%; height: 100vh; border: none;"
            src="https://poli.instructure.com/courses/{course_id}/files/{file_id}/download"
            data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
            data-api-returntype="File">
    </iframe>
</p>
"""
    data = {"wiki_page": {"body": html, "editing_roles": "teachers"}}
    api("PUT", f"courses/{course_id}/pages/{page_url}", json=data)
    print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")

def actualizar_pagina_complementaria(course_id, page_url, file_id, unidad):
    boton = f"00LC0{unidad}.png"
    html = f"""
<p><img id="22169" role="presentation"
        src="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialcomplementario.png" alt=""
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialcomplementario.png"
        data-api-returntype="File" /></p>
<p><a class="toModal" title="Lectura" href="https://poli.instructure.com/courses/{course_id}/files/{file_id}?wrap=1"
        target="_blank" rel="noopener"
        data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
        data-api-returntype="File"><span class="iconos"><img id="20594" style="width: 185px;"
            src="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}" alt="lectura"
            data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}"
            data-api-returntype="File" /></span></a></p>
"""
    data = {"wiki_page": {"body": html, "editing_roles": "teachers"}}
    api("PUT", f"courses/{course_id}/pages/{page_url}", json=data)
    print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")

def actualizar_pagina_material_trabajo(course_id, page_url, archivos_ids):
    encabezado = """
<p><span class="iconos"><img id="20600" src="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialtrabajo.png"
                        alt="Bannermaterialtrabajo.png"
                        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialtrabajo.png"
                        data-api-returntype="File" /></span></p>
"""

    contenido_botones = "<p>"

    # Botones dinámicos de los archivos
    for path, file_id in archivos_ids.items():
        if path.startswith("3. Material de trabajo/"):
            try:
                nombre_archivo = os.path.basename(path)
                if nombre_archivo.startswith("U") and nombre_archivo[1].isdigit():
                    unidad = nombre_archivo[1]
                    boton = f"05MT0{unidad}.png"
                    boton_html = f"""
<a class="toModal" title="Lectura" href="https://poli.instructure.com/courses/{course_id}/files/{file_id}?wrap=1"
    target="_blank" rel="noopener"
    data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
    data-api-returntype="File">
    <span class="iconos">
        <img id="20594" style="width: 185px;"
             src="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}"
             alt="lectura"
             data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}"
             data-api-returntype="File" />
    </span>
</a>"""
                    contenido_botones += boton_html
            except Exception as e:
                print(Fore.YELLOW + f"⚠ Error procesando archivo '{path}': {e}")

    # Botones fijos de CREA y Caja de Herramientas
    contenido_botones += """
<a title="CREA" href="https://www.poli.edu.co/crea" target="_blank" rel="noopener"
   data-api-endpoint="https://www.poli.edu.co/crea" data-api-returntype="File">
    <span class="iconos">
        <img id="20594" style="width: 185px;"
             src="https://imgact.poligran.edu.co/dise_Instruc_v1/btn_crea.png"
             alt="lectura"
             data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/btn_crea.png"
             data-api-returntype="File" />
    </span>
</a>
<a title="Caja de Herramientas" href="https://www.poli.edu.co/crea/caja-de-herramientas" target="_blank" rel="noopener"
   data-api-endpoint="https://www.poli.edu.co/crea/caja-de-herramientas" data-api-returntype="File">
    <span class="iconos">
        <img id="20594" style="width: 185px;"
             src="https://imgact.poligran.edu.co/dise_Instruc_v1/btn_herramientas.png"
             alt="lectura"
             data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/btn_herramientas.png"
             data-api-returntype="File" />
    </span>
</a>"""

    contenido_botones += "</p>"

    html_final = encabezado + contenido_botones

    data = {"wiki_page": {"body": html_final, "editing_roles": "teachers"}}
    api("PUT", f"courses/{course_id}/pages/{page_url}", json=data)
    print(Fore.GREEN + f"✅ Página '{page_url}' actualizada correctamente.")


import re

def actualizar_front_del_curso(course_id, nombre_curso):
    ruta_excel = os.path.join(SCRIPT_DIR, 'GM_ESC562.xlsx')
    ruta_html = os.path.join(SCRIPT_DIR, 'course_front.html')

    with open(ruta_html, 'r', encoding='utf-8') as f:
        template_html = f.read()

    df = pd.read_excel(ruta_excel, sheet_name="Cargar", header=None)
    contenido = {str(df.iloc[i, 0]).strip().lower(): str(df.iloc[i, 1]).strip() for i in range(len(df))}

    url_video = contenido.get("url video inicial", "")
    texto_inicio = contenido.get("párrafo de inicio", "")
    texto_u1 = contenido.get("párrafo de introducción 1", "")
    texto_u2 = contenido.get("párrafo de introducción 2", "")
    texto_u3 = contenido.get("párrafo de introducción 3", "")
    texto_u4 = contenido.get("párrafo de introducción 4", "")
    texto_cierre = contenido.get("párrafo de cierre", "")

    if not url_video:
        raise ValueError("❌ No se encontró la URL del video en el archivo Excel.")

    html = template_html
    html = html.replace('<h2 class="course_title">INSERTAR NOMBRE DEL CURSO</h2>', f'<h2 class="course_title">{nombre_curso}</h2>')
    html = html.replace('src="INSERTAR URL DEL VÍDEO"', f'src="{url_video}"')
    html = html.replace("courses/81673", f"courses/{course_id}")

    # Función auxiliar para reemplazo de cada módulo
    def reemplazar_modulo(html, modulo, nuevo_texto):
        pattern = rf'(<p class="modulo-title-2">\s*{modulo}\s*</p>[\s\S]*?<div class="modulo-desc">)([\s\S]*?)(</div>)'
        return re.sub(pattern, rf'\1{nuevo_texto}\3', html, flags=re.IGNORECASE)

    html = reemplazar_modulo(html, "INICIO", texto_inicio)
    html = reemplazar_modulo(html, "UNIDAD 1", texto_u1)
    html = reemplazar_modulo(html, "UNIDAD 2", texto_u2)
    html = reemplazar_modulo(html, "UNIDAD 3", texto_u3)
    html = reemplazar_modulo(html, "UNIDAD 4", texto_u4)
    html = reemplazar_modulo(html, "CIERRE", texto_cierre)

    data = {"wiki_page": {"body": html, "editing_roles": "teachers"}}
    api("PUT", f"courses/{course_id}/pages/front-del-curso", json=data)
    print(Fore.GREEN + "✅ Página 'front-del-curso' actualizada correctamente.")


# ... [Las demás funciones permanecen igual]

def limpiar_texto(texto):
    texto = str(texto).lower()
    texto = unicodedata.normalize('NFD', texto)
    texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')  # elimina tildes
    texto = texto.replace("_", "").replace("-", "").replace(" ", "")
    return texto



def detectar_contenido_interactivo(archivos_ids):
    """
    Detecta carpetas de Material Fundamental y archivos story.html dentro de ellas
    Maneja tanto nombres enumerados como no enumerados
    Retorna un diccionario con la estructura de contenido interactivo
    """
    contenido_interactivo = {}
    
    print(Fore.YELLOW + "\n🔍 Detectando contenido interactivo...")
    
    for ruta_archivo, file_id in archivos_ids.items():
        # Buscar archivos story.html dentro de carpetas U*_Material fundamental*
        if ruta_archivo.endswith('/story.html'):
            # Extraer información de la ruta
            partes_ruta = ruta_archivo.split('/')
            if len(partes_ruta) >= 3:  # ej: "2. Material fundamental/U1_Material fundamental/story.html"
                carpeta_padre = partes_ruta[0]  # "2. Material fundamental"
                carpeta_contenido = partes_ruta[1]  # "U1_Material fundamental" o "U1_Material fundamental_1"
                
                # Verificar que sea una carpeta de material fundamental
                if carpeta_padre == "2. Material fundamental":
                    # Patrón mejorado para manejar ambos casos:
                    # U1_Material fundamental (sin enumerar)
                    # U1_Material fundamental_1 (enumerado)
                    # Reconocer ambos formatos: MF_U1 y U1_Material fundamental
                    match = re.match(r'MF_U(\d+)(?:_(\d+))?', carpeta_contenido, re.IGNORECASE)
                    if not match:
                        # Intentar formato antiguo si el nuevo no coincide
                        match = re.match(r'U(\d+)_Material\s*fundamental(?:_(\d+))?', carpeta_contenido, re.IGNORECASE)
                    if not match:
                        # Nuevo patrón: U4_MF4, U4_MF3, U4_MF2, U4_MF1, etc.
                        match = re.match(r'U(\d+)_MF(\d+)', carpeta_contenido, re.IGNORECASE)
                    if match:
                        unidad = int(match.group(1))
                        # Si no hay número específico, asignar 1 por defecto (contenido principal)
                        numero_contenido = int(match.group(2)) if match.group(2) else 1
                        
                        # Crear entrada en el diccionario
                        if unidad not in contenido_interactivo:
                            contenido_interactivo[unidad] = []
                        
                        contenido_interactivo[unidad].append({
                            'numero': numero_contenido,
                            'file_id': file_id,
                            'ruta_completa': ruta_archivo,
                            'carpeta': carpeta_contenido,
                            'es_enumerado': match.group(2) is not None  # Flag para saber si tenía número
                        })
                        
                        print(Fore.GREEN + f"   ✅ Detectado: Unidad {unidad} - Contenido {numero_contenido} (ID: {file_id}) - Carpeta: {carpeta_contenido}")
    
    # Ordenar por número de contenido dentro de cada unidad
    for unidad in contenido_interactivo:
        contenido_interactivo[unidad].sort(key=lambda x: x['numero'])
    
    total_contenidos = sum(len(contenidos) for contenidos in contenido_interactivo.values())
    print(Fore.CYAN + f"📊 Total de contenidos interactivos detectados: {total_contenidos}")
    
    return contenido_interactivo

def crear_paginas_contenido_interactivo(course_id, contenido_interactivo):
    """
    Crea páginas en Canvas para cada contenido interactivo detectado
    Maneja nombres tanto para contenidos enumerados como no enumerados
    Retorna un diccionario with las URLs de las páginas creadas
    """
    paginas_creadas = {}
    
    print(Fore.YELLOW + "\n📄 Creando páginas de contenido interactivo...")
    
    for unidad, contenidos in contenido_interactivo.items():
        paginas_creadas[unidad] = []
        
        for contenido in contenidos:
            numero = contenido['numero']
            file_id = contenido['file_id']
            es_enumerado = contenido['es_enumerado']
            
            # Crear título de la página según el tipo de contenido
            if es_enumerado or len(contenidos) > 1:
                # Si está enumerado O hay múltiples contenidos, incluir número
                titulo_pagina = f"Unidad {unidad} - Contenido Interactivo {numero}"
                url_pagina = f"unidad-{unidad}-contenido-interactivo-{numero}"
            else:
                # Si no está enumerado Y es único, no incluir número
                titulo_pagina = f"Unidad {unidad} - Contenido Interactivo"
                url_pagina = f"unidad-{unidad}-contenido-interactivo"
            
            # HTML con iframe que apunta al story.html
            html_content = f"""<p><iframe style="width: 100%; height: 100vh; border: none;" src="https://poli.instructure.com/courses/{course_id}/files/{file_id}/download" loading="lazy" data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}" data-api-returntype="File"></iframe></p>"""
            
            # Crear la página en Canvas
            data = {
                "wiki_page": {
                    "title": titulo_pagina,
                    "body": html_content,
                    "editing_roles": "teachers",
                    "published": True
                }
            }
            
            response = client.request("POST", f"courses/{course_id}/pages", json=data)

            if 200 <= response.status_code < 300:
                pagina_info = response.json()
                paginas_creadas[unidad].append({
                    'numero': numero,
                    'titulo': titulo_pagina,
                    'url': pagina_info['url'],
                    'file_id': file_id,
                    'es_enumerado': es_enumerado
                })
                print(Fore.GREEN + f"   ✅ Página creada/actualizada: {titulo_pagina} (URL: {pagina_info['url']})")
            else:
                print(Fore.RED + f"   ❌ Error creando página {titulo_pagina}: {response.status_code}")
                print(Fore.RED + f"      Respuesta: {response.text}")
    
    return paginas_creadas

def generar_codigo_imagen_interactivo(numero_contenido):
    """
    Genera el código de imagen para el contenido interactivo
    La numeración es secuencial basada en el número del contenido, independiente de la unidad
    """
    # Numeración secuencial simple: 1 -> 022ri01, 2 -> 022ri02, etc.
    return f"022ri{numero_contenido:02d}"

def generar_boton_contenido_interactivo(course_id, pagina_info, numero_contenido):
    """
    Genera el HTML del botón para contenido interactivo
    """
    url_pagina = pagina_info['url']
    es_enumerado = pagina_info['es_enumerado']
    
    # Generar código de imagen basado solo en el número del contenido
    codigo_img = generar_codigo_imagen_interactivo(numero_contenido)
    
    # Determinar título del botón
    if es_enumerado:
        titulo = f"Contenido Interactivo {numero_contenido}"
    else:
        titulo = "Contenido Interactivo"
    
    return f"""<a class="toModal" title="{titulo}" href="https://poli.instructure.com/courses/{course_id}/pages/{url_pagina}" target="_blank" rel="noopener" data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/pages/{url_pagina}" data-api-returntype="Page"><span class="iconos"><img id="20594" style="width: 185px;" src="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" alt="recurso interactivo" data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" data-api-returntype="File" /></span></a>"""


def actualizar_material_fundamental(course_id, archivos_ids, paginas_interactivas=None):
    """
    Actualiza las páginas de Material Fundamental incluyendo contenido interactivo.
    (archivos_ids ahora es parámetro explícito; antes se usaba como global
    implícita definida en el bloque __main__.)
    """
    encabezado_html = """
<p><img id="22169" role="banner de página" src="https://imgact.poligran.edu.co/dise_Instruc_v1/cabezote_mat_fund.png" alt=""
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/cabezote_mat_fund.png"
        data-api-returntype="File" /></p>
"""
    # Leer URLs de videos de introducción del Excel
    ruta_excel = os.path.join(SCRIPT_DIR, 'GM_ESC562.xlsx')
    df_videos = pd.read_excel(ruta_excel, sheet_name="Cargar", header=None)
    videos_introduccion = {}

    print(Fore.YELLOW + "\n📹 Leyendo videos de introducción del Excel...")

    for i in range(len(df_videos)):
        try:
            clave_original = str(df_videos.iloc[i, 0]).strip()
            clave_limpia = limpiar_texto(clave_original)  # Usa la función existente
            
            # Detectar si es un video de introducción
            if "video" in clave_limpia and "introduccion" in clave_limpia:
                # Extraer número de unidad del final
                partes = clave_original.split()
                if partes and partes[-1].isdigit():
                    numero_unidad = int(partes[-1])
                    url_video = str(df_videos.iloc[i, 1]).strip()
                    videos_introduccion[numero_unidad] = url_video
                    print(Fore.GREEN + f"   ✅ Video U{numero_unidad}: {url_video}")
        except Exception as e:
            continue

    if not videos_introduccion:
        print(Fore.YELLOW + "   ⚠️ No se encontraron videos de introducción en el Excel")
    else:
        print(Fore.CYAN + f"   📊 Total videos encontrados: {len(videos_introduccion)}")

    print(Fore.YELLOW + "\n🔄 Actualizando páginas de Material Fundamental...")
    
    for unidad in range(1, 5):
        print(Fore.CYAN + f"\n📝 Procesando Unidad {unidad}...")
        
        botones_lectura = []
        botones_actividad = []
        botones_interactivos = []
        botones_video = []

        # Generar botón de video de introducción si existe
        if unidad in videos_introduccion:
            url_video = videos_introduccion[unidad]
            codigo_img = f"012VINT0{unidad}"
            
            # Validar que la URL no esté vacía
            if url_video and url_video != "nan":
                boton_video_html = f"""<a class="toModal" title="Vídeo de introducción" href="{url_video}" target="_blank" rel="noopener"><span class="iconos"><img id="20605" style="width: 190px;" src="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" alt="video" data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" data-api-returntype="File" /></span></a>"""
                botones_video.append(boton_video_html)
                print(Fore.GREEN + f"   🎥 Video U{unidad}: {codigo_img} → {url_video[:50]}...")
            else:
                print(Fore.YELLOW + f"   ⚠️ URL vacía para video U{unidad}")
        else:
            print(Fore.YELLOW + f"   ℹ️ No hay video de introducción para U{unidad}")

        # Agrupar archivos por tipo y ordenar por número secuencial
        archivos_unidad = {}
        
        for ruta_archivo, file_id in archivos_ids.items():
            if not ruta_archivo.startswith("2. Material fundamental/"):
                continue

            nombre = os.path.basename(ruta_archivo)
            nombre_sin_ext = os.path.splitext(nombre)[0]

            if not nombre.startswith(f"U{unidad}_"):
                continue

            nombre_limpio = limpiar_texto(nombre_sin_ext)

            # Determinar tipo y código de imagen base
            tipo_info = None
            # ✅ DEBE ESTAR PRIMERO
            if "materialfundamental" in nombre_limpio:
                tipo_info = {"tipo": "material", "codigo_base": "013INF00", "categoria": "actividad"}
            elif "lecturafundamental" in nombre_limpio:
                numero_secuencial = None
                match_numero = re.search(r'_(\d+)$', nombre_sin_ext)
                if match_numero:
                    numero_secuencial = int(match_numero.group(1))
                    codigo_lectura = f"02LF{numero_secuencial:02d}"
                else:
                    codigo_lectura = "02LF01"
                tipo_info = {"tipo": "lectura", "codigo_base": codigo_lectura, "categoria": "lectura"}
            elif "formativa" in nombre_limpio:
                tipo_info = {"tipo": "actividad_formativa", "codigo_base": f"04AF0{unidad}", "categoria": "actividad"}
            elif "sumativa" in nombre_limpio:
                if unidad == 2:
                    codigo_img = "03AE01"
                elif unidad == 4:
                    codigo_img = "03AE02"
                else:
                    print(Fore.RED + f"❌ Unidad {unidad} con actividad sumativa no tiene imagen definida.")
                    continue
                tipo_info = {"tipo": "actividad_sumativa", "codigo_base": codigo_img, "categoria": "actividad"}
            elif "actividad" in nombre_limpio:
                tipo_info = {"tipo": "actividad", "codigo_base": f"04AF0{unidad}", "categoria": "actividad"}
            else:
                print(Fore.YELLOW + f"⚠ Archivo desconocido: {nombre_sin_ext}")
                continue

            # Extraer número secuencial si existe (para ordenamiento)
            numero_secuencial = None
            match_numero = re.search(r'_(\d+)$', nombre_sin_ext)
            if match_numero:
                numero_secuencial = int(match_numero.group(1))
            
            # Agrupar por tipo
            tipo_key = tipo_info["tipo"]
            if tipo_key not in archivos_unidad:
                archivos_unidad[tipo_key] = []
            
            archivos_unidad[tipo_key].append({
                'file_id': file_id,
                'nombre_completo': nombre_sin_ext,
                'numero_secuencial': numero_secuencial,
                'tipo_info': tipo_info
            })

        # Procesar cada tipo de archivo
        for tipo_key, lista_archivos in archivos_unidad.items():
            # Ordenar por número secuencial
            lista_archivos.sort(key=lambda x: x['numero_secuencial'] or 0)
            
            for i, archivo_info in enumerate(lista_archivos):
                file_id = archivo_info['file_id']
                nombre_completo = archivo_info['nombre_completo']
                tipo_info = archivo_info['tipo_info']
                codigo_img = tipo_info["codigo_base"]
                
                # Logging para verificar códigos
                # Logging para verificar códigos
                if tipo_info["tipo"] == "lectura":
                    print(Fore.CYAN + f"   📚 {nombre_completo} → {codigo_img}")
                elif tipo_info["tipo"] == "material":  # ✅ AGREGAR ESTO
                    print(Fore.CYAN + f"   📄 {nombre_completo} → {codigo_img}")

                # Generar botón HTML
                boton_html = f"""
<a class="toModal" title="{nombre_completo}" href="https://poli.instructure.com/courses/{course_id}/files/{file_id}?wrap=1" target="_blank" rel="noopener"
    data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}" data-api-returntype="File">
    <span class="iconos"><img id="20594" style="width: 185px;"
        src="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" alt="{tipo_info['tipo']}"
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png"
        data-api-returntype="File" /></span></a>"""

                # Clasificación visual por categoría
                if tipo_info["categoria"] == "lectura":
                    botones_lectura.append(boton_html)
                else:
                    botones_actividad.append(boton_html)

        # 🆕 PROCESAR CONTENIDO INTERACTIVO (MEJORADO)
        if paginas_interactivas and unidad in paginas_interactivas:
            contenidos_unidad = paginas_interactivas[unidad]
            total_contenidos_unidad = len(contenidos_unidad)
            print(Fore.CYAN + f"   🎯 Procesando {total_contenidos_unidad} contenido(s) interactivo(s) para Unidad {unidad}")
            
            # Procesar TODOS los contenidos interactivos
            for pagina_info in contenidos_unidad:
                numero_contenido = pagina_info['numero']
                boton_interactivo = generar_boton_contenido_interactivo(course_id, pagina_info, numero_contenido)
                botones_interactivos.append(boton_interactivo)
                
                # Log detallado
                codigo_img = generar_codigo_imagen_interactivo(numero_contenido)
                print(Fore.GREEN + f"      ✅ Botón agregado: Contenido Interactivo {numero_contenido} → {codigo_img}")
        else:
            print(Fore.YELLOW + f"   ⚠ No hay contenido interactivo para Unidad {unidad}")

        # Orden de contenido: Banner > Video Intro > Lecturas > Contenido Interactivo > Actividades
        contenido_html_parts = [
            encabezado_html,
            "\n<p>\n"
        ]

        # Agregar video de introducción si existe (PRIMERO)
        if botones_video:
            contenido_html_parts.extend(botones_video)
            contenido_html_parts.append("\n")

        # Agregar lecturas si existen
        if botones_lectura:
            contenido_html_parts.extend(botones_lectura)
            contenido_html_parts.append("\n")

        # Agregar contenido interactivo si existe
        if botones_interactivos:
            contenido_html_parts.extend(botones_interactivos)
            contenido_html_parts.append("\n")

        # Agregar actividades si existen
        if botones_actividad:
            contenido_html_parts.extend(botones_actividad)
            contenido_html_parts.append("\n")

        contenido_html_parts.append("</p>")
        
        cuerpo_html = "".join(contenido_html_parts)

        # Actualizar en Canvas
        data = {"wiki_page": {"body": cuerpo_html, "editing_roles": "teachers"}}
        response = client.request(
            "PUT", f"courses/{course_id}/pages/unidad-{unidad}-material-fundamental", json=data)

        if 200 <= response.status_code < 300:
            print(Fore.GREEN + f"✅ Página unidad-{unidad}-material-fundamental actualizada correctamente.")
        else:
            print(Fore.RED + f"❌ Error actualizando página unidad-{unidad}-material-fundamental: {response.status_code}")
            print(Fore.RED + f"   Respuesta: {response.text}")
        
        # Mostrar resumen detallado
        total_archivos = sum(len(lista) for lista in archivos_unidad.values())
        total_interactivos = len(botones_interactivos)
        total_lecturas = len(botones_lectura)
        total_actividades = len(botones_actividad)
        total_videos = len(botones_video)
        
        print(Fore.CYAN + f"   📊 Unidad {unidad} - Resumen:")
        print(Fore.CYAN + f"      • Videos: {total_videos}")
        print(Fore.CYAN + f"      • Lecturas: {total_lecturas}")
        print(Fore.CYAN + f"      • Contenidos Interactivos: {total_interactivos}")
        print(Fore.CYAN + f"      • Actividades: {total_actividades}")
        print(Fore.CYAN + f"      • Total: {total_videos + total_lecturas + total_interactivos + total_actividades}")


def mostrar_resumen_contenido_interactivo(contenido_interactivo, paginas_interactivas):
    """
    Muestra un resumen detallado del contenido interactivo procesado
    """
    if not contenido_interactivo:
        print(Fore.YELLOW + "📋 No hay contenido interactivo para mostrar")
        return
    
    print(Fore.CYAN + "\n📋 RESUMEN DE CONTENIDO INTERACTIVO:")
    print("=" * 50)
    
    for unidad, contenidos in contenido_interactivo.items():
        print(Fore.YELLOW + f"\n📚 Unidad {unidad} ({len(contenidos)} contenido(s)):")
        
        for contenido in contenidos:
            numero = contenido['numero']
            file_id = contenido['file_id']
            carpeta = contenido['carpeta']
            es_enumerado = contenido['es_enumerado']
            
            print(Fore.CYAN + f"   📄 Contenido {numero} {'(Enumerado)' if es_enumerado else '(No enumerado)'}:")
            print(Fore.CYAN + f"      📁 Carpeta: {carpeta}")
            print(Fore.CYAN + f"      🆔 File ID: {file_id}")
            
            # Calcular código de imagen que se usará
            codigo_img = generar_codigo_imagen_interactivo(numero)
            print(Fore.CYAN + f"      🖼️ Código imagen: {codigo_img}")
            
            # Buscar página correspondiente
            if unidad in paginas_interactivas:
                pagina_correspondiente = next(
                    (p for p in paginas_interactivas[unidad] if p['numero'] == numero), 
                    None
                )
                if pagina_correspondiente:
                    print(Fore.GREEN + f"      🌐 Página: {pagina_correspondiente['titulo']}")
                    print(Fore.GREEN + f"      🔗 URL: {pagina_correspondiente['url']}")
                else:
                    print(Fore.RED + f"      ❌ No se encontró página correspondiente")

# Función principal para ejecutar todo el proceso (sin cambios)
def procesar_contenido_interactivo_completo(course_id, archivos_ids):
    """
    Función principal que ejecuta todo el proceso de contenido interactivo
    """
    print(Fore.MAGENTA + "\n" + "="*60)
    print(Fore.MAGENTA + "🎯 INICIANDO PROCESAMIENTO DE CONTENIDO INTERACTIVO")
    print(Fore.MAGENTA + "="*60)
    
    # Paso 1: Detectar contenido interactivo
    contenido_interactivo = detectar_contenido_interactivo(archivos_ids)
    
    if not contenido_interactivo:
        print(Fore.YELLOW + "⚠ No se encontró contenido interactivo para procesar.")
        return None
    
    # Paso 2: Crear páginas en Canvas
    paginas_creadas = crear_paginas_contenido_interactivo(course_id, contenido_interactivo)
    
    # Mostrar resumen detallado (opcional, para debugging)
    mostrar_resumen_contenido_interactivo(contenido_interactivo, paginas_creadas)
    
    # Paso 3: Actualizar páginas de Material Fundamental con los botones
    actualizar_material_fundamental(course_id, archivos_ids, paginas_creadas)
    
    print(Fore.MAGENTA + "\n" + "="*60)
    print(Fore.MAGENTA + "✅ PROCESAMIENTO COMPLETADO")
    print(Fore.MAGENTA + "="*60)
    
    return paginas_creadas

def vincular_pdfs_a_actividades(course_id):

    # 🔗 Mapeo mejorado para manejar archivos múltiples
    vinculos_pdf_actividad = {
        # Patrón: el key ahora puede ser un patrón regex para múltiples archivos
        r"U1_Actividad_Formativa(_\d+)?\.pdf": [
            "Unidad 1 - Actividad formativa",
            "Unidad 1 - Actividad formativa - Semana 2 a 7"
        ],
        r"U2_Actividad_Sumativa(_\d+)?\.pdf": [
            "Unidad 2 - Actividad de entrega 1",
            "Unidad 2 - Actividad de entrega"
        ],
        r"U3_Actividad_Formativa(_\d+)?\.pdf": [
            "Unidad 3 - Actividad formativa"
        ],
        r"U3_Actividad_Sumativa(_\d+)?\.pdf": [
            "Unidad 3 - Actividad de entrega 1"
        ],
        r"U4_Actividad_Sumativa(_\d+)?\.pdf": [
            "Unidad 4 - Actividad de entrega 2",
            "Unidad 4 - Actividad de entrega final",
            "Unidad 4 - Actividad de entrega final (S15)"
        ]
    }

    def limpiar_texto(texto):
        texto = str(texto).lower().strip()
        texto = texto.replace("\\", "/")
        texto = unicodedata.normalize('NFD', texto)
        texto = ''.join(c for c in texto if unicodedata.category(c) != 'Mn')
        texto = texto.replace(" ", "").replace(".", "")
        return texto

    def encontrar_tarea(nombre_objetivo, mapa):
        nombre_limpio = limpiar_texto(nombre_objetivo)
        for nombre, elemento in mapa.items():
            if limpiar_texto(nombre) == nombre_limpio:
                return elemento
        return None

    print(Fore.YELLOW + "📂 Obteniendo archivos del curso...")
    files = list(client.paginate(
        f"courses/{course_id}/files", params={"per_page": 100},
        operation=f"Archivos del curso {course_id}",
    ))

    pdf_files = {
        f["display_name"]: f
        for f in files
        if f["display_name"].endswith(".pdf")
    }

    print(Fore.CYAN + f"\n🔍 Se encontraron {len(pdf_files)} PDF(s).")

    print(Fore.YELLOW + "📝 Obteniendo tareas del curso...")
    assignments = list(client.paginate(
        f"courses/{course_id}/assignments", params={"per_page": 100},
        operation=f"Actividades del curso {course_id}",
    ))
    assignment_map = {a["name"]: a for a in assignments}

    print(Fore.YELLOW + "💬 Obteniendo foros del curso...")
    foros = list(client.paginate(
        f"courses/{course_id}/discussion_topics", params={"per_page": 100},
        operation=f"Foros del curso {course_id}",
    ))
    foros_map = {f["title"]: f for f in foros}

    # Fragmento HTML decorativo
    img_html = '<div><img src="https://moodin.mipoli.co/imgmooact/entregas.jpg" alt="" width="auto" height="auto" /></div>'

    # Agrupar archivos que coinciden con patrones
    archivos_procesados = set()
    
    for patron_pdf, actividades in vinculos_pdf_actividad.items():
        archivos_coincidentes = []
        
        # Buscar todos los archivos que coinciden con el patrón
        for pdf_name in pdf_files.keys():
            if pdf_name in archivos_procesados:
                continue
                
            if re.match(patron_pdf, pdf_name):
                archivos_coincidentes.append(pdf_name)

        if not archivos_coincidentes:
            print(Fore.YELLOW + f"⚠ No se encontraron archivos para el patrón: {patron_pdf}")
            continue

        # Ordenar archivos por número secuencial
        archivos_coincidentes.sort(key=lambda x: (
            int(re.search(r'_(\d+)\.pdf$', x).group(1)) if re.search(r'_(\d+)\.pdf$', x) else 0
        ))

        print(Fore.CYAN + f"\n📋 Procesando {len(archivos_coincidentes)} archivo(s) para patrón: {patron_pdf}")
        for pdf_name in archivos_coincidentes:
            print(Fore.CYAN + f"   • {pdf_name}")

        # Crear enlaces combinados para todos los archivos coincidentes
        enlaces_combinados = []
        for pdf_name in archivos_coincidentes:
            file = pdf_files[pdf_name]
            file_id = file["id"]
            file_url = f"https://poli.instructure.com/courses/{course_id}/files/{file_id}/download"
            api_endpoint = f"https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"

            embed_code = (
                f'<a class="instructure_file_link instructure_scribd_file auto_open" '
                f'title="{pdf_name}" href="{file_url}" target="_blank" rel="noopener" '
                f'data-canvas-previewable="true" data-canvas-expanded="true" '
                f'data-api-endpoint="{api_endpoint}" data-api-returntype="File">'
                f'{pdf_name}</a>'
            )
            enlaces_combinados.append(embed_code)
            archivos_procesados.add(pdf_name)

        # Unir todos los enlaces con saltos de línea
        enlaces_html = "<br>".join(enlaces_combinados) + "<br><br>"

        # Vincular a las actividades correspondientes
        for actividad_nombre in actividades:
            actividad = encontrar_tarea(actividad_nombre, assignment_map)
            es_foro = False

            if not actividad:
                actividad = encontrar_tarea(actividad_nombre, foros_map)
                es_foro = True if actividad else False

            if not actividad:
                print(Fore.YELLOW + f"⚠ Actividad no encontrada: {actividad_nombre}")
                continue

            if es_foro:
                nueva_descripcion = f"{enlaces_html}<br><br>{actividad.get('message', '')}"
                response = client.request(
                    "PUT", f"courses/{course_id}/discussion_topics/{actividad['id']}",
                    json={"message": nueva_descripcion})
            else:
                descripcion_actual = actividad.get('description') or ''

                # Eliminar cualquier imagen previa
                descripcion_sin_img = re.sub(
                    r'<div><img\s+src="https://moodin\.mipoli\.co/imgmooact/entregas\.jpg".*?</div>',
                    '', descripcion_actual, flags=re.IGNORECASE | re.DOTALL
                ).strip()

                # Nueva descripción con imagen al inicio y múltiples enlaces
                nueva_descripcion = f"{img_html}\n<p>{enlaces_html}</p>\n<br>{descripcion_sin_img}"
                response = client.request(
                    "PUT", f"courses/{course_id}/assignments/{actividad['id']}",
                    json={"assignment": {"description": nueva_descripcion}})

            if response.ok:
                tipo = "foro" if es_foro else "tarea"
                archivos_vinculados = ", ".join([f.split('/')[-1] for f in archivos_coincidentes])
                print(Fore.GREEN + f"✅ PDF(s) '{archivos_vinculados}' vinculado(s) correctamente a la {tipo}: {actividad_nombre}")
            else:
                print(Fore.RED + f"❌ Error al actualizar '{actividad_nombre}': {response.status_code}")

    # Mostrar archivos no procesados
    archivos_no_procesados = set(pdf_files.keys()) - archivos_procesados
    if archivos_no_procesados:
        print(Fore.YELLOW + f"\n⚠ Archivos PDF no vinculados ({len(archivos_no_procesados)}):")
        for archivo in sorted(archivos_no_procesados):
            print(Fore.YELLOW + f"   • {archivo}")


            


# ---------------------- FUNCIÓN AUXILIAR PARA REPORTES ----------------------

def generar_reporte_archivos(archivos_ids):
    """
    Genera un reporte detallado de los archivos procesados por carpeta y tipo
    """
    print(Fore.CYAN + "\n📊 REPORTE DE ARCHIVOS PROCESADOS:")
    print("=" * 60)
    
    # Agrupar por carpeta
    por_carpeta = {}
    for ruta, file_id in archivos_ids.items():
        carpeta = ruta.split('/')[0] if '/' in ruta else 'Raíz'
        if carpeta not in por_carpeta:
            por_carpeta[carpeta] = []
        por_carpeta[carpeta].append(ruta)
    
    for carpeta, archivos in por_carpeta.items():
        print(Fore.YELLOW + f"\n📁 {carpeta} ({len(archivos)} archivos):")
        
        # Para Material fundamental, agrupar por unidad y tipo
        if carpeta == "2. Material fundamental":
            por_unidad = {}
            for archivo in archivos:
                nombre = archivo.split('/')[-1]
                match = re.match(r'U(\d+)_(.+?)(?:_(\d+))?\.pdf', nombre)
                if match:
                    unidad, tipo, numero = match.groups()
                    clave = f"U{unidad}_{tipo}"
                    if clave not in por_unidad:
                        por_unidad[clave] = []
                    por_unidad[clave].append(numero or "único")
            
            for clave, numeros in sorted(por_unidad.items()):
                if len(numeros) > 1:
                    print(Fore.GREEN + f"   ✅ {clave}: {len(numeros)} archivos múltiples ({', '.join(numeros)})")
                else:
                    print(Fore.CYAN + f"   📄 {clave}: archivo único")
        else:
            for archivo in sorted(archivos):
                nombre_archivo = archivo.split('/')[-1]
                print(Fore.CYAN + f"   📄 {nombre_archivo}")

def validar_archivos_criticos(archivos_ids):
    """
    Valida que los archivos críticos estén presentes
    """
    print(Fore.YELLOW + "\n🔍 Validando archivos críticos...")
    archivos_criticos = [
        "1. Presentación/index.html",
        "5. Cierre/index.html"
    ]

    for archivo in archivos_criticos:
        if archivo in archivos_ids:
            print(Fore.GREEN + f"✅ Encontrado: {archivo}")
        else:
            print(Fore.RED + f"❌ Faltante: {archivo}")

def analizar_material_fundamental(archivos_ids):
    """
    Analiza los archivos de Material Fundamental por unidad
    """
    print(Fore.YELLOW + "\n📚 Análisis de Material Fundamental por unidad:")
    for unidad in range(1, 5):
        archivos_unidad = [f for f in archivos_ids.keys() 
                          if f.startswith(f"2. Material fundamental/U{unidad}_")]
        
        tipos_detectados = {}
        for archivo in archivos_unidad:
            nombre = archivo.split('/')[-1]
            match = re.match(r'U\d+_(.+?)(?:_\d+)?\.pdf', nombre)
            if match:
                tipo = match.group(1)
                tipos_detectados[tipo] = tipos_detectados.get(tipo, 0) + 1
        
        if tipos_detectados:
            print(Fore.CYAN + f"   📖 Unidad {unidad}:")
            for tipo, cantidad in tipos_detectados.items():
                marcador = "📚" if cantidad > 1 else "📄"
                print(Fore.CYAN + f"      {marcador} {tipo}: {cantidad} archivo(s)")
        else:
            print(Fore.YELLOW + f"   ⚠ Unidad {unidad}: Sin archivos detectados")

def procesar_archivos_complementarios_multiples(archivos_ids, nuevo_course_id):
    """
    Procesa archivos complementarios múltiples por unidad
    """
    print(Fore.YELLOW + "\n📖 Procesando archivos complementarios...")
    
    # Agrupar archivos complementarios por unidad
    complementarios_por_unidad = {}
    for ruta, file_id in archivos_ids.items():
        if ruta.startswith("4. Complementos/"):
            nombre = ruta.split('/')[-1]
            match = re.match(r'U(\d+)_Lectura_Complementaria(?:_(\d+))?\.pdf', nombre)
            if match:
                unidad = int(match.group(1))
                numero = int(match.group(2)) if match.group(2) else 1
                
                if unidad not in complementarios_por_unidad:
                    complementarios_por_unidad[unidad] = []
                
                complementarios_por_unidad[unidad].append({
                    'file_id': file_id,
                    'numero': numero,
                    'nombre': nombre,
                    'ruta': ruta
                })
    
    # Procesar cada unidad
    for unidad in range(1, 5):
        if unidad in complementarios_por_unidad:
            archivos_unidad = sorted(complementarios_por_unidad[unidad], 
                                   key=lambda x: x['numero'])
            
            if len(archivos_unidad) == 1:
                # Un solo archivo - usar función original
                actualizar_pagina_complementaria(nuevo_course_id, 
                                               f"unidad-{unidad}-complementario",
                                               archivos_unidad[0]['file_id'], unidad)
            else:
                # Múltiples archivos - crear página con múltiples botones
                print(Fore.GREEN + f"📚 Unidad {unidad}: {len(archivos_unidad)} archivos complementarios")
                actualizar_pagina_complementaria_multiple(nuevo_course_id, 
                                                        f"unidad-{unidad}-complementario",
                                                        archivos_unidad, unidad)

def actualizar_pagina_complementaria_multiple(course_id, page_url, archivos_lista, unidad):
    """
    Actualiza página complementaria con múltiples archivos
    """
    html = f"""
<p><img id="22169" role="presentation"
        src="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialcomplementario.png" alt=""
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialcomplementario.png"
        data-api-returntype="File" /></p>
<p>"""
    
    # Códigos de botones para múltiples archivos complementarios
    codigos_botones = [f"00LC0{unidad}.png", f"00LC0{unidad}B.png", f"00LC0{unidad}C.png"]
    
    for i, archivo_info in enumerate(archivos_lista):
        file_id = archivo_info['file_id']
        nombre = archivo_info['nombre']
        
        # Usar código específico para cada archivo o genérico si hay más de 3
        boton = codigos_botones[i] if i < len(codigos_botones) else f"00LC0{unidad}.png"
        
        boton_html = f"""
<a class="toModal" title="Lectura {i+1}" href="https://poli.instructure.com/courses/{course_id}/files/{file_id}?wrap=1"
        target="_blank" rel="noopener"
        data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
        data-api-returntype="File">
    <span class="iconos">
        <img id="20594" style="width: 185px;"
            src="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}" alt="lectura {i+1}"
            data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{boton}"
            data-api-returntype="File" />
    </span>
</a>"""
        html += boton_html
    
    html += "</p>"
    
    data = {"wiki_page": {"body": html, "editing_roles": "teachers"}}
    api("PUT", f"courses/{course_id}/pages/{page_url}", json=data)
    print(Fore.GREEN + f"✅ Página '{page_url}' actualizada con {len(archivos_lista)} archivos complementarios.")


# ---------------------- VALIDACIÓN PREVIA ----------------------

def validar_recursos_del_proceso():
    """Verifica ANTES de tocar Canvas que existan los recursos versionados
    junto al script. Falla temprano con mensaje claro."""
    faltantes = [
        nombre for nombre in
        ('templates_aulasmaster.xlsx', 'GM_ESC562.xlsx', 'course_front.html')
        if not os.path.isfile(os.path.join(SCRIPT_DIR, nombre))
    ]
    if faltantes:
        raise FileNotFoundError(
            f"Recursos faltantes en {SCRIPT_DIR}: {', '.join(faltantes)}")


def mostrar_modulo_a_cargar():
    """Enseña con qué texto se llenará el curso: si nadie cambió la hoja
    "Cargar", son los textos y videos del módulo anterior."""
    df = pd.read_excel(os.path.join(SCRIPT_DIR, 'GM_ESC562.xlsx'),
                       sheet_name="Cargar", header=None)
    textos = [str(v).strip() for v in df.to_numpy().ravel()
              if pd.notna(v) and len(str(v).strip()) > 60]
    print(Fore.YELLOW + "\n📖 La hoja 'Cargar' de GM_ESC562.xlsx tiene hoy este contenido:")
    print(Fore.WHITE + f"   «{textos[0][:220]}…»" if textos else Fore.RED + "   (sin textos)")
    print(Fore.YELLOW + "   Si no es el módulo que va a cargar, cierre y actualice el archivo.")


def guardar_reporte_simulacion(escrituras):
    ruta = get_output_dir(__file__) / f"cargue_contenidos_{generate_timestamp()}_simulado.xlsx"
    save_excel(escrituras, ruta, sheet_name="Cambios")
    return ruta


def pedir_ruta_zip():
    """Pide el nombre del ZIP y lo resuelve contra ZIP_DIR."""
    print(Fore.WHITE + f"\n📁 Carpeta de ZIPs: {ZIP_DIR}")
    print(Fore.WHITE + "   (configurable con la variable de entorno AULAS_MASTER_ZIP_DIR)")
    print(Fore.YELLOW + "\nIngrese el NOMBRE del archivo .ZIP (sin extensión):")
    nombre_zip = input("Nombre del archivo ZIP: ").strip()
    zip_file_path = ZIP_DIR / f"{nombre_zip}.zip"
    if not zip_file_path.is_file():
        raise FileNotFoundError(f"No se encontró el archivo: {zip_file_path}")
    return str(zip_file_path), str(ZIP_DIR / f"{nombre_zip}_temp")


# ---------------------- EJECUCIÓN PRINCIPAL ----------------------

def main():
    global client

    print(Fore.CYAN + "🚀 Iniciando proceso de creación de curso automatizado")
    print("=" * 60)

    if not config.validate():
        sys.exit(1)
    client = CanvasClient()

    validar_recursos_del_proceso()
    mostrar_modulo_a_cargar()
    simulacion = preguntar_modo()
    if simulacion:
        client = ClienteSimulado(client)
    zip_file_path, temp_extract_folder = pedir_ruta_zip()

    try:
        # 1. Determinar opción de curso
        opcion_curso = solicitar_opcion_curso()
        
        if opcion_curso == 1:
            # Crear curso nuevo
            df_plantillas = cargar_plantillas(plantilla_excel_path)
            id_plantilla = solicitar_seleccion(df_plantillas)

            print(Fore.YELLOW + "\nIngrese el NOMBRE del nuevo curso:")
            nombre_curso = input("Nombre del curso: ").strip()

            print(Fore.YELLOW + "\n⚙️ Creando curso y copiando plantilla...")
            nuevo_course_id = crear_curso(nombre_curso)
            migration_id = copiar_contenido_plantilla(id_plantilla, nuevo_course_id)
            esperar_migracion(nuevo_course_id, migration_id)
            
        else:
            # Usar curso existente
            nuevo_course_id = solicitar_course_id()
            nombre_curso = "Curso Existente"  # Se puede obtener del API si es necesario
            print(Fore.GREEN + f"✅ Usando curso existente con ID: {nuevo_course_id}")

        # 2. Procesar contenido ZIP
        print(Fore.YELLOW + "\n📦 Procesando contenido del ZIP...")
        extraer_zip(zip_file_path, temp_extract_folder)
        corregir_estructura_contenido(temp_extract_folder)  # ✅ Función mejorada
        ruta_contenido = encontrar_1_archivos(temp_extract_folder)

        # 3. Subir archivos al curso
        print(Fore.YELLOW + "\n☁️ Subiendo archivos al curso...")

        archivos_ids = {}
        total_archivos = sum(len(files) for _, _, files in os.walk(ruta_contenido))
        contador_archivos = 0
        
        subidas_fallidas = []
        for root, _, files in os.walk(ruta_contenido):
            for file in files:
                contador_archivos += 1
                full_path = os.path.join(root, file)
                relative_path = os.path.relpath(full_path, ruta_contenido).replace("\\", "/")
                file_id = subir_archivo(nuevo_course_id, full_path, relative_path)
                # Solo se registran subidas exitosas: un file_id None generaba
                # después iframes/botones apuntando a "None".
                if file_id is not None:
                    archivos_ids[relative_path] = file_id
                else:
                    subidas_fallidas.append(relative_path)

                # Mostrar progreso
                porcentaje = (contador_archivos / total_archivos) * 100
                print(Fore.CYAN + f"   Progreso: {contador_archivos}/{total_archivos} ({porcentaje:.1f}%)", end='\r')

        print() # Nueva línea después del progreso
        if subidas_fallidas:
            print(Fore.RED + f"⚠ {len(subidas_fallidas)} archivo(s) NO se subieron:")
            for ruta in subidas_fallidas:
                print(Fore.RED + f"   • {ruta}")

        # 4. Generar reportes y validaciones
        generar_reporte_archivos(archivos_ids)
        validar_archivos_criticos(archivos_ids)
        analizar_material_fundamental(archivos_ids)

        # 🆕 NUEVO: Detectar y procesar contenido interactivo
        print(Fore.YELLOW + "\n🎯 Procesando contenido interactivo...")
        contenido_interactivo = detectar_contenido_interactivo(archivos_ids)
        
        # Crear páginas para contenido interactivo (solo si hay contenido)
        paginas_interactivas = {}
        if contenido_interactivo:
            paginas_interactivas = crear_paginas_contenido_interactivo(nuevo_course_id, contenido_interactivo)
            print(Fore.GREEN + f"✅ Se crearon páginas para {sum(len(p) for p in paginas_interactivas.values())} contenidos interactivos")
        else:
            print(Fore.CYAN + "ℹ No se detectó contenido interactivo en el curso")

        # 6. Actualizar páginas específicas
        print(Fore.YELLOW + "\n🔄 Actualizando páginas del curso...")
        
        # Páginas de presentación y cierre
        if "1. Presentación/index.html" in archivos_ids:
            actualizar_pagina_con_iframe(nuevo_course_id, "inicio-presentacion",
                                         archivos_ids["1. Presentación/index.html"])
            print(Fore.GREEN + "✅ Página de presentación actualizada")

        if "5. Cierre/index.html" in archivos_ids:
            actualizar_pagina_con_iframe(nuevo_course_id, "cierre-retroalimentacion",
                                         archivos_ids["5. Cierre/index.html"])
            print(Fore.GREEN + "✅ Página de cierre actualizada")

        # Procesar archivos complementarios (ahora maneja múltiples archivos)
        procesar_archivos_complementarios_multiples(archivos_ids, nuevo_course_id)

        # Página de material de trabajo
        actualizar_pagina_material_trabajo(nuevo_course_id, "material-de-trabajo", archivos_ids)
        print(Fore.GREEN + "✅ Página de material de trabajo actualizada")

        # 7. Actualizaciones principales del curso
        print(Fore.YELLOW + "\n🎨 Aplicando personalizaciones del curso...")
        
        # Página principal 'front-del-curso' (solo para cursos nuevos)
        if opcion_curso == 1:
            actualizar_front_del_curso(nuevo_course_id, nombre_curso)
            print(Fore.GREEN + "✅ Front del curso personalizado")
        else:
            print(Fore.CYAN + "ℹ Omitiendo actualización del front (curso existente)")

        # Páginas de 'material fundamental' por unidad (función mejorada)
        actualizar_material_fundamental(nuevo_course_id, archivos_ids, paginas_interactivas)
        print(Fore.GREEN + "✅ Material fundamental actualizado por unidades")

        # 8. Vincular PDFs a actividades (función mejorada)
        print(Fore.YELLOW + "\n🔗 Vinculando PDFs a actividades...")
        vincular_pdfs_a_actividades(nuevo_course_id)

        # 9. Limpieza y resumen final
        print(Fore.YELLOW + "\n🧹 Limpiando archivos temporales...")
        try:
            shutil.rmtree(temp_extract_folder)
            print(Fore.GREEN + f"✅ Carpeta temporal eliminada: {temp_extract_folder}")
        except Exception as e:
            print(Fore.YELLOW + f"⚠ No se pudo eliminar carpeta temporal: {e}")

        if simulacion:
            print(Fore.MAGENTA + "\n🧪 SIMULACIÓN: no se creó ni se modificó nada en Canvas.")
            print(Fore.MAGENTA + "   Los ✅ de arriba son lo que se haría.")
            print(Fore.MAGENTA + f"   Cambios previstos: {len(client.escrituras)}")
            print(Fore.MAGENTA + f"   📄 Detalle: {guardar_reporte_simulacion(client.escrituras)}")
            return

        # Resumen final
        print(Fore.GREEN + "\n" + "="*60)
        print(Fore.GREEN + "🎉 ¡PROCESO COMPLETADO EXITOSAMENTE!")
        print(Fore.GREEN + f"📚 Curso creado: {nombre_curso}")
        print(Fore.GREEN + f"🆔 ID del curso: {nuevo_course_id}")
        print(Fore.GREEN + f"🔗 URL: https://poli.instructure.com/courses/{nuevo_course_id}")
        print(Fore.GREEN + f"📁 Archivos procesados: {len(archivos_ids)}")
        print(Fore.GREEN + "="*60)

    except FileNotFoundError as e:
        print(Fore.RED + f'❌ Archivo no encontrado: {e}')
        print(Fore.YELLOW + "💡 Verificar rutas de archivos y nombres de carpetas")
    except CanvasAPIError as e:
        print(Fore.RED + f'❌ Error de la API de Canvas: {e}')
        print(Fore.YELLOW + "💡 Verificar token de acceso, permisos y IDs")
        if 'nuevo_course_id' in locals():
            print(Fore.YELLOW + f"🔄 Curso parcialmente creado con ID: {nuevo_course_id}")
            print(Fore.YELLOW + "   Puede continuar manualmente desde Canvas")
    except requests.RequestException as e:
        print(Fore.RED + f'❌ Error de conexión API: {e}')
        print(Fore.YELLOW + "💡 Verificar token de acceso y conectividad")
    except Exception as e:
        print(Fore.RED + f'❌ Error inesperado: {e}')
        print(Fore.YELLOW + "💡 Revisar logs para más detalles")

        # Opcional: guardar estado para recuperación
        if 'nuevo_course_id' in locals():
            print(Fore.YELLOW + f"🔄 Curso parcialmente creado con ID: {nuevo_course_id}")
            print(Fore.YELLOW + "   Puede continuar manualmente desde Canvas")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")
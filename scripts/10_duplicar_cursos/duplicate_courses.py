"""
Script OPTIMIZADO para Duplicación RÁPIDA y Masiva de Cursos en Canvas LMS
Versión: 2.0 - Con procesamiento concurrente asíncrono
Autor: Automatización Educativa
Descripción: Procesa múltiples cursos simultáneamente para máxima velocidad
"""

import pandas as pd
import requests
import os
import time
from typing import Dict, Optional, List, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

# ============================================================================
# CONFIGURACIÓN
# ============================================================================
API_BASE_URL = os.getenv('CANVAS_API_URL', 'https://poli.instructure.com/api/v1/')
API_TOKEN = os.getenv('ACCESS_TOKEN')
TARGET_ACCOUNT_ID = os.getenv('TARGET_ACCOUNT_ID', '311')

# CONFIGURACIÓN DE CONCURRENCIA
MAX_CONCURRENT_COURSES = 10  # Número de cursos a procesar simultáneamente
MIGRATION_CHECK_INTERVAL = 15  # Segundos entre cada verificación de estado
MAX_MIGRATION_TIME = 600  # Tiempo máximo de espera por migración (10 min)
# ============================================================================

# Validar que el token esté configurado
if not API_TOKEN:
    raise ValueError("⚠️ ERROR: API_TOKEN no está configurado")

# Headers para las peticiones
HEADERS = {
    'Authorization': f'Bearer {API_TOKEN}',
    'Content-Type': 'application/json'
}


def validate_course_exists(course_id: int) -> Tuple[bool, Optional[str]]:
    """Valida si un curso existe en Canvas."""
    url = f"{API_BASE_URL}courses/{course_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        if response.status_code == 200:
            course_data = response.json()
            return True, course_data.get('name', 'Sin nombre')
        else:
            return False, None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión al validar curso {course_id}: {e}")
        return False, None


def create_empty_course(new_course_name: str) -> Optional[int]:
    """Crea un curso vacío y retorna su ID."""
    create_url = f"{API_BASE_URL}accounts/{TARGET_ACCOUNT_ID}/courses"
    
    course_payload = {
        'course': {
            'name': new_course_name,
            'course_code': new_course_name,
        }
    }
    
    try:
        response = requests.post(create_url, headers=HEADERS, json=course_payload, timeout=15)
        
        if response.status_code == 200:
            new_course = response.json()
            return new_course['id']
        else:
            print(f"  ❌ Error al crear curso: {response.status_code}")
            return None
            
    except requests.exceptions.RequestException as e:
        print(f"  ❌ Error de conexión al crear curso: {e}")
        return None


def start_migration(source_course_id: int, target_course_id: int) -> Optional[int]:
    """Inicia la migración de contenido y retorna el migration_id."""
    migration_url = f"{API_BASE_URL}courses/{target_course_id}/content_migrations"
    
    migration_payload = {
        'migration_type': 'course_copy_importer',
        'settings': {
            'source_course_id': source_course_id
        }
    }
    
    try:
        response = requests.post(migration_url, headers=HEADERS, json=migration_payload, timeout=15)
        
        if response.status_code == 200:
            migration_data = response.json()
            return migration_data['id']
        else:
            print(f"  ⚠️ Error al iniciar migración: {response.status_code}")
            return None
            
    except requests.exceptions.RequestException as e:
        print(f"  ❌ Error durante migración: {e}")
        return None


def check_migration_status(target_course_id: int, migration_id: int) -> str:
    """Verifica el estado de una migración."""
    status_url = f"{API_BASE_URL}courses/{target_course_id}/content_migrations/{migration_id}"
    
    try:
        response = requests.get(status_url, headers=HEADERS, timeout=10)
        
        if response.status_code == 200:
            status_data = response.json()
            return status_data.get('workflow_state', 'unknown')
        else:
            return 'error'
            
    except requests.exceptions.RequestException:
        return 'error'


def publish_course(course_id: int) -> bool:
    """Publica un curso."""
    publish_url = f"{API_BASE_URL}courses/{course_id}"
    publish_payload = {
        'course': {
            'event': 'offer'
        }
    }
    
    try:
        response = requests.put(publish_url, headers=HEADERS, json=publish_payload, timeout=10)
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False


def process_single_course(course_data: Tuple[int, int, str, str]) -> Dict:
    """
    Procesa un curso completo: crear, migrar, monitorear y publicar.
    Esta función se ejecutará en paralelo para múltiples cursos.
    """
    index, course_id, original_name, new_name = course_data
    
    result = {
        'index': index,
        'original_id': course_id,
        'original_name': original_name,
        'nuevo_nombre': new_name,
        'success': False,
        'nuevo_id': None,
        'error': None,
        'start_time': datetime.now()
    }
    
    print(f"\n🔷 [{index}] Iniciando: {original_name}")
    
    try:
        # Paso 1: Validar curso original
        exists, actual_name = validate_course_exists(course_id)
        if not exists:
            result['error'] = 'Curso no existe o no es accesible'
            print(f"  ❌ [{index}] Curso {course_id} no accesible")
            return result
        
        print(f"  ✅ [{index}] Curso validado: {actual_name}")
        
        # Paso 2: Crear curso vacío
        print(f"  📝 [{index}] Creando curso vacío...")
        new_course_id = create_empty_course(new_name)
        
        if not new_course_id:
            result['error'] = 'No se pudo crear el curso vacío'
            print(f"  ❌ [{index}] Error al crear curso")
            return result
        
        result['nuevo_id'] = new_course_id
        print(f"  ✅ [{index}] Curso creado: ID {new_course_id}")
        
        # Paso 3: Iniciar migración
        print(f"  🔄 [{index}] Iniciando migración de contenido...")
        migration_id = start_migration(course_id, new_course_id)
        
        if not migration_id:
            result['error'] = 'No se pudo iniciar la migración'
            print(f"  ❌ [{index}] Error al iniciar migración")
            return result
        
        print(f"  ⏳ [{index}] Migración iniciada (ID: {migration_id})")
        
        # Paso 4: Monitorear migración
        max_attempts = MAX_MIGRATION_TIME // MIGRATION_CHECK_INTERVAL
        attempt = 0
        
        while attempt < max_attempts:
            time.sleep(MIGRATION_CHECK_INTERVAL)
            
            status = check_migration_status(new_course_id, migration_id)
            
            if status == 'completed':
                print(f"  ✅ [{index}] Migración completada")
                break
            elif status in ['failed', 'pre_processing_failed', 'error']:
                result['error'] = f'Migración falló: {status}'
                print(f"  ❌ [{index}] Migración falló: {status}")
                return result
            else:
                progress_bar = "█" * (attempt % 10) + "░" * (10 - (attempt % 10))
                print(f"  ⏳ [{index}] {progress_bar} Estado: {status} ({attempt + 1}/{max_attempts})")
            
            attempt += 1
        
        if attempt >= max_attempts:
            result['error'] = 'Tiempo de espera agotado'
            print(f"  ⚠️ [{index}] Timeout - pero el curso puede completarse después")
        
        # Paso 5: Publicar curso
        print(f"  🌐 [{index}] Publicando curso...")
        if publish_course(new_course_id):
            print(f"  ✅ [{index}] Curso publicado")
        else:
            print(f"  ⚠️ [{index}] No se pudo publicar automáticamente")
        
        result['success'] = True
        result['url'] = f"https://poli.instructure.com/courses/{new_course_id}"
        duration = (datetime.now() - result['start_time']).total_seconds()
        print(f"  🎉 [{index}] COMPLETADO en {duration:.1f}s - ID: {new_course_id}")
        
    except Exception as e:
        result['error'] = str(e)
        print(f"  ❌ [{index}] ERROR INESPERADO: {e}")
    
    return result


def process_courses_from_excel_concurrent(excel_file: str) -> Dict:
    """
    Función principal que procesa múltiples cursos simultáneamente.
    """
    
    print("=" * 80)
    print("🚀 DUPLICACIÓN MASIVA DE CURSOS - MODO RÁPIDO CONCURRENTE")
    print("=" * 80)
    print(f"⚡ Procesando hasta {MAX_CONCURRENT_COURSES} cursos simultáneamente")
    print("=" * 80)
    
    # Leer archivo Excel
    try:
        df = pd.read_excel(excel_file)
        print(f"✅ Archivo Excel cargado: {len(df)} cursos encontrados\n")
    except FileNotFoundError:
        print(f"❌ ERROR: No se encontró el archivo {excel_file}")
        return {}
    except Exception as e:
        print(f"❌ ERROR al leer Excel: {e}")
        return {}
    
    # Validar columnas requeridas
    required_columns = ['course_id', 'course_name']
    if not all(col in df.columns for col in required_columns):
        print(f"❌ ERROR: El Excel debe contener las columnas: {required_columns}")
        return {}
    
    # Preparar datos para procesamiento
    courses_to_process = []
    for index, row in df.iterrows():
        course_id = int(row['course_id'])
        original_name = str(row['course_name'])
        new_name = f"{original_name}."
        courses_to_process.append((index + 1, course_id, original_name, new_name))
    
    # Inicializar estadísticas
    stats = {
        'total': len(courses_to_process),
        'exitosos': 0,
        'errores': 0,
        'nuevos_cursos': [],
        'start_time': datetime.now()
    }
    
    print(f"🔥 Iniciando procesamiento paralelo de {stats['total']} cursos...")
    print(f"⏱️  Hora de inicio: {stats['start_time'].strftime('%H:%M:%S')}\n")
    
    # Procesar cursos en paralelo usando ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_COURSES) as executor:
        # Enviar todos los cursos al pool de threads
        future_to_course = {
            executor.submit(process_single_course, course_data): course_data 
            for course_data in courses_to_process
        }
        
        # Recopilar resultados a medida que se completan
        for future in as_completed(future_to_course):
            result = future.result()
            
            if result['success']:
                stats['exitosos'] += 1
                stats['nuevos_cursos'].append({
                    'original_id': result['original_id'],
                    'original_name': result['original_name'],
                    'nuevo_id': result['nuevo_id'],
                    'nuevo_nombre': result['nuevo_nombre'],
                    'url': result['url']
                })
            else:
                stats['errores'] += 1
            
            # Mostrar progreso
            completed = stats['exitosos'] + stats['errores']
            progress = (completed / stats['total']) * 100
            print(f"\n📊 Progreso: {completed}/{stats['total']} ({progress:.1f}%) - ✅ {stats['exitosos']} exitosos, ❌ {stats['errores']} errores")
    
    # Calcular tiempo total
    end_time = datetime.now()
    total_duration = (end_time - stats['start_time']).total_seconds()
    
    # Mostrar resumen final
    print("\n" + "=" * 80)
    print("📊 RESUMEN FINAL DEL PROCESO")
    print("=" * 80)
    print(f"✅ Total procesados: {stats['total']}")
    print(f"✅ Duplicaciones exitosas: {stats['exitosos']}")
    print(f"❌ Errores: {stats['errores']}")
    print(f"📈 Tasa de éxito: {(stats['exitosos']/stats['total']*100):.1f}%")
    print(f"⏱️  Tiempo total: {total_duration:.1f} segundos ({total_duration/60:.1f} minutos)")
    print(f"⚡ Velocidad promedio: {total_duration/stats['total']:.1f} segundos por curso")
    
    if stats['nuevos_cursos']:
        print(f"\n📋 CURSOS DUPLICADOS EXITOSAMENTE ({len(stats['nuevos_cursos'])}):")
        for i, curso in enumerate(stats['nuevos_cursos'], 1):
            print(f"  {i}. {curso['nuevo_nombre']}")
            print(f"     🆔 ID: {curso['nuevo_id']}")
            print(f"     🔗 {curso['url']}")
    
    print("=" * 80)
    
    return stats


if __name__ == "__main__":
    # Obtener la ruta del directorio donde está el script
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
    
    # Archivo Excel con los cursos (en la misma carpeta que el script)
    EXCEL_FILE = os.path.join(SCRIPT_DIR, "cursos.xlsx")
    
    print(f"📂 Buscando archivo en: {EXCEL_FILE}\n")
    
    # Ejecutar proceso
    results = process_courses_from_excel_concurrent(EXCEL_FILE)
    
    print("\n✅ Proceso completado. Revisa los resultados arriba.")
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script: 07_ampliacion_masiva_excel.py
Propósito: Ampliar actividades de Canvas LMS a estudiantes específicos desde un archivo Excel
Autor: Sistema de Automatización Canvas
Fecha: 2025
"""

import requests
import os
import pandas as pd
from datetime import datetime, timedelta
import sys

# ======================= CONFIGURACIÓN BASE =======================
Access_Token = os.getenv('Access_Token')
API_URL = 'https://poli.instructure.com/api/v1/'
HEADERS = {"Authorization": f"Bearer {Access_Token}"}

# Validación de token
if not Access_Token:
    print("❌ ERROR CRÍTICO: No se encontró el token de acceso (Access_Token)")
    print("💡 Configure la variable de entorno Access_Token antes de ejecutar")
    sys.exit(1)

# Log global para rastrear todas las operaciones
log_procesamiento = []

# ======================= FUNCIONES DE API =======================

def obtener_submission_estudiante(course_id, assignment_id, student_id):
    """
    Obtiene la información de submission de un estudiante para una actividad.
    
    Args:
        course_id (int): ID del curso en Canvas
        assignment_id (int): ID de la actividad en Canvas
        student_id (int): ID del estudiante en Canvas
    
    Returns:
        dict: Información del submission con keys:
              - attempt: Número de intentos realizados
              - workflow_state: Estado del submission
              - submitted_at: Fecha de envío (si existe)
        None: Si hay error en la consulta
    """
    url = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/submissions/{student_id}"
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=15)
        
        if response.status_code == 200:
            return response.json()
        
        elif response.status_code == 404:
            # El estudiante no ha iniciado la actividad
            print(f"   ℹ️  Estudiante no encontrado o actividad no iniciada")
            return {
                'attempt': 0,
                'workflow_state': 'unsubmitted',
                'submitted_at': None
            }
        
        elif response.status_code == 401:
            print(f"   🔒 ERROR 401: Token inválido o sin permisos")
            return None
        
        elif response.status_code == 403:
            print(f"   🚫 ERROR 403: Acceso prohibido al recurso")
            return None
        
        else:
            print(f"   ⚠️  Código de respuesta inesperado: {response.status_code}")
            return None
            
    except requests.exceptions.Timeout:
        print(f"   ⏱️  ERROR: Tiempo de espera agotado (timeout)")
        return None
    
    except requests.exceptions.ConnectionError:
        print(f"   📡 ERROR: Problema de conexión con Canvas API")
        return None
    
    except requests.exceptions.RequestException as e:
        print(f"   ❌ ERROR de conexión: {str(e)}")
        return None


def ampliar_actividad_estudiante(course_id, assignment_id, student_id, fecha_inicio_iso, fecha_fin_iso):
    """
    Crea o actualiza un override de fechas para un estudiante específico en una actividad.
    
    Args:
        course_id (int): ID del curso
        assignment_id (int): ID de la actividad
        student_id (int): ID del estudiante
        fecha_inicio_iso (str): Fecha de inicio en formato ISO 8601
        fecha_fin_iso (str): Fecha de fin en formato ISO 8601
    
    Returns:
        tuple: (bool, str) - (éxito, mensaje_detalle)
    """
    # Paso 1: Obtener información actual de la actividad y sus overrides
    url_get = f"{API_URL}courses/{course_id}/assignments/{assignment_id}"
    params = {"include": ["overrides"]}
    
    try:
        response_get = requests.get(url_get, headers=HEADERS, params=params, timeout=15)
        
        if response_get.status_code != 200:
            return False, f"Error al obtener actividad (HTTP {response_get.status_code})"
        
        assignment_data = response_get.json()
        
        # Paso 2: Verificar si ya existe un override para este estudiante
        override_existente = None
        for override in assignment_data.get('overrides', []):
            if 'student_ids' in override and student_id in override['student_ids']:
                override_existente = override
                break
        
        # Paso 3: Actualizar override existente o crear uno nuevo
        if override_existente:
            # ACTUALIZAR override existente
            override_id = override_existente['id']
            url_update = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides/{override_id}"
            
            payload = {
                "assignment_override[unlock_at]": fecha_inicio_iso,
                "assignment_override[due_at]": fecha_fin_iso,
                "assignment_override[lock_at]": fecha_fin_iso
            }
            
            response = requests.put(url_update, headers=HEADERS, data=payload, timeout=15)
            accion = "actualizado"
        
        else:
            # CREAR nuevo override
            url_create = f"{API_URL}courses/{course_id}/assignments/{assignment_id}/overrides"
            
            payload = {
                "assignment_override[student_ids][]": student_id,
                "assignment_override[unlock_at]": fecha_inicio_iso,
                "assignment_override[due_at]": fecha_fin_iso,
                "assignment_override[lock_at]": fecha_fin_iso
            }
            
            response = requests.post(url_create, headers=HEADERS, data=payload, timeout=15)
            accion = "creado"
        
        # Paso 4: Verificar resultado
        if response.status_code in [200, 201]:
            return True, f"Override {accion} exitosamente"
        else:
            return False, f"Error al {accion.replace('do', 'r')} override (HTTP {response.status_code})"
    
    except requests.exceptions.Timeout:
        return False, "Timeout al ampliar actividad"
    
    except requests.exceptions.RequestException as e:
        return False, f"Error de conexión: {str(e)}"


# ======================= FUNCIONES AUXILIARES =======================

def convertir_fecha_dd_mm_yyyy_a_iso(fecha_str, es_fecha_inicio=False):
    """
    Convierte una fecha en formato DD/MM/YYYY a formato ISO 8601 UTC.
    
    Args:
        fecha_str (str): Fecha en formato DD/MM/YYYY
        es_fecha_inicio (bool): True para hora 00:00, False para hora 23:55
    
    Returns:
        str: Fecha en formato ISO 8601 o None si hay error
    """
    try:
        fecha_dt = datetime.strptime(fecha_str, "%d/%m/%Y")
        
        # Configurar hora según tipo de fecha
        if es_fecha_inicio:
            fecha_dt = fecha_dt.replace(hour=0, minute=0, second=0)
        else:
            fecha_dt = fecha_dt.replace(hour=23, minute=55, second=0)
        
        # Convertir a UTC (ajustar zona horaria Colombia: UTC-5)
        fecha_dt = fecha_dt + timedelta(hours=5)
        
        return fecha_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    
    except ValueError:
        return None


def validar_formato_fecha(fecha_str):
    """
    Valida que una fecha tenga el formato correcto DD/MM/YYYY.
    
    Args:
        fecha_str (str): Fecha a validar
    
    Returns:
        bool: True si el formato es válido
    """
    try:
        datetime.strptime(fecha_str, "%d/%m/%Y")
        return True
    except ValueError:
        return False


def solicitar_fecha_consola(tipo_fecha):
    """
    Solicita una fecha por consola con validación de formato.
    
    Args:
        tipo_fecha (str): Descripción del tipo de fecha (inicio/fin)
    
    Returns:
        str: Fecha validada en formato DD/MM/YYYY
    """
    while True:
        fecha_str = input(f"📅 Ingrese la fecha {tipo_fecha} (formato DD/MM/YYYY, ej: 15/12/2025): ").strip()
        
        if validar_formato_fecha(fecha_str):
            return fecha_str
        else:
            print("❌ Formato incorrecto. Use DD/MM/YYYY (ejemplo: 15/12/2025)")


# ======================= FUNCIÓN PRINCIPAL =======================

def procesar_ampliaciones_desde_excel(archivo_excel, fecha_inicio_str, fecha_fin_str):
    """
    Procesa las ampliaciones masivas desde un archivo Excel.
    
    Args:
        archivo_excel (str): Ruta del archivo Excel
        fecha_inicio_str (str): Fecha de inicio en formato DD/MM/YYYY
        fecha_fin_str (str): Fecha de fin en formato DD/MM/YYYY
    
    Returns:
        pd.DataFrame: DataFrame con resultados del procesamiento
    """
    print("\n" + "="*70)
    print("🚀 INICIANDO PROCESAMIENTO MASIVO DE AMPLIACIONES")
    print("="*70)
    
    # Paso 1: Leer el archivo Excel
    print(f"\n📂 Leyendo archivo Excel: {archivo_excel}")
    
    try:
        df = pd.read_excel(archivo_excel)
        print(f"✅ Archivo cargado exitosamente")
        print(f"📊 Total de registros: {len(df)}")
    except FileNotFoundError:
        print(f"❌ ERROR: No se encontró el archivo '{archivo_excel}'")
        return None
    except Exception as e:
        print(f"❌ ERROR al leer Excel: {str(e)}")
        return None
    
    # Paso 2: Validar columnas requeridas
    columnas_requeridas = ['ID USUARIO', 'ID URL', 'ID URL de la actividad']
    columnas_faltantes = [col for col in columnas_requeridas if col not in df.columns]
    
    if columnas_faltantes:
        print(f"\n❌ ERROR: Faltan las siguientes columnas en el Excel:")
        for col in columnas_faltantes:
            print(f"   • {col}")
        print(f"\n📋 Columnas disponibles: {list(df.columns)}")
        return None
    
    print(f"✅ Columnas validadas correctamente")
    
    # Paso 3: Convertir fechas a formato ISO
    print(f"\n📅 Configurando fechas de ampliación:")
    print(f"   🟢 Fecha de inicio: {fecha_inicio_str} a las 00:00")
    print(f"   🔴 Fecha de fin:    {fecha_fin_str} a las 23:55")
    
    fecha_inicio_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_inicio_str, True)
    fecha_fin_iso = convertir_fecha_dd_mm_yyyy_a_iso(fecha_fin_str, False)
    
    if not fecha_inicio_iso or not fecha_fin_iso:
        print("❌ ERROR: No se pudieron convertir las fechas a formato ISO")
        return None
    
    # Paso 4: Procesar cada registro
    print(f"\n" + "="*70)
    print(f"🔄 PROCESANDO {len(df)} REGISTROS")
    print("="*70)
    
    resultados = []
    
    for idx, row in df.iterrows():
        num_registro = idx + 1
        print(f"\n📌 Registro {num_registro}/{len(df)}")
        print(f"   👤 ID Usuario: {row['ID USUARIO']}")
        print(f"   📘 ID Curso: {row['ID URL']}")
        print(f"   📋 ID Actividad: {row['ID URL de la actividad']}")
        
        # Extraer IDs del registro
        student_id = int(row['ID USUARIO'])
        course_id = int(row['ID URL'])
        assignment_id = int(row['ID URL de la actividad'])
        
        # Paso 4.1: Obtener submission del estudiante
        print(f"   🔍 Consultando intentos presentados...")
        submission = obtener_submission_estudiante(course_id, assignment_id, student_id)
        
        if submission is None:
            # Error al obtener submission
            resultado = {
                'ID_Estudiante': student_id,
                'ID_Curso': course_id,
                'ID_Actividad': assignment_id,
                'Estado': 'Error',
                'Intentos_Presentados': 'N/A',
                'Mensaje': 'Error al consultar submission en API',
                'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            print(f"   ❌ Estado: Error al consultar API")
            resultados.append(resultado)
            continue
        
        intentos_presentados = submission.get('attempt', 0)
        print(f"   📊 Intentos presentados: {intentos_presentados}")
        
        # Paso 4.2: Verificar si debe ampliar (solo si intentos == 0)
        if intentos_presentados > 0:
            # El estudiante YA presentó al menos un intento
            resultado = {
                'ID_Estudiante': student_id,
                'ID_Curso': course_id,
                'ID_Actividad': assignment_id,
                'Estado': 'Ya presentó intento',
                'Intentos_Presentados': intentos_presentados,
                'Mensaje': f'Estudiante ya tiene {intentos_presentados} intento(s) presentado(s)',
                'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            print(f"   ⏭️  No se amplía: Ya presentó {intentos_presentados} intento(s)")
            resultados.append(resultado)
            continue
        
        # Paso 4.3: Ampliar la actividad (intentos == 0)
        print(f"   🔧 Ampliando actividad...")
        exito, mensaje = ampliar_actividad_estudiante(
            course_id, 
            assignment_id, 
            student_id, 
            fecha_inicio_iso, 
            fecha_fin_iso
        )
        
        if exito:
            resultado = {
                'ID_Estudiante': student_id,
                'ID_Curso': course_id,
                'ID_Actividad': assignment_id,
                'Estado': 'Ampliado',
                'Intentos_Presentados': 0,
                'Mensaje': mensaje,
                'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            print(f"   ✅ Estado: Ampliado exitosamente")
        else:
            resultado = {
                'ID_Estudiante': student_id,
                'ID_Curso': course_id,
                'ID_Actividad': assignment_id,
                'Estado': 'Error',
                'Intentos_Presentados': 0,
                'Mensaje': mensaje,
                'Fecha_Procesamiento': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            print(f"   ❌ Estado: Error al ampliar - {mensaje}")
        
        resultados.append(resultado)
    
    # Paso 5: Convertir resultados a DataFrame
    df_resultados = pd.DataFrame(resultados)
    
    return df_resultados


def generar_informe(df_resultados, fecha_inicio_str, fecha_fin_str):
    """
    Genera un informe resumen en consola y exporta a CSV.
    
    Args:
        df_resultados (pd.DataFrame): DataFrame con resultados
        fecha_inicio_str (str): Fecha de inicio usada
        fecha_fin_str (str): Fecha de fin usada
    """
    print("\n" + "="*70)
    print("📊 INFORME DE RESULTADOS")
    print("="*70)
    
    # Resumen de estados
    conteo_estados = df_resultados['Estado'].value_counts()
    
    print(f"\n📈 Resumen por estado:")
    for estado, cantidad in conteo_estados.items():
        emoji = "✅" if estado == "Ampliado" else "⏭️" if estado == "Ya presentó intento" else "❌"
        print(f"   {emoji} {estado}: {cantidad}")
    
    print(f"\n📊 Estadísticas generales:")
    print(f"   • Total de registros procesados: {len(df_resultados)}")
    print(f"   • Tasa de éxito: {(conteo_estados.get('Ampliado', 0) / len(df_resultados) * 100):.1f}%")
    print(f"   • Período de ampliación: {fecha_inicio_str} - {fecha_fin_str}")
    
    # Exportar a CSV
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_archivo = f"informe_ampliaciones_masivas_{timestamp}.csv"
    
    df_resultados.to_csv(nombre_archivo, index=False, encoding='utf-8-sig')
    
    print(f"\n💾 Informe exportado exitosamente:")
    print(f"   📄 Archivo: {nombre_archivo}")
    print(f"   📏 Tamaño: {len(df_resultados)} registros")
    
    # Mostrar preview de errores si existen
    df_errores = df_resultados[df_resultados['Estado'] == 'Error']
    if not df_errores.empty:
        print(f"\n⚠️  ATENCIÓN: Se encontraron {len(df_errores)} errores")
        print(f"\n📋 Detalle de errores:")
        for idx, row in df_errores.iterrows():
            print(f"   • Estudiante {row['ID_Estudiante']} - Curso {row['ID_Curso']}")
            print(f"     └─ {row['Mensaje']}")


# ======================= MENÚ PRINCIPAL =======================

def menu_principal():
    """
    Menú principal de la aplicación.
    """
    print("\n" + "="*70)
    print("🎓 SISTEMA DE AMPLIACIÓN MASIVA DE ACTIVIDADES - CANVAS LMS")
    print("="*70)
    print("📚 Versión: 1.0")
    print("🔧 Modo: Procesamiento desde Excel")
    print("="*70)
    
    # Paso 1: Solicitar archivo Excel
    print("\n📂 PASO 1: Selección de archivo Excel")
    print("-" * 70)
    archivo_excel = input("Ingrese la ruta del archivo Excel: ").strip()
    
    if not os.path.exists(archivo_excel):
        print(f"\n❌ ERROR: El archivo '{archivo_excel}' no existe")
        print("💡 Verifique la ruta e intente nuevamente")
        return
    
    # Paso 2: Solicitar fechas
    print("\n📅 PASO 2: Configuración de fechas de ampliación")
    print("-" * 70)
    print("ℹ️  Las fechas se aplicarán a TODOS los registros del Excel")
    
    fecha_inicio_str = solicitar_fecha_consola("de inicio")
    fecha_fin_str = solicitar_fecha_consola("de fin")
    
    # Paso 3: Confirmar procesamiento
    print("\n" + "="*70)
    print("⚠️  CONFIRMACIÓN DE PROCESAMIENTO")
    print("="*70)
    print(f"📂 Archivo: {archivo_excel}")
    print(f"📅 Fecha de inicio: {fecha_inicio_str}")
    print(f"📅 Fecha de fin: {fecha_fin_str}")
    print("\n🔍 El script verificará los intentos presentados de cada estudiante")
    print("✅ Solo ampliará actividades donde el estudiante NO haya presentado intentos")
    
    confirmacion = input("\n¿Desea continuar con el procesamiento? (s/n): ").strip().lower()
    
    if confirmacion not in ['s', 'si', 'sí', 'y', 'yes']:
        print("\n🚫 Procesamiento cancelado por el usuario")
        return
    
    # Paso 4: Procesar ampliaciones
    df_resultados = procesar_ampliaciones_desde_excel(
        archivo_excel,
        fecha_inicio_str,
        fecha_fin_str
    )
    
    if df_resultados is None:
        print("\n❌ El procesamiento finalizó con errores críticos")
        return
    
    # Paso 5: Generar informe
    generar_informe(df_resultados, fecha_inicio_str, fecha_fin_str)
    
    print("\n" + "="*70)
    print("✅ PROCESAMIENTO COMPLETADO")
    print("="*70)


# ======================= PUNTO DE ENTRADA =======================

if __name__ == "__main__":
    try:
        menu_principal()
    except KeyboardInterrupt:
        print("\n\n⚠️  Proceso interrumpido por el usuario (Ctrl+C)")
        print("👋 Saliendo del sistema...")
    except Exception as e:
        print(f"\n❌ ERROR CRÍTICO NO CONTROLADO: {str(e)}")
        import traceback
        traceback.print_exc()
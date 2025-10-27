import os
import sys
import argparse
import pandas as pd
import requests
from datetime import datetime
import logging
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import time
from collections import defaultdict

# ---------------------- CONFIGURACIÓN Y LOGGING ----------------------
def get_access_token():
    token = os.getenv('Access_Token')
    if not token:
        logging.error("❌ Access_Token environment variable not set.")
        sys.exit(1)
    return token

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[logging.StreamHandler()]
    )

# ---------------------- API CANVAS ----------------------
class CanvasAPI:
    def __init__(self, api_url, token):
        self.api_url = api_url
        self.headers = {"Authorization": f"Bearer {token}"}
        self.base_domain = urlparse(api_url).netloc

    def obtener_cursos_por_periodo(self, account_id, term_id):
        """Obtiene todos los cursos de un período específico"""
        url = f"{self.api_url}accounts/{account_id}/courses"
        params = {"enrollment_term_id": term_id, "per_page": 100}
        cursos = []
        
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=30)
                response.raise_for_status()
                cursos.extend(response.json())
                url = response.links['next']['url'] if 'next' in response.links else None
                params = None
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error obteniendo cursos del período {term_id}: {str(e)}")
                break
        
        return cursos

    def obtener_paginas_curso(self, course_id):
        """Obtiene todas las páginas de un curso"""
        url = f"{self.api_url}courses/{course_id}/pages"
        params = {"per_page": 100}
        paginas = []
        
        while url:
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=30)
                
                if response.status_code == 401:
                    logging.warning(f"⚠️ Sin autorización para acceder a páginas del curso {course_id}")
                    return []
                elif response.status_code == 404:
                    logging.warning(f"⚠️ Curso {course_id} no encontrado")
                    return []
                elif response.status_code != 200:
                    logging.warning(f"⚠️ Código {response.status_code} al obtener páginas del curso {course_id}")
                    return []
                
                paginas.extend(response.json())
                url = response.links['next']['url'] if 'next' in response.links else None
                params = None
                
            except requests.exceptions.RequestException as e:
                logging.error(f"❌ Error obteniendo páginas del curso {course_id}: {str(e)}")
                break
        
        return paginas

    def obtener_contenido_pagina(self, course_id, page_url):
        """Obtiene el contenido HTML completo de una página específica"""
        url = f"{self.api_url}courses/{course_id}/pages/{page_url}"
        
        try:
            response = requests.get(url, headers=self.headers, timeout=30)
            
            if response.status_code == 200:
                return response.json()
            else:
                logging.warning(f"⚠️ Código {response.status_code} al obtener contenido de página {page_url}")
                return None
                
        except requests.exceptions.RequestException as e:
            logging.error(f"❌ Error obteniendo contenido de página {page_url}: {str(e)}")
            return None

# ---------------------- VALIDADOR DE ENLACES ----------------------
class LinkValidator:
    def __init__(self, timeout=10, max_retries=2):
        self.timeout = timeout
        self.max_retries = max_retries
        self.cache = {}  # Cache para URLs ya validadas
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Canvas Link Checker)'
        })

    def validar_url(self, url):
        """
        Valida una URL y retorna información sobre su estado
        Retorna: dict con 'valida', 'codigo_http', 'error', 'tipo_error'
        """
        # Si ya validamos esta URL, retornar del cache
        if url in self.cache:
            return self.cache[url]
        
        # Validación básica de formato
        if not url or url.startswith('#') or url.startswith('javascript:') or url.startswith('mailto:'):
            resultado = {
                'valida': True,
                'codigo_http': None,
                'error': None,
                'tipo_error': 'NO_HTTP',
                'es_externa': False
            }
            self.cache[url] = resultado
            return resultado
        
        # Intentar validar la URL
        for intento in range(self.max_retries + 1):
            try:
                # Usar HEAD primero (más rápido)
                response = self.session.head(
                    url, 
                    timeout=self.timeout, 
                    allow_redirects=True,
                    verify=True
                )
                
                # Algunos servidores no responden a HEAD, intentar GET
                if response.status_code == 405 or response.status_code == 501:
                    response = self.session.get(
                        url, 
                        timeout=self.timeout, 
                        allow_redirects=True,
                        verify=True,
                        stream=True  # No descargar todo el contenido
                    )
                
                # Determinar si es externa
                parsed_url = urlparse(url)
                es_externa = parsed_url.netloc != '' and 'instructure.com' not in parsed_url.netloc
                
                # Considerar exitoso cualquier código 2xx o 3xx
                valida = 200 <= response.status_code < 400
                
                resultado = {
                    'valida': valida,
                    'codigo_http': response.status_code,
                    'error': None if valida else f"HTTP {response.status_code}",
                    'tipo_error': None if valida else self._clasificar_error(response.status_code),
                    'es_externa': es_externa,
                    'url_final': response.url  # URL después de redirecciones
                }
                
                self.cache[url] = resultado
                return resultado
                
            except requests.exceptions.SSLError as e:
                if intento == self.max_retries:
                    resultado = {
                        'valida': False,
                        'codigo_http': None,
                        'error': 'SSL Error',
                        'tipo_error': 'SSL_ERROR',
                        'es_externa': True
                    }
                    self.cache[url] = resultado
                    return resultado
                time.sleep(1)
                
            except requests.exceptions.Timeout:
                if intento == self.max_retries:
                    resultado = {
                        'valida': False,
                        'codigo_http': None,
                        'error': 'Timeout',
                        'tipo_error': 'TIMEOUT',
                        'es_externa': True
                    }
                    self.cache[url] = resultado
                    return resultado
                time.sleep(1)
                
            except requests.exceptions.ConnectionError:
                if intento == self.max_retries:
                    resultado = {
                        'valida': False,
                        'codigo_http': None,
                        'error': 'Connection Error',
                        'tipo_error': 'CONNECTION_ERROR',
                        'es_externa': True
                    }
                    self.cache[url] = resultado
                    return resultado
                time.sleep(1)
                
            except requests.exceptions.RequestException as e:
                if intento == self.max_retries:
                    resultado = {
                        'valida': False,
                        'codigo_http': None,
                        'error': str(e)[:100],
                        'tipo_error': 'REQUEST_ERROR',
                        'es_externa': True
                    }
                    self.cache[url] = resultado
                    return resultado
                time.sleep(1)
        
        # Si llegamos aquí, algo salió mal
        resultado = {
            'valida': False,
            'codigo_http': None,
            'error': 'Unknown error',
            'tipo_error': 'UNKNOWN',
            'es_externa': True
        }
        self.cache[url] = resultado
        return resultado

    def _clasificar_error(self, codigo_http):
        """Clasifica el tipo de error según el código HTTP"""
        if codigo_http == 404:
            return 'NOT_FOUND'
        elif codigo_http == 403:
            return 'FORBIDDEN'
        elif codigo_http == 401:
            return 'UNAUTHORIZED'
        elif 500 <= codigo_http < 600:
            return 'SERVER_ERROR'
        elif 400 <= codigo_http < 500:
            return 'CLIENT_ERROR'
        else:
            return 'OTHER_ERROR'

# ---------------------- ANALIZADOR DE PÁGINAS ----------------------
class PageAnalyzer:
    def __init__(self, link_validator, base_url):
        self.link_validator = link_validator
        self.base_url = base_url

    def analizar_pagina(self, html_content, page_url):
        """
        Analiza el contenido HTML de una página
        Retorna un diccionario con toda la información relevante
        """
        if not html_content:
            return {
                'tiene_contenido': False,
                'longitud_html': 0,
                'total_enlaces': 0,
                'enlaces_validos': 0,
                'enlaces_rotos': 0,
                'enlaces_externos': 0,
                'enlaces_internos': 0,
                'total_imagenes': 0,
                'imagenes_rotas': 0,
                'total_videos': 0,
                'usa_http_inseguro': False,
                'enlaces_rotos_lista': [],
                'imagenes_rotas_lista': []
            }
        
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # Información básica
        tiene_contenido = len(html_content.strip()) > 50
        longitud_html = len(html_content)
        
        # Analizar enlaces <a>
        enlaces_info = self._analizar_enlaces(soup, page_url)
        
        # Analizar imágenes <img>
        imagenes_info = self._analizar_imagenes(soup, page_url)
        
        # Analizar videos embebidos
        videos_info = self._analizar_videos(soup)
        
        # Verificar uso de HTTP inseguro
        usa_http_inseguro = self._verificar_http_inseguro(soup)
        
        return {
            'tiene_contenido': tiene_contenido,
            'longitud_html': longitud_html,
            'total_enlaces': enlaces_info['total'],
            'enlaces_validos': enlaces_info['validos'],
            'enlaces_rotos': enlaces_info['rotos'],
            'enlaces_externos': enlaces_info['externos'],
            'enlaces_internos': enlaces_info['internos'],
            'total_imagenes': imagenes_info['total'],
            'imagenes_rotas': imagenes_info['rotas'],
            'total_videos': videos_info['total'],
            'usa_http_inseguro': usa_http_inseguro,
            'enlaces_rotos_lista': enlaces_info['enlaces_rotos_detalle'],
            'imagenes_rotas_lista': imagenes_info['imagenes_rotas_detalle']
        }

    def _analizar_enlaces(self, soup, page_url):
        """Analiza todos los enlaces <a> en la página"""
        enlaces = soup.find_all('a', href=True)
        total = len(enlaces)
        validos = 0
        rotos = 0
        externos = 0
        internos = 0
        enlaces_rotos_detalle = []
        
        logging.info(f"    🔗 Analizando {total} enlaces...")
        
        for i, enlace in enumerate(enlaces):
            href = enlace.get('href', '').strip()
            
            if not href:
                continue
            
            # Convertir enlaces relativos a absolutos
            url_completa = urljoin(self.base_url, href)
            
            # Validar el enlace
            resultado = self.link_validator.validar_url(url_completa)
            
            if resultado['valida']:
                validos += 1
            else:
                rotos += 1
                enlaces_rotos_detalle.append({
                    'url': url_completa,
                    'texto': enlace.get_text(strip=True)[:100],
                    'codigo_http': resultado['codigo_http'],
                    'error': resultado['error'],
                    'tipo_error': resultado['tipo_error']
                })
            
            if resultado.get('es_externa', False):
                externos += 1
            else:
                internos += 1
            
            # Pequeña pausa cada 10 enlaces para no sobrecargar
            if (i + 1) % 10 == 0:
                time.sleep(0.5)
                logging.info(f"      📊 Progreso: {i + 1}/{total} enlaces analizados")
        
        return {
            'total': total,
            'validos': validos,
            'rotos': rotos,
            'externos': externos,
            'internos': internos,
            'enlaces_rotos_detalle': enlaces_rotos_detalle
        }

    def _analizar_imagenes(self, soup, page_url):
        """Analiza todas las imágenes <img> en la página"""
        imagenes = soup.find_all('img', src=True)
        total = len(imagenes)
        rotas = 0
        imagenes_rotas_detalle = []
        
        if total > 0:
            logging.info(f"    🖼️ Analizando {total} imágenes...")
        
        for i, img in enumerate(imagenes):
            src = img.get('src', '').strip()
            
            if not src:
                continue
            
            # Convertir URLs relativas a absolutas
            url_completa = urljoin(self.base_url, src)
            
            # Validar la imagen
            resultado = self.link_validator.validar_url(url_completa)
            
            if not resultado['valida']:
                rotas += 1
                imagenes_rotas_detalle.append({
                    'url': url_completa,
                    'alt': img.get('alt', 'Sin texto alternativo')[:100],
                    'codigo_http': resultado['codigo_http'],
                    'error': resultado['error'],
                    'tipo_error': resultado['tipo_error']
                })
            
            # Pausa cada 10 imágenes
            if (i + 1) % 10 == 0:
                time.sleep(0.5)
        
        return {
            'total': total,
            'rotas': rotas,
            'imagenes_rotas_detalle': imagenes_rotas_detalle
        }

    def _analizar_videos(self, soup):
        """Detecta videos embebidos (iframe, embed, video)"""
        iframes = soup.find_all('iframe')
        embeds = soup.find_all('embed')
        videos = soup.find_all('video')
        
        total_videos = len(iframes) + len(embeds) + len(videos)
        
        return {
            'total': total_videos
        }

    def _verificar_http_inseguro(self, soup):
        """Verifica si hay enlaces o recursos usando HTTP en lugar de HTTPS"""
        # Buscar en enlaces
        enlaces_http = soup.find_all('a', href=lambda x: x and x.startswith('http://'))
        
        # Buscar en imágenes
        imgs_http = soup.find_all('img', src=lambda x: x and x.startswith('http://'))
        
        # Buscar en iframes
        iframes_http = soup.find_all('iframe', src=lambda x: x and x.startswith('http://'))
        
        return len(enlaces_http) > 0 or len(imgs_http) > 0 or len(iframes_http) > 0

# ---------------------- GESTIÓN DE PERÍODOS ----------------------
def obtener_periodos_usuario():
    """Permite al usuario ingresar uno o múltiples períodos académicos"""
    print("\n📅 CONFIGURACIÓN DE PERÍODOS ACADÉMICOS")
    print("Puede ingresar uno o varios períodos separados por comas")
    print("Ejemplo: 1163 o 1163,1164,1165")
    
    while True:
        periodos_input = input("\nIngrese el/los ID(s) de período(s): ").strip()
        
        if not periodos_input:
            print("❌ Debe ingresar al menos un período")
            continue
        
        try:
            periodos_list = [p.strip() for p in periodos_input.split(',') if p.strip()]
            periodos_validados = []
            
            for periodo in periodos_list:
                if periodo.isdigit():
                    periodos_validados.append(periodo)
                else:
                    print(f"❌ '{periodo}' no es un ID válido")
                    break
            else:
                if periodos_validados:
                    print(f"✅ Períodos seleccionados: {', '.join(periodos_validados)}")
                    return periodos_validados
        
        except Exception as e:
            print(f"❌ Error procesando los períodos: {str(e)}")
        
        print("⚠️ Intente nuevamente")

def cargar_cursos_multiples_periodos(api, account_id, periodos_list):
    """Carga cursos de múltiples períodos"""
    logging.info(f"📚 Cargando cursos de {len(periodos_list)} período(s)...")
    
    cursos_por_periodo = {}
    total_cursos = 0
    
    for periodo in periodos_list:
        logging.info(f"📘 Obteniendo cursos del período {periodo}...")
        try:
            cursos = api.obtener_cursos_por_periodo(account_id, periodo)
            cursos_por_periodo[periodo] = cursos
            total_cursos += len(cursos)
            logging.info(f"✅ Período {periodo}: {len(cursos)} cursos encontrados")
        except Exception as e:
            logging.error(f"❌ Error obteniendo cursos del período {periodo}: {str(e)}")
            cursos_por_periodo[periodo] = []
    
    logging.info(f"🎯 RESUMEN DE CARGA:")
    logging.info(f"   • Períodos procesados: {len(periodos_list)}")
    logging.info(f"   • Total cursos encontrados: {total_cursos}")
    
    return cursos_por_periodo

# ---------------------- GENERACIÓN DE INFORME ----------------------
def generar_informe_paginas_multiperiodo(api, cursos_por_periodo, timeout=10):
    """
    Genera un informe completo de páginas con análisis de enlaces rotos
    """
    logging.info("📊 INICIANDO ANÁLISIS DE PÁGINAS Y ENLACES...")
    
    # Inicializar validador y analizador
    link_validator = LinkValidator(timeout=timeout)
    base_url = api.api_url.replace('/api/v1/', '')
    page_analyzer = PageAnalyzer(link_validator, base_url)
    
    # Estructuras para almacenar datos
    detalle_paginas = []
    enlaces_rotos_detallados = []
    imagenes_rotas_detalladas = []
    resumen_por_cursos = []
    resumen_por_periodos = []
    
    total_cursos_global = 0
    total_paginas_global = 0
    
    for periodo_id, cursos_periodo in cursos_por_periodo.items():
        logging.info(f"\n🎓 PROCESANDO PERÍODO {periodo_id} ({len(cursos_periodo)} cursos)")
        
        total_paginas_periodo = 0
        total_enlaces_rotos_periodo = 0
        cursos_con_problemas = 0
        
        for i, curso in enumerate(cursos_periodo, 1):
            curso_id = curso['id']
            curso_nombre = curso.get('name', 'Sin nombre')
            curso_codigo = curso.get('course_code', 'Sin código')
            
            logging.info(f"\n📘 [{i}/{len(cursos_periodo)}] Curso: {curso_nombre} (ID: {curso_id})")
            
            try:
                # Obtener todas las páginas del curso
                paginas = api.obtener_paginas_curso(curso_id)
                total_paginas_curso = len(paginas)
                total_paginas_periodo += total_paginas_curso
                total_paginas_global += total_paginas_curso
                
                logging.info(f"  📄 Total páginas: {total_paginas_curso}")
                
                if total_paginas_curso == 0:
                    resumen_por_cursos.append({
                        'Periodo_ID': periodo_id,
                        'Curso_ID': curso_id,
                        'Curso_Nombre': curso_nombre,
                        'Curso_Codigo': curso_codigo,
                        'Total_Paginas': 0,
                        'Paginas_Con_Problemas': 0,
                        'Total_Enlaces_Rotos': 0,
                        'Total_Imagenes_Rotas': 0
                    })
                    continue
                
                paginas_con_problemas = 0
                enlaces_rotos_curso = 0
                imagenes_rotas_curso = 0
                
                # Analizar cada página
                for j, pagina in enumerate(paginas, 1):
                    page_url = pagina.get('url', '')
                    page_title = pagina.get('title', 'Sin título')
                    page_published = pagina.get('published', False)
                    
                    logging.info(f"  📄 [{j}/{total_paginas_curso}] Analizando: {page_title}")
                    
                    # Obtener contenido completo de la página
                    contenido_completo = api.obtener_contenido_pagina(curso_id, page_url)
                    
                    if not contenido_completo:
                        detalle_paginas.append({
                            'Periodo_ID': periodo_id,
                            'Curso_ID': curso_id,
                            'Curso_Nombre': curso_nombre,
                            'Curso_Codigo': curso_codigo,
                            'Pagina_ID': pagina.get('page_id', 'N/A'),
                            'Pagina_Titulo': page_title,
                            'Pagina_URL': page_url,
                            'Estado_Publicacion': 'Publicada' if page_published else 'No publicada',
                            'Tiene_Contenido': False,
                            'Error': 'No se pudo obtener contenido'
                        })
                        continue
                    
                    html_content = contenido_completo.get('body', '')
                    
                    # Analizar la página
                    analisis = page_analyzer.analizar_pagina(html_content, page_url)
                    
                    # Determinar si tiene problemas
                    tiene_problemas = (
                        analisis['enlaces_rotos'] > 0 or 
                        analisis['imagenes_rotas'] > 0 or 
                        not analisis['tiene_contenido']
                    )
                    
                    if tiene_problemas:
                        paginas_con_problemas += 1
                    
                    enlaces_rotos_curso += analisis['enlaces_rotos']
                    imagenes_rotas_curso += analisis['imagenes_rotas']
                    
                    # Guardar detalle de la página
                    detalle_paginas.append({
                        'Periodo_ID': periodo_id,
                        'Curso_ID': curso_id,
                        'Curso_Nombre': curso_nombre,
                        'Curso_Codigo': curso_codigo,
                        'Pagina_ID': pagina.get('page_id', 'N/A'),
                        'Pagina_Titulo': page_title,
                        'Pagina_URL': f"{base_url}/courses/{curso_id}/pages/{page_url}",
                        'Estado_Publicacion': 'Publicada' if page_published else 'No publicada',
                        'Tiene_Contenido': analisis['tiene_contenido'],
                        'Longitud_HTML': analisis['longitud_html'],
                        'Total_Enlaces': analisis['total_enlaces'],
                        'Enlaces_Validos': analisis['enlaces_validos'],
                        'Enlaces_Rotos': analisis['enlaces_rotos'],
                        'Enlaces_Externos': analisis['enlaces_externos'],
                        'Enlaces_Internos': analisis['enlaces_internos'],
                        'Total_Imagenes': analisis['total_imagenes'],
                        'Imagenes_Rotas': analisis['imagenes_rotas'],
                        'Total_Videos': analisis['total_videos'],
                        'Usa_HTTP_Inseguro': analisis['usa_http_inseguro'],
                        'Fecha_Creacion': pagina.get('created_at', 'N/A'),
                        'Fecha_Actualizacion': pagina.get('updated_at', 'N/A')
                    })
                    
                    # Guardar enlaces rotos detallados
                    for enlace_roto in analisis['enlaces_rotos_lista']:
                        enlaces_rotos_detallados.append({
                            'Periodo_ID': periodo_id,
                            'Curso_ID': curso_id,
                            'Curso_Nombre': curso_nombre,
                            'Pagina_Titulo': page_title,
                            'Pagina_URL': f"{base_url}/courses/{curso_id}/pages/{page_url}",
                            'URL_Enlace_Roto': enlace_roto['url'],
                            'Texto_Enlace': enlace_roto['texto'],
                            'Codigo_HTTP': enlace_roto['codigo_http'],
                            'Error': enlace_roto['error'],
                            'Tipo_Error': enlace_roto['tipo_error']
                        })
                    
                    # Guardar imágenes rotas detalladas
                    for img_rota in analisis['imagenes_rotas_lista']:
                        imagenes_rotas_detalladas.append({
                            'Periodo_ID': periodo_id,
                            'Curso_ID': curso_id,
                            'Curso_Nombre': curso_nombre,
                            'Pagina_Titulo': page_title,
                            'Pagina_URL': f"{base_url}/courses/{curso_id}/pages/{page_url}",
                            'URL_Imagen_Rota': img_rota['url'],
                            'Texto_Alt': img_rota['alt'],
                            'Codigo_HTTP': img_rota['codigo_http'],
                            'Error': img_rota['error'],
                            'Tipo_Error': img_rota['tipo_error']
                        })
                    
                    logging.info(f"    ✅ Enlaces: {analisis['enlaces_validos']}/{analisis['total_enlaces']} válidos")
                    if analisis['enlaces_rotos'] > 0:
                        logging.warning(f"    ⚠️ {analisis['enlaces_rotos']} enlaces rotos encontrados")
                    if analisis['imagenes_rotas'] > 0:
                        logging.warning(f"    ⚠️ {analisis['imagenes_rotas']} imágenes rotas encontradas")
                    
                    # Pequeña pausa entre páginas
                    time.sleep(1)
                
                # Resumen del curso
                if paginas_con_problemas > 0:
                    cursos_con_problemas += 1
                
                total_enlaces_rotos_periodo += enlaces_rotos_curso
                
                resumen_por_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso_id,
                    'Curso_Nombre': curso_nombre,
                    'Curso_Codigo': curso_codigo,
                    'Total_Paginas': total_paginas_curso,
                    'Paginas_Con_Problemas': paginas_con_problemas,
                    'Total_Enlaces_Rotos': enlaces_rotos_curso,
                    'Total_Imagenes_Rotas': imagenes_rotas_curso
                })
                
                logging.info(f"  🎯 Resumen curso: {total_paginas_curso} páginas, {enlaces_rotos_curso} enlaces rotos")
                
            except Exception as e:
                logging.error(f"❌ Error procesando curso {curso_id}: {str(e)}")
                resumen_por_cursos.append({
                    'Periodo_ID': periodo_id,
                    'Curso_ID': curso_id,
                    'Curso_Nombre': curso_nombre,
                    'Curso_Codigo': curso_codigo,
                    'Total_Paginas': 0,
                    'Paginas_Con_Problemas': 0,
                    'Total_Enlaces_Rotos': 0,
                    'Total_Imagenes_Rotas': 0,
                    'Error': str(e)
                })
        
        total_cursos_global += len(cursos_periodo)
        
        # Resumen del período
        resumen_por_periodos.append({
            'Periodo_ID': periodo_id,
            'Total_Cursos': len(cursos_periodo),
            'Cursos_Con_Problemas': cursos_con_problemas,
            'Total_Paginas': total_paginas_periodo,
            'Total_Enlaces_Rotos': total_enlaces_rotos_periodo,
            'Promedio_Paginas_Por_Curso': round(total_paginas_periodo / len(cursos_periodo), 2) if len(cursos_periodo) > 0 else 0
        })

        logging.info(f"\n🏁 PERÍODO {periodo_id} COMPLETADO:")
        logging.info(f"   • Total páginas: {total_paginas_periodo}")
        logging.info(f"   • Cursos con problemas: {cursos_con_problemas}")
        logging.info(f"   • Enlaces rotos: {total_enlaces_rotos_periodo}")
    
    # Crear DataFrames
    df_detalle = pd.DataFrame(detalle_paginas)
    df_resumen_cursos = pd.DataFrame(resumen_por_cursos)
    df_resumen_periodos = pd.DataFrame(resumen_por_periodos)
    df_enlaces_rotos = pd.DataFrame(enlaces_rotos_detallados)
    df_imagenes_rotas = pd.DataFrame(imagenes_rotas_detalladas)
    
    # Estadísticas globales
    total_enlaces_rotos_global = df_detalle['Enlaces_Rotos'].sum() if not df_detalle.empty else 0
    total_imagenes_rotas_global = df_detalle['Imagenes_Rotas'].sum() if not df_detalle.empty else 0
    paginas_sin_contenido = len(df_detalle[df_detalle['Tiene_Contenido'] == False]) if not df_detalle.empty else 0
    paginas_con_http_inseguro = len(df_detalle[df_detalle['Usa_HTTP_Inseguro'] == True]) if not df_detalle.empty else 0
    
    # Generar archivo Excel
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    periodos_str = '_'.join(list(cursos_por_periodo.keys()))
    nombre_archivo = f"informe_paginas_enlaces_{periodos_str}_{timestamp}.xlsx"
    
    logging.info(f"\n📝 Generando archivo Excel: {nombre_archivo}")
    
    with pd.ExcelWriter(nombre_archivo, engine='openpyxl') as writer:
        # Hoja 1: Detalle completo de todas las páginas
        if not df_detalle.empty:
            df_detalle.to_excel(writer, sheet_name='Detalle_Paginas', index=False)
        
        # Hoja 2: Resumen por cursos
        if not df_resumen_cursos.empty:
            df_resumen_cursos.to_excel(writer, sheet_name='Resumen_Por_Cursos', index=False)
        
        # Hoja 3: Resumen por períodos
        if not df_resumen_periodos.empty:
            df_resumen_periodos.to_excel(writer, sheet_name='Resumen_Por_Periodos', index=False)
        
        # Hoja 4: Enlaces rotos detallados
        if not df_enlaces_rotos.empty:
            df_enlaces_rotos.to_excel(writer, sheet_name='Enlaces_Rotos_Detalle', index=False)
        
        # Hoja 5: Imágenes rotas detalladas
        if not df_imagenes_rotas.empty:
            df_imagenes_rotas.to_excel(writer, sheet_name='Imagenes_Rotas_Detalle', index=False)
        
        # Hoja 6: Resumen global
        estadisticas_globales = {
            'Métrica': [
                'Períodos Analizados',
                'Total Cursos Analizados',
                'Total Páginas Analizadas',
                'Páginas con Problemas',
                'Páginas sin Contenido',
                'Total Enlaces Rotos',
                'Total Imágenes Rotas',
                'Páginas con HTTP Inseguro',
                'URLs Validadas (cache)',
                'Fecha del Informe'
            ],
            'Valor': [
                ', '.join(list(cursos_por_periodo.keys())),
                total_cursos_global,
                total_paginas_global,
                len(df_detalle[(df_detalle['Enlaces_Rotos'] > 0) | (df_detalle['Imagenes_Rotas'] > 0)]) if not df_detalle.empty else 0,
                paginas_sin_contenido,
                total_enlaces_rotos_global,
                total_imagenes_rotas_global,
                paginas_con_http_inseguro,
                len(link_validator.cache),
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ]
        }
        
        df_estadisticas = pd.DataFrame(estadisticas_globales)
        df_estadisticas.to_excel(writer, sheet_name='Resumen_Global', index=False)
        
        # Hoja 7: Top cursos con más problemas
        if not df_resumen_cursos.empty:
            top_problemas = df_resumen_cursos.nlargest(20, 'Total_Enlaces_Rotos')[
                ['Periodo_ID', 'Curso_Nombre', 'Curso_Codigo', 'Total_Paginas', 
                 'Paginas_Con_Problemas', 'Total_Enlaces_Rotos', 'Total_Imagenes_Rotas']
            ]
            if not top_problemas.empty:
                top_problemas.to_excel(writer, sheet_name='Top_Cursos_Problemas', index=False)
        
        # Hoja 8: Páginas sin contenido
        if not df_detalle.empty:
            paginas_vacias = df_detalle[df_detalle['Tiene_Contenido'] == False][
                ['Periodo_ID', 'Curso_Nombre', 'Pagina_Titulo', 'Pagina_URL', 
                 'Estado_Publicacion', 'Fecha_Actualizacion']
            ]
            if not paginas_vacias.empty:
                paginas_vacias.to_excel(writer, sheet_name='Paginas_Sin_Contenido', index=False)
        
        # Hoja 9: Páginas con HTTP inseguro
        if not df_detalle.empty:
            paginas_http = df_detalle[df_detalle['Usa_HTTP_Inseguro'] == True][
                ['Periodo_ID', 'Curso_Nombre', 'Pagina_Titulo', 'Pagina_URL', 
                 'Total_Enlaces', 'Enlaces_Rotos']
            ]
            if not paginas_http.empty:
                paginas_http.to_excel(writer, sheet_name='Paginas_HTTP_Inseguro', index=False)
        
        # Hoja 10: Análisis de tipos de error
        if not df_enlaces_rotos.empty:
            analisis_errores = df_enlaces_rotos.groupby('Tipo_Error').size().reset_index(name='Cantidad')
            analisis_errores = analisis_errores.sort_values('Cantidad', ascending=False)
            analisis_errores.to_excel(writer, sheet_name='Analisis_Tipos_Error', index=False)
    
    logging.info(f"\n✅ INFORME GENERADO EXITOSAMENTE: {nombre_archivo}")
    logging.info(f"\n📊 ESTADÍSTICAS FINALES:")
    logging.info(f"   • Períodos analizados: {len(cursos_por_periodo)}")
    logging.info(f"   • Cursos analizados: {total_cursos_global}")
    logging.info(f"   • Páginas analizadas: {total_paginas_global}")
    logging.info(f"   • Enlaces rotos: {total_enlaces_rotos_global}")
    logging.info(f"   • Imágenes rotas: {total_imagenes_rotas_global}")
    logging.info(f"   • URLs en cache: {len(link_validator.cache)}")
    
    return nombre_archivo

# ---------------------- FUNCIÓN PRINCIPAL ----------------------
def main():
    setup_logging()
    
    parser = argparse.ArgumentParser(
        description="Canvas LMS - Analizador de páginas y validador de enlaces (Multi-Período)"
    )
    parser.add_argument(
        '--api_url', 
        type=str, 
        default='https://poli.instructure.com/api/v1/', 
        help='URL base de la API de Canvas'
    )
    parser.add_argument(
        '--account_id', 
        type=int, 
        default=1, 
        help='ID de la cuenta Canvas'
    )
    parser.add_argument(
        '--timeout', 
        type=int, 
        default=10, 
        help='Timeout en segundos para validación de enlaces (default: 10)'
    )
    
    args = parser.parse_args()
    
    # Obtener token
    token = get_access_token()
    api = CanvasAPI(args.api_url, token)
    
    # Configuración de períodos
    periodos_list = obtener_periodos_usuario()
    cursos_por_periodo = cargar_cursos_multiples_periodos(api, args.account_id, periodos_list)
    
    # Verificar si se cargaron cursos
    total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
    if total_cursos == 0:
        logging.error("❌ No se encontraron cursos en los períodos especificados")
        sys.exit(1)
    
    # Menú principal
    while True:
        print("\n" + "="*70)
        print("📋 MENÚ PRINCIPAL - ANÁLISIS DE PÁGINAS Y ENLACES")
        print("="*70)
        print(f"Períodos cargados: {', '.join(list(cursos_por_periodo.keys()))}")
        print(f"Total cursos: {total_cursos}")
        print()
        print("1. Generar informe completo de páginas y enlaces")
        print("2. Cambiar/Agregar períodos académicos")
        print("3. Configurar timeout de validación")
        print("4. Salir")
        print("="*70)
        
        opcion = input("\nSeleccione una opción (1-4): ").strip()
        
        if opcion == "1":
            print("\n" + "="*70)
            print("⚠️  ADVERTENCIA IMPORTANTE")
            print("="*70)
            print(f"Se analizarán {total_cursos} cursos y todas sus páginas.")
            print("Este proceso puede tomar MUCHO TIEMPO dependiendo de:")
            print("  • Cantidad de cursos y páginas")
            print("  • Cantidad de enlaces por página")
            print("  • Velocidad de respuesta de los servidores externos")
            print()
            print("Estimación aproximada:")
            print(f"  • {total_cursos} cursos × ~10 páginas × ~5 enlaces = varios minutos")
            print()
            print(f"Timeout configurado: {args.timeout} segundos")
            print("="*70)
            
            confirmacion = input("\n¿Desea continuar con el análisis? (s/N): ").strip().lower()
            
            if confirmacion == 's':
                try:
                    inicio = datetime.now()
                    logging.info(f"\n🚀 INICIANDO ANÁLISIS - {inicio.strftime('%Y-%m-%d %H:%M:%S')}")
                    
                    nombre_archivo = generar_informe_paginas_multiperiodo(
                        api, 
                        cursos_por_periodo, 
                        timeout=args.timeout
                    )
                    
                    fin = datetime.now()
                    duracion = (fin - inicio).total_seconds()
                    
                    print("\n" + "="*70)
                    print("✅ ANÁLISIS COMPLETADO EXITOSAMENTE")
                    print("="*70)
                    print(f"📁 Archivo generado: {nombre_archivo}")
                    print(f"⏱️  Duración total: {duracion:.2f} segundos ({duracion/60:.2f} minutos)")
                    print("="*70)
                    
                except Exception as e:
                    logging.error(f"\n❌ Error durante el análisis: {str(e)}")
                    import traceback
                    traceback.print_exc()
            else:
                print("❌ Análisis cancelado")
        
        elif opcion == "2":
            print("\n🔄 GESTIÓN DE PERÍODOS")
            print("1. Reemplazar períodos actuales")
            print("2. Agregar períodos adicionales")
            sub_opcion = input("Seleccione una opción (1-2): ").strip()
            
            if sub_opcion == "1":
                periodos_list = obtener_periodos_usuario()
                cursos_por_periodo = cargar_cursos_multiples_periodos(
                    api, 
                    args.account_id, 
                    periodos_list
                )
                total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
                
            elif sub_opcion == "2":
                nuevos_periodos = obtener_periodos_usuario()
                nuevos_cursos = cargar_cursos_multiples_periodos(
                    api, 
                    args.account_id, 
                    nuevos_periodos
                )
                
                for periodo_id, cursos in nuevos_cursos.items():
                    if periodo_id not in cursos_por_periodo:
                        cursos_por_periodo[periodo_id] = cursos
                        logging.info(f"➕ Período {periodo_id} agregado")
                    else:
                        logging.warning(f"⚠️ El período {periodo_id} ya estaba cargado")
                
                total_cursos = sum(len(cursos) for cursos in cursos_por_periodo.values())
        
        elif opcion == "3":
            print(f"\n⏱️  Timeout actual: {args.timeout} segundos")
            print("Recomendaciones:")
            print("  • 5-10 segundos: Rápido, pero puede marcar enlaces lentos como rotos")
            print("  • 10-15 segundos: Balance entre velocidad y precisión (recomendado)")
            print("  • 15-30 segundos: Más preciso, pero análisis más lento")
            
            try:
                nuevo_timeout = int(input("\nIngrese nuevo timeout (segundos): ").strip())
                if 1 <= nuevo_timeout <= 60:
                    args.timeout = nuevo_timeout
                    logging.info(f"✅ Timeout actualizado a {nuevo_timeout} segundos")
                else:
                    print("❌ El timeout debe estar entre 1 y 60 segundos")
            except ValueError:
                print("❌ Valor inválido")
        
        elif opcion == "4":
            print("\n👋 Saliendo de la aplicación...")
            print("Gracias por usar el analizador de páginas de Canvas")
            break
        
        else:
            print("❌ Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()
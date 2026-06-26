"""
HTML generator utilities for course page content.
Handles generation of HTML content for Canvas pages.
"""

from typing import Dict, List, Optional


class HTMLGenerator:
    """Utility class for generating HTML content for Canvas pages."""
    
    @staticmethod
    def generate_iframe_html(course_id: int, file_id: int) -> str:
        """Generate iframe HTML for embedding files."""
        return f"""
<p>
    <iframe style="width: 100%; height: 100vh; border: none;"
            src="https://poli.instructure.com/courses/{course_id}/files/{file_id}/download"
            data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
            data-api-returntype="File">
    </iframe>
</p>
"""
    
    @staticmethod
    def generate_complementary_page_html(course_id: int, file_id: int, unit: int) -> str:
        """Generate HTML for complementary material pages."""
        boton = f"00LC0{unit}.png"
        return f"""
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
    
    @staticmethod
    def generate_material_trabajo_html(course_id: int, files_data: Dict[str, int]) -> str:
        """Generate HTML for material de trabajo page."""
        encabezado = """
<p><span class="iconos"><img id="20600" src="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialtrabajo.png"
                        alt="Bannermaterialtrabajo.png"
                        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/Bannermaterialtrabajo.png"
                        data-api-returntype="File" /></span></p>
"""
        
        contenido_botones = "<p>"
        
        # Botones dinámicos de los archivos
        for path, file_id in files_data.items():
            if path.startswith("3. Material de trabajo/"):
                try:
                    import os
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
                    print(f"⚠ Error procesando archivo '{path}': {e}")
        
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
        
        return encabezado + contenido_botones
    
    @staticmethod
    def generate_material_fundamental_html(course_id: int, unit: int, files_data: Dict[str, int]) -> str:
        """Generate HTML for material fundamental pages."""
        encabezado_html = """
<p><img id="22169" role="banner de página" src="https://imgact.poligran.edu.co/dise_Instruc_v1/cabezote_mat_fund.png" alt=""
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/cabezote_mat_fund.png"
        data-api-returntype="File" /></p>
"""
        
        botones_lectura = []
        botones_actividad = []
        
        for ruta_archivo, file_id in files_data.items():
            if not ruta_archivo.startswith("2. Material fundamental/"):
                continue
            
            import os
            nombre = os.path.basename(ruta_archivo)
            nombre_sin_ext = os.path.splitext(nombre)[0]
            
            if not nombre.startswith(f"U{unit}_"):
                continue
            
            from .file_utils import FileUtils
            nombre_limpio = FileUtils.normalize_text(nombre_sin_ext)
            
            # Determinar tipo y código de imagen
            if "materialfundamental" in nombre_limpio:
                tipo = "material"
                codigo_img = "013INF00"
            elif "lectura" in nombre_limpio:
                tipo = "lectura"
                codigo_img = f"02LF0{unit}"
            elif "formativa" in nombre_limpio:
                tipo = "actividad"
                codigo_img = f"04AF0{unit}"
            elif "sumativa" in nombre_limpio:
                tipo = "actividad"
                if unit == 2:
                    codigo_img = "03AE01"
                elif unit == 4:
                    codigo_img = "03AE02"
                else:
                    print(f"❌ Unidad {unit} con actividad sumativa no tiene imagen definida.")
                    continue
            else:
                print(f"⚠ Archivo desconocido: {nombre_sin_ext}")
                continue
            
            # Botón HTML
            boton_html = f"""
<a class="toModal" title="{nombre_sin_ext}" href="https://poli.instructure.com/courses/{course_id}/files/{file_id}?wrap=1" target="_blank" rel="noopener"
    data-api-endpoint="https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}" data-api-returntype="File">
    <span class="iconos"><img id="20594" style="width: 185px;"
        src="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png" alt="{tipo}"
        data-api-endpoint="https://imgact.poligran.edu.co/dise_Instruc_v1/{codigo_img}.png"
        data-api-returntype="File" /></span></a>"""
            
            # Clasificación visual
            if tipo == "lectura":
                botones_lectura.append(boton_html)
            else:
                botones_actividad.append(boton_html)
        
        # Orden de contenido: Banner > Lecturas > Actividades
        cuerpo_html = encabezado_html + "\n<p>\n" + "\n".join(botones_lectura) + "\n" + "\n".join(botones_actividad) + "\n</p>"
        
        return cuerpo_html
    
    @staticmethod
    def generate_pdf_embed_html(course_id: int, file_id: int, pdf_name: str) -> str:
        """Generate HTML for embedding PDFs in assignments."""
        file_url = f"https://poli.instructure.com/courses/{course_id}/files/{file_id}/download"
        api_endpoint = f"https://poli.instructure.com/api/v1/courses/{course_id}/files/{file_id}"
        
        return (
            f'<a class="instructure_file_link instructure_scribd_file auto_open" '
            f'title="{pdf_name}" href="{file_url}" target="_blank" rel="noopener" '
            f'data-canvas-previewable="true" data-canvas-expanded="true" '
            f'data-api-endpoint="{api_endpoint}" data-api-returntype="File">'
            f'{pdf_name}</a><br><br>'
        )
    
    @staticmethod
    def generate_assignment_header_html() -> str:
        """Generate HTML header for assignments."""
        return '<div><img src="https://moodin.mipoli.co/imgmooact/entregas.jpg" alt="" width="auto" height="auto" /></div>'

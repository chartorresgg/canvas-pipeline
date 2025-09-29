#!/usr/bin/env python3
"""
Script para automatizar el montaje de bancos de preguntas en Canvas
Procesa archivos Word con preguntas y las sube a Canvas usando la API

Requisitos:
- pip install requests python-docx beautifulsoup4 lxml
- Variable de entorno ACCESS_TOKEN configurada
"""

import os
import re
import sys
import requests
from pathlib import Path
from docx import Document
from bs4 import BeautifulSoup
from typing import Dict, List, Tuple, Optional

# Configuración de Canvas
ACCESS_TOKEN = os.getenv('ACCESS_TOKEN')
API_URL = 'https://poli.instructure.com/api/v1/'
ACCOUNT_ID = 1

HEADERS = {
    'Authorization': f'Bearer {ACCESS_TOKEN}',
    'Content-Type': 'application/json'
}

class CanvasQuizAutomation:
    def __init__(self):
        if not ACCESS_TOKEN:
            print("❌ Error: Variable de entorno ACCESS_TOKEN no configurada")
            sys.exit(1)
        
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
    
    def extract_course_id_from_url(self, course_url: str) -> Optional[str]:
        """Extrae el ID del curso de una URL de Canvas"""
        patterns = [
            r'/courses/(\d+)',
            r'courses/(\d+)',
            r'^(\d+)$'  # Si solo ingresa el número
        ]
        
        for pattern in patterns:
            match = re.search(pattern, course_url)
            if match:
                return match.group(1)
        return None
    
    def verify_course_access(self, course_id: str) -> bool:
        """Verifica que se tenga acceso al curso"""
        try:
            response = self.session.get(f"{API_URL}courses/{course_id}")
            return response.status_code == 200
        except Exception as e:
            print(f"❌ Error verificando acceso al curso: {e}")
            return False
    
    def parse_word_document(self, file_path: str) -> Dict:
        """Parsea el documento Word y extrae las preguntas"""
        try:
            doc = Document(file_path)
            questions = []
            current_question = {}
            current_section = None
            
            for table in doc.tables:
                question_data = self.parse_question_table(table)
                if question_data:
                    questions.append(question_data)
            
            return {
                'evaluacion_diagnostica': questions[:5] if len(questions) >= 5 else questions,
                'autoevaluacion': questions[5:6] if len(questions) > 5 else []
            }
            
        except Exception as e:
            print(f"❌ Error procesando documento Word: {e}")
            return {'evaluacion_diagnostica': [], 'autoevaluacion': []}
    
    def parse_question_table(self, table) -> Optional[Dict]:
        """Parsea una tabla de pregunta individual"""
        question_data = {
            'tipo': '',
            'nombre': '',
            'enunciado': '',
            'respuestas': [],
            'respuesta_correcta': None
        }
        
        try:
            for row in table.rows:
                if len(row.cells) >= 2:
                    key = row.cells[0].text.strip().lower()
                    value = row.cells[1].text.strip()
                    
                    if 'tipo de ítem' in key or 'tipo de item' in key:
                        question_data['tipo'] = self.normalize_question_type(value)
                    elif 'nombre del ítem' in key or 'nombre del item' in key:
                        question_data['nombre'] = value
                    elif 'contexto' in key or 'enunciado' in key:
                        question_data['enunciado'] = value
                    elif 'respuestas' in key:
                        question_data['respuestas'], question_data['respuesta_correcta'] = self.parse_answers(row.cells[1])
            
            return question_data if question_data['nombre'] and question_data['enunciado'] else None
            
        except Exception as e:
            print(f"⚠️  Error procesando tabla: {e}")
            return None
    
    def normalize_question_type(self, tipo: str) -> str:
        """Normaliza el tipo de pregunta para Canvas"""
        tipo_lower = tipo.lower()
        if 'verdadero' in tipo_lower and 'falso' in tipo_lower:
            return 'true_false_question'
        elif 'multiple' in tipo_lower or 'opcion' in tipo_lower:
            return 'multiple_choice_question'
        elif 'respuesta' in tipo_lower and 'corta' in tipo_lower:
            return 'short_answer_question'
        elif 'ensayo' in tipo_lower:
            return 'essay_question'
        else:
            return 'multiple_choice_question'  # Por defecto
    
    def parse_answers(self, cell) -> Tuple[List[str], Optional[str]]:
        """Extrae las respuestas y identifica la correcta (marcada en amarillo)"""
        answers = []
        correct_answer = None
        
        # Buscar texto con formato (resaltado)
        for paragraph in cell.paragraphs:
            text = paragraph.text.strip()
            if text:
                # Verificar si hay formato de resaltado
                is_highlighted = False
                for run in paragraph.runs:
                    if run.highlight_color and run.text.strip():
                        is_highlighted = True
                        break
                
                answers.append(text)
                if is_highlighted:
                    correct_answer = text
        
        # Si no hay respuestas en párrafos, intentar extraer del texto completo
        if not answers:
            full_text = cell.text.strip()
            # Dividir por líneas o por patrones comunes
            lines = [line.strip() for line in full_text.split('\n') if line.strip()]
            answers = lines
            
            # Buscar "Verdadero" destacado si es pregunta V/F
            if any('verdadero' in line.lower() for line in lines):
                for line in lines:
                    if 'verdadero' in line.lower():
                        correct_answer = line
                        break
        
        return answers, correct_answer
    
    def create_question_bank(self, course_id: str, bank_name: str) -> Optional[str]:
        """Crea un banco de preguntas en Canvas"""
        data = {
            'question_bank': {
                'title': bank_name
            }
        }
        
        try:
            response = self.session.post(
                f"{API_URL}courses/{course_id}/question_banks",
                json=data
            )
            
            if response.status_code == 200:
                bank_id = response.json()['id']
                print(f"✅ Banco creado: {bank_name} (ID: {bank_id})")
                return str(bank_id)
            else:
                print(f"❌ Error creando banco {bank_name}: {response.status_code}")
                return None
                
        except Exception as e:
            print(f"❌ Error creando banco {bank_name}: {e}")
            return None
    
    def create_question_in_bank(self, course_id: str, bank_id: str, question_data: Dict) -> bool:
        """Crea una pregunta en un banco específico"""
        canvas_question = self.convert_to_canvas_format(question_data)
        
        try:
            response = self.session.post(
                f"{API_URL}courses/{course_id}/question_banks/{bank_id}/questions",
                json={'question': canvas_question}
            )
            
            if response.status_code == 200:
                print(f"  ✅ Pregunta creada: {question_data['nombre']}")
                return True
            else:
                print(f"  ❌ Error creando pregunta {question_data['nombre']}: {response.status_code}")
                print(f"     Respuesta: {response.text[:200]}...")
                return False
                
        except Exception as e:
            print(f"  ❌ Error creando pregunta {question_data['nombre']}: {e}")
            return False
    
    def convert_to_canvas_format(self, question_data: Dict) -> Dict:
        """Convierte los datos de pregunta al formato de Canvas"""
        canvas_question = {
            'question_name': question_data['nombre'],
            'question_text': question_data['enunciado'],
            'question_type': question_data['tipo'],
            'points_possible': 1
        }
        
        if question_data['tipo'] == 'true_false_question':
            # Para preguntas V/F
            correct_answer = question_data['respuesta_correcta']
            if correct_answer and 'verdadero' in correct_answer.lower():
                canvas_question['answers'] = [
                    {'answer_text': 'Verdadero', 'answer_weight': 100},
                    {'answer_text': 'Falso', 'answer_weight': 0}
                ]
            else:
                canvas_question['answers'] = [
                    {'answer_text': 'Verdadero', 'answer_weight': 0},
                    {'answer_text': 'Falso', 'answer_weight': 100}
                ]
        
        elif question_data['tipo'] == 'multiple_choice_question':
            # Para preguntas de opción múltiple
            answers = []
            for answer_text in question_data['respuestas']:
                weight = 100 if answer_text == question_data['respuesta_correcta'] else 0
                answers.append({
                    'answer_text': answer_text,
                    'answer_weight': weight
                })
            canvas_question['answers'] = answers
        
        return canvas_question
    
    def create_quiz(self, course_id: str, quiz_name: str, points: int, question_count: int) -> Optional[str]:
        """Crea un cuestionario en Canvas"""
        data = {
            'quiz': {
                'title': quiz_name,
                'quiz_type': 'assignment',
                'points_possible': points,
                'published': False,
                'description': f'Cuestionario con {question_count} preguntas'
            }
        }
        
        try:
            response = self.session.post(
                f"{API_URL}courses/{course_id}/quizzes",
                json=data
            )
            
            if response.status_code == 200:
                quiz_id = response.json()['id']
                print(f"✅ Cuestionario creado: {quiz_name} (ID: {quiz_id})")
                return str(quiz_id)
            else:
                print(f"❌ Error creando cuestionario {quiz_name}: {response.status_code}")
                return None
                
        except Exception as e:
            print(f"❌ Error creando cuestionario {quiz_name}: {e}")
            return None
    
    def link_bank_to_quiz(self, course_id: str, quiz_id: str, bank_id: str, question_count: int) -> bool:
        """Vincula un banco de preguntas a un cuestionario"""
        data = {
            'quiz_group': {
                'name': 'Preguntas del banco',
                'pick_count': question_count,
                'question_points': 1,
                'assessment_question_bank_id': bank_id
            }
        }
        
        try:
            response = self.session.post(
                f"{API_URL}courses/{course_id}/quizzes/{quiz_id}/groups",
                json=data
            )
            
            if response.status_code == 200:
                print(f"✅ Banco vinculado al cuestionario")
                return True
            else:
                print(f"❌ Error vinculando banco: {response.status_code}")
                return False
                
        except Exception as e:
            print(f"❌ Error vinculando banco: {e}")
            return False
    
    def process_questions(self, course_id: str, questions_data: Dict) -> bool:
        """Procesa todas las preguntas y crea los bancos y cuestionarios"""
        success = True
        
        # Procesar Evaluación Diagnóstica
        if questions_data['evaluacion_diagnostica']:
            print("\n📚 Procesando Evaluación Diagnóstica...")
            
            # Crear bancos individuales para cada pregunta
            for i, question in enumerate(questions_data['evaluacion_diagnostica'], 1):
                bank_name = question['nombre'] or f"Pregunta_{i}_Diagnostica"
                bank_id = self.create_question_bank(course_id, bank_name)
                
                if bank_id:
                    question['points_possible'] = 2  # 10 puntos / 5 preguntas = 2 puntos cada una
                    if not self.create_question_in_bank(course_id, bank_id, question):
                        success = False
                else:
                    success = False
            
            # Crear cuestionario (si no existe)
            quiz_name = "Unidad 1 - Evaluacion diagnostica"
            quiz_id = self.create_quiz(course_id, quiz_name, 10, 5)
            
            if not quiz_id:
                success = False
        
        # Procesar Autoevaluación
        if questions_data['autoevaluacion']:
            print("\n📚 Procesando Autoevaluación...")
            
            question = questions_data['autoevaluacion'][0]
            bank_name = question['nombre'] or "Autoevaluacion_Unidad4"
            bank_id = self.create_question_bank(course_id, bank_name)
            
            if bank_id:
                question['points_possible'] = 20
                if not self.create_question_in_bank(course_id, bank_id, question):
                    success = False
            else:
                success = False
            
            # Crear cuestionario
            quiz_name = "Unidad 4 - Autoevaluacion"
            quiz_id = self.create_quiz(course_id, quiz_name, 20, 1)
            
            if not quiz_id:
                success = False
        
        return success

def main():
    """Función principal del script"""
    print("🚀 Script de Automatización Canvas - Bancos de Preguntas")
    print("=" * 60)
    
    # Inicializar automatizador
    automator = CanvasQuizAutomation()
    
    # Solicitar URL del curso
    while True:
        course_input = input("\n📋 Ingrese el ID o URL del curso Canvas: ").strip()
        course_id = automator.extract_course_id_from_url(course_input)
        
        if course_id:
            print(f"🔍 ID del curso extraído: {course_id}")
            if automator.verify_course_access(course_id):
                print("✅ Acceso al curso verificado")
                break
            else:
                print("❌ No se puede acceder al curso. Verifique el ID y sus permisos.")
        else:
            print("❌ ID de curso inválido. Intente nuevamente.")
    
    # Solicitar archivo Word
    while True:
        file_path = input("\n📄 Ingrese la ruta del archivo Word (.docx): ").strip().strip('"')
        
        if Path(file_path).exists() and file_path.endswith('.docx'):
            print("✅ Archivo encontrado")
            break
        else:
            print("❌ Archivo no encontrado o formato incorrecto. Debe ser un archivo .docx")
    
    # Procesar documento
    print("\n🔄 Procesando documento Word...")
    questions_data = automator.parse_word_document(file_path)
    
    total_questions = len(questions_data['evaluacion_diagnostica']) + len(questions_data['autoevaluacion'])
    print(f"📊 Preguntas extraídas: {total_questions}")
    print(f"   - Evaluación Diagnóstica: {len(questions_data['evaluacion_diagnostica'])}")
    print(f"   - Autoevaluación: {len(questions_data['autoevaluacion'])}")
    
    if total_questions == 0:
        print("❌ No se encontraron preguntas en el documento")
        return
    
    # Confirmar procesamiento
    confirm = input("\n❓ ¿Proceder con la creación en Canvas? (s/n): ").strip().lower()
    if confirm not in ['s', 'si', 'sí', 'y', 'yes']:
        print("❌ Operación cancelada")
        return
    
    # Procesar preguntas
    print("\n🔄 Creando bancos de preguntas en Canvas...")
    success = automator.process_questions(course_id, questions_data)
    
    if success:
        print("\n🎉 ¡Proceso completado exitosamente!")
        print("📝 Recuerde revisar y configurar los cuestionarios en Canvas")
    else:
        print("\n⚠️  Proceso completado con algunos errores")
        print("📝 Revise los mensajes anteriores y complete manualmente si es necesario")

if __name__ == "__main__":
    main()
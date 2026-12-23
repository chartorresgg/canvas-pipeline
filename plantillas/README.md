# Plantillas de los Excel de entrada

Archivos vacíos con las hojas y columnas exactas que lee cada script.

**Si usas los programas de doble clic (`.exe`), no necesitas esta carpeta:** cada uno
ya trae su Excel vacío al lado. Llena ese.

Para los scripts que se ejecutan con Python:

1. **Copia** la plantilla a la carpeta de destino y deja el mismo nombre.
2. Llena la copia. La hoja `Instrucciones` explica cada columna y trae un ejemplo.
3. No cambies el nombre de las columnas ni de las hojas.
4. Guarda y cierra Excel antes de ejecutar el script. Empieza por la simulación.

> **No llenes el archivo de esta carpeta.** Lo que hay aquí se sube a GitHub y no
> debe llevar datos personales. Las copias en las carpetas de destino no se suben.

| Plantilla | Script que la usa | Carpeta de destino |
|---|---|---|
| `GruposPorFranja.xlsx` | `02_courses/01_pregrado_presencial/00_courses.py` | `scripts/02_courses/01_pregrado_presencial/` |
| `cursos_plantilla.xlsx` | `02_courses/04_plantilla/00_crear_desde_plantilla.py` | `scripts/02_courses/04_plantilla/` |
| `cursos.xlsx` | `02_courses/duplicacion/duplicate_courses.py` | `scripts/02_courses/duplicacion/` |
| `duplicar_master.xlsx` | `02_courses/03_aulas_master/inventario_aulas_master.py` | `scripts/02_courses/03_aulas_master/` |
| `diseno_instruccional_aulas_master.xlsx` | `02_courses/03_aulas_master/inventario_aulas_master.py` | `data/03_aulas_master/` |
| `cursos_para_profesores.xlsx` | `02_courses/03_aulas_master/agregar_profesores_estudiantes.py` | Cualquier carpeta |
| `matriculas_nrc.xlsx` | `03_users/01_enrollments/03_matricula_por_nrc.py` | `scripts/03_users/01_enrollments/` |
| `matriculaciones.xlsx` | `03_users/01_enrollments/00_enrollment.py` | `scripts/03_users/01_enrollments/` |
| `data_docentes.xlsx` | `03_users/01_enrollments/00_docentes/01_enrollment_docentes.py` | `scripts/03_users/01_enrollments/00_docentes/` |
| `paresmen.xlsx` | `03_users/01_enrollments/01_paresmen/02_enrollment_paresmen.py` | `scripts/03_users/01_enrollments/01_paresmen/` |
| `data.xlsx` | `04_activities/ampliacion_tardios/00_ampliacion_por_sis.py` | `scripts/04_activities/ampliacion_tardios/` |
| `data_pidm.xlsx` | `04_activities/ampliacion_tardios/01_ampliacion_por_pidm.py` | `scripts/04_activities/ampliacion_tardios/` |
| `estudiantes_tardíos.xlsx` | `04_activities/assignments/02_ampliacion_actividades.py` | `scripts/04_activities/assignments/` |

`cursos_para_profesores.xlsx` puede tener cualquier nombre: el script pide la ruta.

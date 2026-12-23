# Automatización — los scripts operativos

Scripts que leen o escriben en Canvas a través de `canvas_toolkit`. Esta es la
cara de **escritura** del proyecto: varios crean cursos, matriculan o cambian
fechas en producción, y por eso tienen el estándar más estricto (ver abajo).

| Documento | Para qué |
|---|---|
| [catalogo-scripts.md](catalogo-scripts.md) | Qué hace cada script, qué necesita y qué produce |
| [ejecutables.md](ejecutables.md) | Crear los `.exe` de 11 scripts y repartirlos |
| [../guia-usuario.md](../guia-usuario.md) | Usarlos sin ser programador |
| [../getting-started.md](../getting-started.md) | Preparar el entorno para ejecutarlos |
| [../arquitectura/canvas-toolkit.md](../arquitectura/canvas-toolkit.md) | La librería que todos usan |

**Dónde se documenta cada cosa:**

- **Cómo se usa un script** → su docstring al inicio del archivo y su `--help`.
  Es la fuente de verdad: vive junto al código y cambia con él.
- **Qué scripts existen** → el [catálogo](catalogo-scripts.md), que es un
  índice. Una prueba (`tests/test_scripts_compilan.py`) falla si un script no
  tiene ficha o si una ficha apunta a un script que ya no existe.
- **Un flujo que comparten varios scripts** → un `README.md` en la carpeta del
  dominio, como `scripts/02_courses/03_aulas_master/README.md`.

Quien crea, renombra o borra un script actualiza su ficha del catálogo en el
mismo commit.

---

## Organización por dominio

Cada subcarpeta es un dominio de negocio independiente. Los scripts leen un archivo de entrada (Excel/CSV) o piden parámetros por consola, llaman a la API de Canvas vía `canvas_toolkit`, y generan un reporte Excel con timestamp bajo `data/`.

| Carpeta | Dominio |
|---|---|
| `02_courses/00_auditoria/` | Auditoría de configuración de cursos (solo lectura) |
| `02_courses/01_pregrado_presencial/` | Creación masiva de cursos pregrado |
| `02_courses/03_aulas_master/` | Carga de contenido a cursos (aulas máster) |
| `02_courses/04_plantilla/` | Creación de cursos desde plantilla |
| `02_courses/05_content_links/` | Auditoría de enlaces y páginas HTML |
| `02_courses/duplicacion/` | Duplicación masiva de cursos |
| `03_users/00_history_user/` | Historial de accesos y diagnóstico por usuario |
| `03_users/01_enrollments/` | Matriculación masiva de estudiantes y docentes |
| `03_users/02_profile/` | Perfil de usuario |
| `03_users/03_course_users/` | Exportación de usuarios por curso |
| `04_activities/assignments/` | Fechas, ampliaciones e informes de actividades |
| `04_activities/discussions/` | Auditoría y gestión de foros |
| `06_notas/` | Notas y calificaciones |
| `local/planes_de_estudio/` | Planes de estudio (sin API Canvas) |

## Estándar de script v3

Todo script que **muta** Canvas debe tener: (1) modo dry-run, (2) validación previa de existencia, (3) confirmación explícita, (4) reporte Excel con resultado por fila, (5) salida con timestamp bajo `data/` vía `get_output_dir`. Los de solo lectura: (4) y (5). Los scripts de "segunda generación" (`00_enrollment`, `01_enrollment_docentes`, `00_courses`, `01_fechas_actividades`, `00_historial_usuario`, `03_informe_actividades`) son la referencia del patrón.

## Flujo de datos típico

```
Archivo Excel/CSV (entrada)
        │
        ▼
   io_utils.load_excel()
        │
        ▼
   Validación de columnas
        │
        ▼
   CanvasClient.get/post/put/paginate()
        │
   ┌────┴────┐
  API OK   Error → logger.error() + registro en reporte
   │
   ▼
   Lista de resultados
        │
        ▼
   io_utils.save_excel()  →  data/<carpeta>/<nombre>_<timestamp>.xlsx
```

---


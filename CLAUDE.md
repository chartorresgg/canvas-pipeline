# Reglas para trabajar en este proyecto

Automatización de Canvas LMS del Politécnico Grancolombiano. Los scripts operan
sobre la instancia **real**: cambian cursos, matrículas y fechas de estudiantes.
Quienes lo usan y mantienen no son ingenieros de sistemas: explica en español,
con palabras sencillas, qué vas a hacer y cómo comprobarlo.

## Nunca

- Ejecutar un script en modo real sin que la persona lo pida para ese caso
  concreto. Primero la simulación y la revisión del Excel que genera.
- Llamar a Canvas con POST, PUT o DELETE por fuera de los scripts, ni siquiera
  "para probar". Las pruebas usan clientes falsos.
- Mostrar, copiar o subir el token o el contenido de `.env`.
- Versionar `data/`, `logs/` o Excel con datos de personas, ni pegarlos en
  servicios externos. Las excepciones de `.gitignore` son deliberadas; no las
  amplíes sin confirmar que el archivo no tiene datos personales.
- Llenar los archivos de `plantillas/`: se copian y se llena la copia.
- Quitar una confirmación o una simulación para ir más rápido.

## Cómo ejecutar

```powershell
.venv\Scripts\python.exe scripts/<ruta>.py     # un script
.venv\Scripts\python.exe -m pytest -q          # todas las pruebas, sin red
```

Python 3.13. Con 3.15 la instalación falla (pandas 2.x).

## Dónde está cada cosa

- `docs/automatizacion/catalogo-scripts.md`: qué hace, recibe y genera cada script.
- `canvas_toolkit/`: cliente de Canvas, configuración, periodos y menús. Úsalo
  siempre; no hagas llamadas directas con `requests`.
- `plantillas/`: Excel de entrada vacíos.
- `docs/contribuir.md`: convenciones de nombres y commits.

## Al cambiar código

1. Trabaja en una rama, no en `main`.
2. Un script que escribe en Canvas pregunta el modo con
   `canvas_toolkit.cli.preguntar_modo()`, pide confirmación y deja un informe
   por fila (`_simulado` en simulación).
3. Agrega o ajusta pruebas en `tests/`, incluida una que verifique que la
   simulación no escribe.
4. Actualiza la ficha del catálogo y, si cambian las columnas de un Excel, su
   plantilla. Las pruebas fallan si falta alguna.
5. Corre todas las pruebas. Haz commit o push solo si la persona lo pide.

Once scripts se reparten también como `.exe` (`ejecutables/construir.py`). En ellos
usa `carpeta_script(__file__)` y `get_output_dir(__file__)`, nunca `__file__`
directamente. Al corregir uno hay que reconstruir su `.exe` y volver a repartirlo.

## Trampas conocidas

- `script_cargue_contenidos.py` publica lo que haya en la hoja `Cargar` de `GM_ESC562.xlsx`, que se llena para cada módulo.
- `duplicate_courses.py` publica el curso aunque la copia no haya terminado a
  los 10 minutos.
- `02_enrollment_paresmen.py` borra matrículas y la opción 4 de
  `00_subgrupos.py` elimina grupos: no se deshacen.
- `contents_migration.py` borra el contenido anterior del NRC antes de copiar.
- Una variable de Windows con el token gana sobre la del `.env`.
- "El ingreso no existe" casi siempre es `terms_power_bi.csv` desactualizado.
- ID de Canvas, PIDM, NRC e ID SIS son cosas distintas; confirma cuál pide el script.

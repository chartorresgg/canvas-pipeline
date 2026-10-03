# Convenciones del proyecto

Guía de referencia para commits, nombrado de archivos y estilo de código. El objetivo es que cualquier persona pueda leer el historial de git y entender qué cambió, por qué, y en qué área del proyecto.

---

## Commits

### Formato

```
<tipo>(<ámbito>): <descripción corta en imperativo>

[cuerpo opcional — qué y por qué, no cómo]

[footer opcional — referencias a issues, breaking changes]
```

- La primera línea no debe superar **72 caracteres**.
- Usar **minúsculas** en tipo y ámbito.
- La descripción usa el **imperativo presente**: "agregar", "corregir", "actualizar" (no "agregado", "se agregó").
- El cuerpo es opcional pero recomendado cuando el cambio no es obvio.

---

### Tipos de commit

| Tipo | Cuándo usarlo |
|---|---|
| `feat` | Nuevo script, nueva funcionalidad o nuevo módulo |
| `fix` | Corrección de un bug o comportamiento incorrecto |
| `refactor` | Reestructuración de código sin cambio de comportamiento |
| `docs` | Cambios en documentación (`.md`, comentarios, docstrings) |
| `chore` | Mantenimiento: dependencias, `.gitignore`, configuración del proyecto |
| `test` | Agregar o corregir pruebas |
| `style` | Formato, espacios, comillas — sin cambio de lógica |
| `perf` | Mejora de rendimiento |

---

### Ámbitos

El ámbito identifica el área del proyecto afectada. Usar el nombre del módulo o carpeta:

| Ámbito | Área |
|---|---|
| `toolkit` | `canvas_toolkit/` |
| `enrollment` | `scripts/01_massive_enrollment/` |
| `courses` | `scripts/02_courses_pregradopresencial/` |
| `dates` | `scripts/04_activities_dates/` |
| `historial` | `scripts/12_historial_usuario/` |
| `forums` | `scripts/00_forums_basicsciences/` |
| `models` | `models/` |
| `controllers` | `controllers/` |
| `docs` | `docs/` o `README.md` |
| `config` | `.env`, `requirements.txt`, configuración general |

Si el commit afecta varios ámbitos sin un dominante claro, omitir el ámbito.

---

### Ejemplos correctos

```
feat(toolkit): agregar detección de throttling 403 con header de cuota

fix(enrollment): corregir error al procesar IDs de usuario vacíos

refactor(courses): migrar script de creación de cursos a canvas_toolkit

docs: actualizar README con estructura actual del proyecto

chore(config): agregar python-dotenv a requirements.txt

feat(historial): agregar columna de comentarios de actividad en reporte

fix(dates): separar fechas de ampliación (override) de fechas generales
```

---

### Ejemplos incorrectos

```
# Demasiado vago
update scripts

# No usa imperativo
feat(courses): se agregó la validación de fechas

# Mezcla tipo y descripción en mayúsculas
Feat: Nuevo Script de Matriculación

# Sin tipo
arreglar bug de paginación en historial
```

---

## Nombrado de archivos

### Scripts

- Formato: `NN_nombre_descriptivo.py` donde `NN` es un número de orden de dos dígitos.
- Usar `snake_case`, sin espacios ni caracteres especiales.
- El nombre debe describir la acción principal del script.

```
00_enrollment.py          # correcto
00_historial_usuario.py   # correcto
10 - CrearCursosBase.py   # incorrecto (espacios, guiones, mayúsculas)
script_nuevo.py           # incorrecto (sin número de orden)
```

### Archivos de datos y reportes

- Formato: `<descripcion>_<timestamp>.xlsx`
- El timestamp lo genera `io_utils.generate_timestamp()`: `YYYYMMDD_HHMMSS`

```python
from canvas_toolkit.io_utils import get_output_dir, generate_timestamp

output_dir = get_output_dir(__file__)
output_file = output_dir / f"reporte_matriculaciones_{generate_timestamp()}.xlsx"
```

---

## Estilo de código

### Imports

Orden estándar (PEP 8):
1. Librería estándar de Python
2. Librerías externas (requests, pandas, etc.)
3. Módulos internos del proyecto (`canvas_toolkit`, `models`, etc.)

```python
import os
from pathlib import Path

import pandas as pd

from canvas_toolkit import CanvasClient, get_logger
from canvas_toolkit.io_utils import load_excel, save_excel, get_output_dir
```

### Logger

Cada script define su logger al inicio, usando el nombre del script:

```python
logger = get_logger("nombre_del_script")
```

### Variables de entorno

Nunca hardcodear credenciales. Siempre leer desde `config` o desde el entorno:

```python
from canvas_toolkit import config

token = config.get_access_token()   # correcto
token = "7~AbCdEfGhIj..."           # nunca
```

---

## Ramas (branches)

Para este proyecto de un solo desarrollador, el flujo es simple:

- `main` — rama principal, siempre debe estar en estado funcional.
- Para cambios experimentales o riesgosos, crear una rama descriptiva:

```
feat/migrar-scripts-historial
fix/throttling-403-canvas
```

Hacer merge a `main` una vez probado el cambio.

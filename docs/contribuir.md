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

El ámbito identifica el área del proyecto afectada. Estos son los que ya
aparecen en el historial; usar uno de ellos antes de inventar otro:

| Ámbito | Área |
|---|---|
| `toolkit` | `canvas_toolkit/` |
| `warehouse` | `canvas_warehouse/` |
| `aulas-master` | `scripts/02_courses/03_aulas_master/` |
| `courses` | Otros scripts de `scripts/02_courses/` |
| `enrollments`, `docentes`, `subgrupos`, `historial` | Scripts de `scripts/03_users/` |
| `fechas`, `ampliacion`, `tardios`, `informe`, `foros` | Scripts de `scripts/04_activities/` |
| `tests` | `tests/` |
| `config` | `.env.example`, `requirements.txt`, `pyproject.toml` |

Los cambios solo de documentación usan el tipo `docs` sin ámbito, o con el del
área que documentan (`docs(warehouse): …`). Si el commit afecta varios ámbitos
sin uno dominante, se omite el ámbito.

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

Antes del merge: pruebas en verde (`python -m pytest -q`) y `git status`
limpio.

---

## Reorganizar el repositorio

Mover carpetas, renombrar paquetes o reordenar `docs/` es de los cambios más
fáciles de hacer mal sin notarlo: nada falla al mover, y lo roto aparece
semanas después como un import que no existe o un enlace que lleva a ningún
sitio. Este es el procedimiento que se siguió en la reorganización de
octubre de 2026 (rama `refactor/organizar-repo`), con los errores que se
encontraron en el camino.

### Antes de empezar

1. **Escribir la estructura de destino y acordarla.** Un árbol en texto basta.
   Decidir también qué *no* se toca: en esa reorganización `scripts/` se
   quedó igual porque funcionaba y el `.exe` dependía de sus rutas.
2. **Partir de un árbol limpio** (`git status` sin cambios) y crear una rama:
   `git switch -c refactor/<tema>`.
3. **Revisar cada archivo sin versionar antes de añadirlo.** Así apareció una
   copia `.json.bak` con PIDM de estudiantes que la regla del `.gitignore` no
   cubría; un `git add .` la habría subido.

### Durante

4. **Mover siempre con `git mv`, nunca arrastrando en el explorador.** Git lo
   registra como renombrado (`R` en `git status`) y conserva el historial:
   `git log --follow <archivo>` sigue mostrando su vida bajo el nombre
   anterior.
5. **Un commit por fase, y que cada uno deje el repo funcionando.** Mover
   código en un commit y corregir errores en otro: si el que mueve también
   cambia lógica, una revisión no puede distinguir qué es qué.
6. **Si se crea un paquete nuevo, reinstalar:** `pip install -e .`. La
   instalación editable registra los paquetes que existen al instalar; uno
   nuevo no se importa hasta reinstalar.
7. **Cerrar en el editor las pestañas de los archivos movidos.** Al guardar,
   el editor recrea el archivo en su ruta vieja. Pasó con
   `docs/arquitectura.md`, que reapareció como un duplicado sin versionar.

### Después de cada fase

8. **Ejecutar las pruebas.** Además del código, comprueban la documentación:
   - `test_scripts_compilan.py`: cada script tiene ficha en el catálogo y
     cada ficha apunta a un script que existe.
   - `test_docs_enlaces.py`: cada enlace relativo de los `.md` apunta a un
     archivo que existe. La primera vez encontró 28 enlaces rotos.
9. **Buscar las menciones en texto plano**, que ninguna prueba ve: una ruta
   escrita entre comillas invertidas no es un enlace. Buscar el nombre viejo
   en todo el repo (Ctrl+Shift+F en VS Code, o
   `git grep "nombre_viejo"`) y corregir cada aparición, salvo en
   `docs/historico/`, cuyo contenido no se edita.
10. **Probar los comandos de verdad**, no solo las pruebas: `--help` de cada
    uno y una ejecución que no modifique nada importante.

### Qué buscar al revisar el commit

- En `git show --stat HEAD`, los archivos movidos aparecen como
  `{viejo => nuevo}` con `0` líneas cambiadas. Si un archivo movido muestra
  muchas líneas cambiadas, se mezcló mover con editar.
- Ningún archivo inesperado en la lista.
- Las pruebas en verde.

### Cambios de lógica durante una reorganización

Si al mover algo se descubre un error, como pasó con `--solo-cargar`, no se
corrige en el mismo commit. Se anota y se corrige en su propio commit de tipo
`fix`, con una prueba. Antes de dar la prueba por buena hay que reintroducir
el error y comprobar que la prueba lo detecta: una prueba que nunca se ha
visto fallar no demuestra nada.


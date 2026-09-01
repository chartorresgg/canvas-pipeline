# Aulas Máster

Dos scripts que suenan parecido y no lo son. Ambos terminan llamando al mismo
endpoint de Canvas (`content_migrations` con `course_copy_importer`), pero
resuelven momentos distintos del ciclo de vida de un aula.

| | `script_cargue_contenidos.py` | `contents_migration.py` |
|---|---|---|
| **Qué hace** | Monta un aula nueva desde cero | Propaga un aula ya montada |
| **De dónde saca el contenido** | Un archivo ZIP del proveedor | Un aula máster que ya vive en Canvas |
| **A dónde va** | Un curso nuevo (o uno existente vacío) | Los NRC hijos de esa máster |
| **Cuándo se usa** | Al recibir el material de un aula | Cada periodo, al abrir los NRC |
| **Destinos por corrida** | Uno | Decenas |

## `script_cargue_contenidos.py` — construir el aula

El insumo es un **ZIP** que llega del proveedor de contenidos. El script lo
extrae, normaliza la estructura de carpetas, sube los archivos, detecta el
contenido interactivo, actualiza las páginas y vincula los PDF a sus
actividades. Al terminar hay un aula máster lista.

Se ejecuta **una vez por aula**, cuando el contenido es nuevo. El ZIP se busca
en `AULAS_MASTER_ZIP_DIR`.

## `contents_migration.py` — repartir el aula

El insumo es el **ID de Canvas de un aula máster** que ya existe. Del
`sis_course_id` (`MYE-42734-000000`) extrae el código de materia y encuentra
sus NRC hijos en los periodos que se elijan.

Se ejecuta **cada periodo**, y toca decenas de cursos por corrida. Por eso
tiene dos salvaguardas que el otro no necesita:

- **Modo diagnóstico** (solo lectura), que compara cada NRC con su máster y
  dice cuánto ha divergido antes de tocar nada.
- **Bloqueo por entregas**: un NRC cuyas tareas ya tienen entregas de
  estudiantes se descarta entero. Canvas *agrega* en vez de reemplazar, así
  que migrar sobre un curso en marcha destruiría trabajo sin deshacer.

## En qué orden se usan

```
ZIP del proveedor
      │
      ▼  script_cargue_contenidos.py   (una vez, al recibir el material)
 Aula máster  MYE-42734-000000
      │
      ▼  contents_migration.py         (cada periodo)
 NRC hijos    MYE-42734-202680-K1-10639
              MYE-42734-202680-K1-10640
              ...
```

## Archivos de apoyo

`templates_aulasmaster.xlsx`, `GM_ESC562.xlsx` y `course_front.html` son
recursos de `script_cargue_contenidos.py` y se versionan junto a él.

## Nota histórica

`contents_migration.py` se llamó `01_migrar_a_nrcs.py`. Su suite es
`tests/test_migrar_nrcs.py`, que conserva el nombre anterior.

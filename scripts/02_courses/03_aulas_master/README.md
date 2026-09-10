# Aulas Máster

`inventario_aulas_master.py` dice **cuáles son** las aulas. Los otros dos las
**construyen** y las **reparten**.

## `inventario_aulas_master.py` — saber qué hay

Solo lectura. Recorre los periodos de Canvas donde viven las aulas máster
(términos `105` y `106`, no subcuentas) y clasifica cada curso por su ID SIS.
Un aula máster **activa** es la que cumple la codificación `<CÓDIGO>-000000`
(`TIC-52650-000000`); lo demás que viva en esos periodos —cursos con NRC,
cursos sin ID SIS, códigos con dedazo— se reporta aparte en vez de omitirse.

Genera dos Excel en `data/03_aulas_master/`: el inventario completo del
periodo y el de solo las aulas activas, que es el universo de trabajo de
cualquier revisión de calidad.

Además comprueba las dos reglas duras del catálogo:

- **Un código, una sola aula.** Dos aulas activas con el mismo código dejan a
  quien copia contenido eligiendo entre dos semillas igual de válidas.
- **Cada nivel en su periodo.** El dígito que sigue al guion dice el nivel
  (`CSC-42239` → 4 → Pregrado; `TIC-52650` → 5 → Posgrado) y cada nivel tiene
  su periodo (105 y 106). Un aula de posgrado alojada en el periodo de
  pregrado queda fuera del alcance de todo proceso que recorra su periodo.

Los incumplimientos salen en la consola al terminar, no solo enterrados en
una hoja del Excel.

### El menú

Las funciones se agrupan por lo que contestan, no por el orden en que se
escribieron. El árbol está declarado **entero**, con las ramas que todavía no
tienen nada colgando:

| Rama | Contesta | Opciones |
|---|---|---|
| 📚 Catálogo de aulas | ¿qué aulas hay y cuáles cumplen? | ✔ Inventario completo · ✔ Solo las activas · Nombres del aula |
| ⚙️ Configuración del aula | ¿cómo está montada? | ✔ Configuraciones del curso (informe pendiente · **✔ publicar / despublicar**) · Permisos |
| 📦 Contenidos | ¿qué recursos tiene cada aula? | ✔ Simuladores (PLEXIN) · Actividades · Importación de contenidos |
| 👥 Usuarios | ¿quién está dentro del aula? | Usuarios matriculados |
| 📣 Comunicación | anuncios y foros | Anuncios · Foros |

Declararlo entero es lo que fija **dónde** entra cada función que venga, para
que la próxima no invente una rama ni acabe colgada de la primera que le
quedaba a mano.

**Lo que falta se muestra**, marcado como `· (pendiente)` y con la cuenta en
la rama (`(2 de 3)`); elegirlo avisa y devuelve al menú. El menú es también
el mapa de lo previsto, y un mapa que solo se puede leer abriendo el código
no le sirve a quien usa el script. Construir una función pendiente es
cambiar `Opcion("📝 Actividades")` por `Opcion("📝 Actividades", lambda: ...)`.

Los menús son datos —listas de `Opcion` y `Grupo`—, así que agregar una
función es una línea más en la rama que le toca, no otro `elif`. Los cursos
se descargan una sola vez por corrida y los comparten todas las opciones.

### Publicar y despublicar (lo único que escribe)

`Configuración del aula → Configuraciones del curso → Publicar / Despublicar`.
**Es la única parte del script que modifica Canvas**, y por eso va etiquetada
como acción en el menú: quien entra a esa rama buscando un inventario no debe
encontrarse un cambio masivo disfrazado de informe.

Publicar es `course[event]=offer` y despublicar `claim`. Cuatro salvaguardas:

1. **Se elige el alcance** —todas, o solo un periodo— y cada opción dice
   cuántas aulas son antes de elegirla.
2. **Solo se tocan las que hace falta.** De las 1231 aulas reales, 1226 ya
   están publicadas: «publicar todas» son **5 escrituras, no 1231**. Las que
   ya están como se quieren se reportan como `Ya estaba así` sin gastar una
   llamada.
3. **Simula por defecto** (`preguntar_modo`), y en ejecución real pide
   confirmación con el número de aulas delante.
4. **Un fallo no detiene el lote.** Canvas **rechaza despublicar un curso que
   ya tenga entregas** de estudiantes; el script avisa antes de empezar
   cuántas de las elegidas tienen estudiantes, deja que Canvas responda, y
   anota su negativa por aula en la hoja `Fallidas` — esas aulas quedan como
   estaban.

El informe (`publicacion_<verbo>_<ts>.xlsx`, con sufijo `_simulado` en las
simulaciones) trae el estado antes y después de cada aula.

### Simuladores (PLEXIN)

El simulador es una LTI llamada PLEXIN que apunta a
`apiplexin.poligran.edu.co`. Canvas deja huella de ella en sitios distintos y
ninguno es *el* sitio, así que se miran todos y el informe dice en cuál
apareció —de eso depende qué hay que arreglar:

| Dónde | Qué significa el «publicado» |
|---|---|
| Herramienta instalada en el curso | no aplica: se instala, no se publica |
| Ítem de módulo | el botón publicar/despublicar de la interfaz |
| Actividad con entrega por LTI | idem, sobre la actividad |
| Navegación del curso | la pestaña oculta existe pero el estudiante no la ve |
| HTML de una página | **opcional**, se pregunta antes (ver abajo) |

Se compara por **dominio**, no por la URL completa: la ruta cambia entre
instalaciones y atarse a ella daría «no lo tiene» en aulas que sí lo tienen.
Las URLs encontradas se reportan tal cual, para poder confirmar cuál se usa.

**El barrido del HTML de las páginas es opcional** porque Canvas no devuelve
el cuerpo de la página en el listado: hay que pedir cada página por separado,
una llamada por página. Sobre ~1200 aulas eso son decenas de miles de
llamadas y el barrido pasa de minutos a horas. El script lo pregunta antes de
empezar.

Dos columnas que no hay que confundir: `tiene_simulador` y
`visible_estudiantes`. Un ítem despublicado es un aula que **sí** lo tiene y
que **no** lo muestra, y son dos arreglos distintos. Y lo que no se pudo
mirar (un 403 de permisos) queda en `revision_incompleta`, para que ese «No»
nunca se lea como ausencia.

### E-Books

No son una LTI: son un **botón de HTML** pegado dentro del cuerpo de una
página, con un enlace a `ebooks.poligran.edu.co`. Canvas no indexa eso, así
que hay que leer el HTML — lo mismo que en los simuladores sale carísimo.

Aquí sale barato porque solo viven en **dos páginas**: `Inicio` y `Material
de trabajo`. Se pide el listado de páginas (una llamada, y ahí vienen los
títulos) y solo se descarga el cuerpo de esas dos. El menú ofrece tres
alcances:

| Modo | Coste | Sobre ~1200 aulas |
|---|---|---|
| 1. Solo esas dos páginas | ~3 llamadas/aula | minutos |
| 2. Esas dos + barrido completo de las que queden ciegas **(recomendado)** | ~3, más ~26 sobre las pocas ciegas | minutos |
| 3. Todas las páginas de todas las aulas | ~26 llamadas/aula | horas |

El **modo 2** es el que cierra el único agujero real del inventario sin pagar
el precio del 3: un aula sin ninguna de las dos páginas sale de la primera
pasada con un "No tiene E-Book" que no significa nada, así que se repasa
entera solo a esas. En la instancia real son 135 de 1231 — ~3.500 llamadas en
vez de las ~32.000 del modo 3.

Como el alcance puede variar entre aulas dentro de una misma corrida, cada
fila lleva el suyo en la columna `alcance` y el resumen cuenta por aula: un
"modo global" mentiría.

Los títulos se comparan **normalizados** —sin tildes, sin mayúsculas y sin la
numeración de delante— porque el mismo nombre aparece escrito de varias
formas (`3. Material de trabajo`, `Material de Trabajo`, `material de
trabajo`); el slug de la URL sirve de respaldo cuando el título no coincide.

El conteo va por **URL distinta**: el botón trae la misma dirección en el
`href` y en el `data-api-endpoint` que Canvas añade solo, y contar las dos
duplicaría todos los E-Books del informe. Un mismo E-Book enlazado desde las
dos páginas también cuenta una vez — como recurso del aula es uno.

Un aula donde **no exista ninguna** de las dos páginas sale marcada: ahí no
se miró nada y el «No tiene E-Book» no significa nada. Que falte solo una de
las dos se anota en `paginas_esperadas_ausentes` pero no dispara el aviso —
en la instancia real casi ninguna aula tiene las dos (718 solo `Inicio`, 365
solo `Material de trabajo`), así que avisar de todas ahogaría el caso que sí
importa.

Cuidado con dos "activo" distintos: la **clasificación** la da el ID SIS, y el
**estado** (publicado / sin publicar) es el `workflow_state` de Canvas. Van en
columnas separadas para que un aula bien codificada pero despublicada no
desaparezca del informe.

## Los otros dos: construir y repartir

Suenan parecido y no lo son. Ambos terminan llamando al mismo
endpoint de Canvas (`content_migrations` con `course_copy_importer`), pero
resuelven momentos distintos del ciclo de vida de un aula.

| | `script_cargue_contenidos.py` | `contents_migration.py` |
|---|---|---|
| **Qué hace** | Monta un aula nueva desde cero | Propaga un aula ya montada |
| **De dónde saca el contenido** | Un archivo ZIP del proveedor | Un aula máster que ya vive en Canvas |
| **A dónde va** | Un curso nuevo (o uno existente vacío) | Los NRC hijos de esa máster |
| **Cuándo se usa** | Al recibir el material de un aula | Cada periodo, al abrir los NRC |
| **Destinos por corrida** | Uno | Decenas |

### `script_cargue_contenidos.py` — construir el aula

El insumo es un **ZIP** que llega del proveedor de contenidos. El script lo
extrae, normaliza la estructura de carpetas, sube los archivos, detecta el
contenido interactivo, actualiza las páginas y vincula los PDF a sus
actividades. Al terminar hay un aula máster lista.

Se ejecuta **una vez por aula**, cuando el contenido es nuevo. El ZIP se busca
en `AULAS_MASTER_ZIP_DIR`.

### `contents_migration.py` — repartir el aula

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
inventario_aulas_master.py        (¿qué aulas hay y cuáles están bien?)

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

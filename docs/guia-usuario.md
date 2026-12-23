# Guía e inventario de scripts de Canvas

2026-12-23 · Ambientes de Aprendizaje

> Copia en Markdown de la guía preparada para la entrega del proyecto. Para el
> detalle técnico de cada script, ver el [catálogo](automatizacion/catalogo-scripts.md).
> Los Excel de entrada vacíos están en [plantillas](../plantillas/README.md).

## Qué es este proyecto

Son 25 programas (“scripts”) que hacen en Canvas, en minutos, tareas que a mano tomarían horas: crear cursos, matricular, ampliar fechas y sacar informes en Excel. No hace falta saber programar: cada uno hace preguntas en pantalla y usted responde con un número o un dato.

Hay tres clases, y la diferencia importa más que cualquier otra cosa de esta guía:

- **Solo consulta:** lee Canvas y genera un Excel. No puede dañar nada; empiece por estos.
- **Modifica Canvas:** cambia cursos, matrículas o fechas reales de estudiantes y docentes.
- **Modifica archivos:** no toca Canvas, pero cambia archivos de Excel en OneDrive.

### Palabras que va a encontrar

| Palabra | Qué significa |
|---|---|
| ID de curso | El número al final de la dirección del curso: en `poli.instructure.com/courses/103397` es 103397 |
| ID SIS | El código institucional del curso, por ejemplo `DRE-51391-202680-K1-10639` |
| NRC | El último tramo del ID SIS (10639 en el ejemplo). Se repite entre periodos |
| INGRESO | El periodo dentro del ID SIS (202680-K1 en el ejemplo) |
| ID de término | El número con que Canvas identifica un periodo. Está en el archivo `terms_power_bi.csv` |
| PIDM | El código interno del estudiante o docente |
| Aula Máster | El curso modelo del que se copian los demás. Su ID SIS termina en `-000000` |
| Simulación | Modo de ensayo: muestra lo que haría, sin cambiar nada en Canvas |
| Token | La clave personal que permite a los scripts entrar a Canvas en su nombre |

## Antes de empezar

### Reglas de seguridad

1. **Simule siempre primero.** Si el script ofrece simulación, úsela, abra el Excel que genera y solo después ejecute de verdad.
2. **Empiece con un caso pequeño:** un curso o un estudiante antes que un periodo completo.
3. **Use su propio token.** Lo que haga el script queda registrado en Canvas a nombre del dueño del token.
4. **No comparta el archivo `.env`, los Excel de `data/` ni la carpeta `logs/`.** Contienen la clave o datos personales de estudiantes.
5. **Si algo no cuadra, deténgase:** presione `Ctrl + C` y pregunte. Lo que ya se escribió en Canvas no se deshace al detenerlo.

### Instalación (una sola vez, con acompañamiento)

1. Instale **Python 3.13** desde [python.org](https://www.python.org/downloads/) y marque la casilla **Add python.exe to PATH**. No use la versión 3.15: la instalación del proyecto falla.
2. Copie la carpeta del proyecto a su equipo, fuera de OneDrive. Por ejemplo, `C:\canvas-pipeline`.
3. Abra esa carpeta en el Explorador, escriba `powershell` en la barra de dirección y presione Enter.
4. Ejecute estas líneas, una por una:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -e .
Copy-Item .env.example .env
```

5. En Canvas, entre a **Cuenta → Configuración → Nuevo token de acceso** y copie la clave. Canvas la muestra una sola vez.
6. Abra el archivo `.env` con el Bloc de notas, reemplace `tu_token_aqui` por su clave y guarde.

   Si su equipo ya tiene el token en una variable de entorno de Windows llamada `ACCESS_TOKEN`, `Access_Token` o `CANVAS_ACCESS_TOKEN`, también sirve. Si están las dos, se usa la de Windows.
7. Compruebe la conexión. Debe aparecer “Token válido” con su nombre:

```powershell
.venv\Scripts\python.exe -c "from canvas_toolkit import CanvasClient; CanvasClient().validate_token()"
```

### Archivos que deben estar disponibles

| Archivo | Dónde va | Quién lo usa |
|---|---|---|
| `terms_power_bi.csv` (periodos) | `data/00_terms/`, o su ruta en `TERMS_FILE` dentro de `.env` | Casi todos los que piden INGRESO |
| `asignaturas_subgrupos.xlsx` | `data/00_asignaturas/` | Subgrupos y foros |
| `Calendario de actividades - Oferta Académica Virtual.xlsx` | Junto a `01_fechas_actividades.py` | Fechas de actividades |
| `Ampliación de Fechas.xlsx` y `Matriculados_con_Materias.xlsx` | OneDrive institucional; el script los busca solo | Ampliaciones |

El archivo de periodos se actualiza cada vez que se abre un periodo nuevo. Si un INGRESO “no existe”, casi siempre es porque ese archivo está viejo.

Estos archivos **no se descargan con el proyecto desde GitHub**: hay que entregarlos aparte.

## Cómo ejecutar un script

1. Busque el script en el inventario y revise qué necesita.
2. Si pide un archivo, déjelo en la carpeta indicada con el nombre exacto y **ciérrelo en Excel**.

   En la carpeta `plantillas` hay un Excel vacío para cada caso, con instrucciones y ejemplos. **Cópielo y llene la copia**; el original debe quedar vacío.
3. Abra la carpeta del proyecto en el Explorador, escriba `powershell` en la barra de dirección y presione Enter.
4. Escriba `.venv\Scripts\python.exe`, un espacio y la ruta del script. Este ejemplo exporta los usuarios de un curso y es solo consulta:

```powershell
.venv\Scripts\python.exe scripts/03_users/03_course_users/00_export_course_users.py
```

5. Responda las preguntas en pantalla. Si aparece la opción **Simulación**, elíjala primero.
6. Al final, el script muestra la ruta del Excel generado, casi siempre dentro de `data/`. En las simulaciones el nombre suele terminar en `_simulado`.
7. Revise el Excel fila por fila. Si está bien, repita y elija **Ejecución real**.

## Inventario de scripts

Los 25 scripts arrancan correctamente. El estado indica qué tan listo está cada uno para que lo use alguien nuevo:

- **Listo:** se puede usar con los archivos de la sección anterior.
- **Requiere archivo:** funciona, pero hay que preparar primero el Excel que se indica.
- **Con supervisión:** borra información o necesita una preparación cuidadosa. Úselo acompañado la primera vez.

### Los 11 de mayor valor

Definidos por el equipo. Tienen además un ejecutable (`.exe`), que se usa con
doble clic y sin instalar Python: ver [ejecutables](automatizacion/ejecutables.md).

| Script | Para qué sirve | ¿Modifica Canvas? |
|---|---|---|
| `inventario_aulas_master.py` | Inventario y administración de Aulas Máster | Sí, en las opciones que dicen ESCRIBE |
| `06_auditoria_cursos.py` | Revisa los cursos de un periodo | No |
| `script_cargue_contenidos.py` | Monta un Aula Máster desde un ZIP | Sí |
| `03_matricula_por_nrc.py` | Matricula por PIDM o correo y NRC | Sí |
| `00_subgrupos.py` | Crea subgrupos y reparte estudiantes | Sí |
| `02_ampliacion_actividades.py` | Amplía fechas y da intentos extra | Sí |
| `01_fechas_actividades.py` | Pone las fechas de todo un periodo | Sí |
| `01_forums.py` | Revisa y configura foros | Sí |
| `03_informe_actividades.py` | Puntajes y fechas de las actividades | No |
| `nota_actividad.py` | Notas, entregas tardías y sin calificar | No |
| `00_historial_usuario.py` | Historial completo de un estudiante | No |

Las tablas siguientes describen los 25 scripts, con su ruta y lo que necesitan.

### Solo consulta: no cambian nada en Canvas

| Script | Para qué sirve | Qué le pide | Estado |
|---|---|---|---|
| `scripts/03_users/03_course_users/00_export_course_users.py` | Lista en Excel los usuarios de un curso | ID de curso | Listo |
| `scripts/03_users/02_profile/00_user_profile.py` | Muestra los datos de cuenta de una persona | ID de usuario de Canvas | Listo |
| `scripts/03_users/00_history_user/00_historial_usuario.py` | Historial de un estudiante: cursos, notas, entregas y accesos. Los accesos de hace más de un año pueden salir vacíos | PIDM | Listo |
| `scripts/06_notas/nota_actividad.py` | Notas por actividad o por curso, entregas tardías y sin calificar | IDs de curso o de término | Listo |
| `scripts/02_courses/00_auditoria/06_auditoria_cursos.py` | Revisa los cursos de un periodo: actividades, profesores, estudiantes y subgrupos | ID de término | Listo |
| `scripts/04_activities/assignments/03_informe_actividades.py` | Puntajes y fechas de las actividades de uno o varios periodos | Nivel y periodo | Listo |
| `scripts/02_courses/05_content_links/contenido_pages.py` | Busca enlaces e imágenes rotos en las páginas. En periodos grandes tarda mucho | ID de término | Listo |
| `scripts/02_courses/03_aulas_master/agregar_profesores_estudiantes.py` | Agrega profesor, correo y número de estudiantes a un Excel de cursos, en una copia | Un Excel con columna `curso_id` o `url` | Requiere archivo |

### Modifican matrículas y usuarios

| Script | Para qué sirve | Qué necesita | Estado |
|---|---|---|---|
| `scripts/03_users/01_enrollments/03_matricula_por_nrc.py` | Matricula a una persona en uno o varios NRC. Es la opción más sencilla para solicitudes sueltas | PIDM o correo, y NRC. En lote: `matriculas_nrc.xlsx` con `PIDM` o `CORREO`, `NRC` y `ROL` | Listo |
| `scripts/03_users/01_enrollments/00_enrollment.py` | Matricula o retira en lote. El retiro conserva las notas | `matriculaciones.xlsx` con `Matriculación` (1 matricula, 0 retira), `role`, `id_user` y `url_course` | Requiere archivo |
| `scripts/03_users/01_enrollments/00_docentes/01_enrollment_docentes.py` | Matricula o retira docentes en lote | `data_docentes.xlsx`, hoja `Docentes`, con `Matricular` (1 o 0), `PERIODO`, `PARTE PERIODO`, `NRC` y `PIDM`; y `terms.csv` | Requiere archivo |
| `scripts/03_users/01_enrollments/01_paresmen/02_enrollment_paresmen.py` | Reasigna los cursos de un par evaluador. **Borra todas sus matrículas anteriores y no se puede deshacer** | `paresmen.xlsx` con las hojas `users` y `courses` | Con supervisión |
| `scripts/03_users/04_subgrupos/00_subgrupos.py` | Crea SUBGRUPOS, reparte estudiantes e informa los pendientes a coordinadores. **La opción 4 elimina grupos sin vuelta atrás** | Periodo y asignatura, o ID de curso | Con supervisión |

`url_course` recibe solo el número del curso (103397), no la dirección completa. Roles más usados: 3 estudiante, 4 docente, 7 observador.

### Modifican actividades y fechas

| Script | Para qué sirve | Qué necesita | Estado |
|---|---|---|---|
| `scripts/04_activities/assignments/02_ampliacion_actividades.py` | Amplía fechas y da intentos extra. La opción 6 procesa la base de solicitudes; la 8 revierte | PIDM, cédula, ID Banner o cursos, según la opción | Listo |
| `scripts/04_activities/ampliacion_tardios/00_ampliacion_por_sis.py` | Amplía los cuestionarios vencidos de estudiantes de matrícula tardía | `data.xlsx` junto al script, con `ID_SIS` y `PIDM` | Requiere archivo |
| `scripts/04_activities/ampliacion_tardios/01_ampliacion_por_pidm.py` | Amplía los cuestionarios vencidos de una lista de estudiantes cuando no se conoce el curso: lo busca en Canvas | `data_pidm.xlsx` junto al script, con `PIDM` y `PERIODO BANNER` | Requiere archivo |
| `scripts/04_activities/assignments/01_fechas_actividades.py` | Pone las fechas de todas las actividades de un periodo según el calendario institucional | El calendario, junto al script, y el INGRESO | Requiere archivo |
| `scripts/04_activities/discussions/01_forums.py` | Revisa y configura foros: subgrupos, publicación, rúbrica y SpeedGrader | Periodo y asignatura | Listo |

### Crean o modifican cursos

| Script | Para qué sirve | Qué necesita | Estado |
|---|---|---|---|
| `scripts/02_courses/01_pregrado_presencial/00_courses.py` | Crea cursos en lote y les copia el contenido de un curso modelo | `GruposPorFranja.xlsx` junto al script, con `ID SIS`, `NOMBRE_CURSO` y `CURSO CREADO`. No sirve el archivo de Banner con el mismo nombre | Requiere archivo |
| `scripts/02_courses/04_plantilla/00_crear_desde_plantilla.py` | Crea cursos desde una plantilla. La simulación avisa si el ID SIS ya existe | `cursos_plantilla.xlsx` junto al script, con `NOMBRE_CURSO` | Requiere archivo |
| `scripts/02_courses/duplicacion/duplicate_courses.py` | Duplica y **publica** cursos. Si la copia tarda más de 10 minutos, publica sin esperar: revise el curso en Canvas | `cursos.xlsx` junto al script, con `course_id` y `course_name` | Requiere archivo |
| `scripts/02_courses/03_aulas_master/inventario_aulas_master.py` | Inventario y administración de Aulas Máster. Las opciones que cambian Canvas dicen **ESCRIBE** | Nada para los informes | Listo |
| `scripts/02_courses/03_aulas_master/contents_migration.py` | Copia el contenido de un Aula Máster a sus NRC. **Antes de copiar, borra el contenido anterior del NRC** | ID del aula y periodos | Con supervisión |
| `scripts/02_courses/03_aulas_master/script_cargue_contenidos.py` | Monta un Aula Máster desde el ZIP del proveedor. La simulación deja un Excel con cada cambio que haría | El ZIP en Documentos. Antes de cada módulo, llene la hoja `Cargar` de `GM_ESC562.xlsx`: trae los textos y videos de otro módulo, y el script los publicaría en el curso nuevo | Con supervisión |

### Modifican archivos de OneDrive

| Script | Para qué sirve | Qué necesita | Estado |
|---|---|---|---|
| `scripts/local/planes_de_estudio/01_planes_estudio.py` | Reemplaza la hoja `Estructura` en todos los planes de estudio. Guarda respaldo y pide confirmación. Tarda en mostrar la lista | La carpeta `Repositorio - Planes de Estudio` sincronizada | Con supervisión |

### Base de datos local (uso avanzado)

Tres comandos adicionales alimentan los tableros. No cambian Canvas y no los necesita para el trabajo diario: `python -m canvas_warehouse provisioning`, `sistema-evaluacion` y `diccionario-cd2`. El primero descarga datos personales de toda la institución; ese archivo no debe salir del equipo.

## Problemas frecuentes

| Lo que ve | Qué pasa | Qué hacer |
|---|---|---|
| `ModuleNotFoundError` | Se ejecutó con otro Python o falta la instalación | Use `.venv\Scripts\python.exe`; si persiste, repita la instalación |
| `Token inválido` o error 401 | La clave venció o se copió mal | Genere un token nuevo en Canvas y cámbielo en `.env` |
| Error 403 | Su usuario de Canvas no tiene permiso para esa acción | Pida el permiso; no use el token de otra persona |
| `No se encontró el archivo` | El Excel no está en la carpeta o tiene otro nombre | Compare el nombre exacto con el inventario |
| `Permission denied` o “No se pudo escribir el Excel” | El archivo está abierto | Ciérrelo en Excel y repita |
| “El ingreso no existe” | El archivo de periodos está desactualizado | Reemplace `terms_power_bi.csv` por la versión reciente |
| “Datos inválidos” en `00_enrollment.py` | Hay texto donde va un número | Use 1 o 0, el número del rol y solo el número del curso |
| Parece congelado | Los periodos grandes tardan | Espere; para cancelar, `Ctrl + C` |
| Aviso de “matrículas de Operador” pendientes | Una corrida se cortó y dejó una matrícula temporal | Use la opción **Limpiar matrículas de Operador pendientes** del mismo script |

Para pedir ayuda, envíe el nombre del script, la opción elegida y una captura del mensaje. Revise que la captura no muestre el token ni datos de estudiantes.

## Plan de entrega

El código está en GitHub y listo para entregarse. Falta confirmar la desactivación de la cuenta de Canvas de Carlos, entregar los archivos de datos y resolver los accesos.

### 1. Antes de entregar

- [ ] Confirmar que la cuenta de Canvas de Carlos quedó desactivada tras su salida
- [x] Publicar los cambios en la rama main de GitHub
- [x] Ubicar `inventario_aulas_master.py` y `agregar_profesores_estudiantes.py` en `03_aulas_master`
- [x] Guardar en git los cambios pendientes, incluido `canvas_toolkit/docencia.py`
- [x] Recuperar del historial `templates_aulasmaster.xlsx` y `GM_ESC562.xlsx`
- [x] Agregar simulación y confirmación a `duplicate_courses.py` y `00_crear_desde_plantilla.py`
- [x] Retirar `01_questions.py`
- [x] Preparar plantillas vacías de los Excel de entrada
- [ ] Actualizar `terms_power_bi.csv` y definir quién lo mantiene

### 2. Accesos de cada compañero

- [ ] Usuario de Canvas con los permisos que exigen los scripts que va a usar
- [ ] Token propio con fecha de vencimiento
- [ ] Carpetas de OneDrive sincronizadas
- [ ] Cuenta de GitHub con acceso al repositorio, que es privado
- [ ] Archivos `terms_power_bi.csv`, `asignaturas_subgrupos.xlsx` y, si va a matricular docentes en lote, `terms.csv`. No están en GitHub
- [ ] Copia limpia del proyecto, sin `.env`, `data/` con informes ni `logs/`

### 3. Acompañamiento

- [ ] Instalar en cada equipo y comprobar la conexión
- [ ] Practicar con los scripts de solo consulta
- [ ] Hacer una simulación y una ejecución real pequeña de cada proceso habitual
- [ ] Acordar a quién acudir cuando algo falle y quién hará los cambios al código

### Qué se probó el 23 de diciembre de 2026

Las pruebas se hicieron sin escribir en Canvas. **La ejecución real de los scripts que modifican no se probó.**

- **Consulta completa con datos reales:** exportar usuarios, notas, auditoría, informe de actividades, enlaces, profesores, inventario de aulas y estado de subgrupos.
- **Simulación completa:** creación de cursos, creación desde plantilla, duplicación, matrícula en lote y fechas de actividades.
- **Carga de contenidos:** recorrido completo con un ZIP de ejemplo y un Canvas simulado. Falta probarla con un ZIP real en un curso de ensayo.
- **Solo arranque y menús:** los demás, incluidos historial, ampliaciones, foros, matrícula por NRC y migración de contenidos.
- **Pruebas automáticas:** pasan todas, también en una instalación limpia con Python 3.13 y 3.14.

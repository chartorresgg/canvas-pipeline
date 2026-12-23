# Guía para usar los programas de Canvas

Ambientes de Aprendizaje · Actualizada el 23 de diciembre de 2026

Estos programas hacen en minutos tareas de Canvas que a mano toman horas:
matricular, ampliar fechas, crear subgrupos o sacar informes en Excel.

**No necesitas saber programar.** Abres un programa con doble clic, respondes
preguntas con un número o un dato, y al final revisas un Excel.

## Lo más importante

1. **Elige siempre Simulación primero.** Te muestra qué pasaría, sin cambiar nada.
2. **Abre el Excel de la simulación y revísalo** antes de hacerlo de verdad.
3. **Empieza con un caso pequeño:** un curso o un estudiante, no un periodo completo.
4. **Si algo no cuadra, detente.** Cierra la ventana y pregunta. Lo que ya se
   cambió en Canvas no se deshace al cerrarla.
5. **No compartas tu token ni los Excel de resultados.** Tienen tu clave o datos
   de estudiantes.

## ¿Qué programa necesito?

| Quiero… | Programa | ¿Cambia Canvas? |
|---|---|---|
| Ver las notas de un curso o un periodo | [nota_actividad](#nota_actividad) | No |
| Revisar si los cursos de un periodo están bien montados | [auditoria_cursos](#auditoria_cursos) | No |
| Ver puntajes y fechas de las actividades | [informe_actividades](#informe_actividades) | No |
| Saber qué ha hecho un estudiante en Canvas | [historial_usuario](#historial_usuario) | No |
| Matricular a una o varias personas | [matricula_por_nrc](#matricula_por_nrc) | **Sí** |
| Dar más plazo o más intentos a un estudiante | [ampliacion_actividades](#ampliacion_actividades) | **Sí** |
| Crear subgrupos y repartir estudiantes | [subgrupos](#subgrupos) | **Sí** |
| Revisar o configurar foros | [forums](#forums) | **Sí** |
| Poner las fechas de todo un periodo | [fechas_actividades](#fechas_actividades) | **Sí** |
| Consultar o administrar Aulas Máster | [inventario_aulas_master](#inventario_aulas_master) | **Sí**, en las opciones que dicen ESCRIBE |
| Montar un Aula Máster desde un ZIP | [script_cargue_contenidos](#script_cargue_contenidos) | **Sí** |

Empieza por los que no cambian Canvas: con ellos no puedes dañar nada.

## Prepara tu equipo (una sola vez)

### 1. Copia los programas

1. En SharePoint, entra a **18 - Automatización de Procesos → Automatización
   Canvas - Entrega** y descarga `scripts_ejecutables_canvas.zip`.
2. Haz clic derecho en el ZIP → **Propiedades**. Si aparece la casilla
   **Desbloquear**, márcala y acepta.
3. Haz clic derecho en el ZIP → **Extraer todo**. Elige una carpeta de tu equipo
   que **no** esté en OneDrive, por ejemplo `C:\Canvas`.

No abras los programas desde dentro del ZIP: no encontrarían sus archivos.

### 2. Crea tu token

El token es una clave personal que deja a los programas entrar a Canvas en tu
nombre. Todo lo que hagan queda registrado como hecho por ti.

1. En Canvas, entra a **Cuenta → Configuraciones**.
2. Haz clic en **Nuevo token de acceso**, escribe para qué es y pon una fecha de
   vencimiento.
3. Copia la clave. **Canvas la muestra una sola vez.**

### 3. Guarda tu token

1. En la carpeta `Ejecutables Canvas`, abre `Configurar.bat`. Se abre el Bloc de
   notas.
2. Borra `tu_token_aqui` y pega tu clave en ese mismo lugar. No dejes espacios
   ni cambies las otras líneas.
3. Guarda y cierra.

Esa clave sirve para los 11 programas. Cuando venza, crea otra y repite este paso.

### 4. Conecta la lista de periodos

Varios programas leen los periodos de un archivo compartido,
`terms_power_bi.csv`. Para que lo encuentren:

1. En SharePoint, abre **Ambientes de Aprendizaje BI**.
2. Haz clic en **Agregar acceso directo a OneDrive**.
3. Comprueba en el Explorador que existe
   `OneDrive - Politécnico Grancolombiano\Ambientes de Aprendizaje BI\Canvas Data`.

Si la carpeta te aparece con otro nombre, abre `Configurar.bat` y corrige la
línea que empieza por `TERMS_FILE`.

## Cómo usar cualquier programa

1. **Prepara el Excel**, si el programa lo pide. Está vacío en su carpeta, con
   instrucciones adentro. No cambies el nombre del archivo ni de las columnas.
   Guárdalo y **ciérralo**.
2. **Abre el programa** con doble clic. Tarda unos segundos en responder.
3. **Elige Simulación**, si te lo pregunta, y responde las demás preguntas.
   Escribe tu respuesta y presiona Enter.
4. **Revisa el Excel.** Queda en la carpeta `data`, junto al programa. En las
   simulaciones, el nombre suele terminar en `_simulado`.
5. **Si todo está bien, cierra y abre otra vez el programa.** Repite los mismos
   pasos y elige **Ejecución real**.
6. **Comprueba en Canvas** uno o dos casos.

Cuando una pregunta termina en `(s/n)`, escribe `s` para sí o `n` para no.

## Tu primera práctica

Haz este ejercicio con un curso que conozcas. Es solo de consulta.

1. Abre el curso en Canvas y mira la dirección. En
   `poli.instructure.com/courses/103397`, el ID del curso es **103397**.
2. Abre `nota_actividad.exe`.
3. Escribe `2` (cursos específicos) y luego `a` (por ID de curso).
4. Escribe el ID del curso.
5. Escribe `3` (generar informe), luego `b` (nota por curso) y `s` para continuar.
6. Abre el Excel que quedó en `nota_actividad\data` y compara un par de notas con
   Canvas.
7. Escribe `6` para salir.

Si las notas coinciden, tu equipo quedó bien configurado.

## Palabras que vas a encontrar

| Palabra | Qué es | Ejemplo |
|---|---|---|
| **ID de curso** | El número al final de la dirección del curso | `103397` |
| **ID SIS** | El código institucional del curso | `DRE-51391-202680-K1-10639` |
| **NRC** | El último tramo del ID SIS. Se repite entre periodos | `10639` |
| **INGRESO** | El periodo, dentro del ID SIS | `202680-K1` |
| **ID de término** | El número con que Canvas identifica un periodo. Está en `terms_power_bi.csv` | `1163` |
| **PIDM** | El código interno de un estudiante o docente | `100012345` |
| **Aula Máster** | El curso modelo del que se copian los demás. Su ID SIS termina en `-000000` | `TIC-52650-000000` |
| **Simulación** | Un ensayo: muestra lo que haría, sin cambiar Canvas | |
| **Operador** | Un usuario que algunos programas matriculan por un momento para poder trabajar, y luego retiran | |

**No los confundas:** el ID de curso, el NRC, el ID de término y el PIDM son
números distintos. Antes de escribir, mira cuál te está pidiendo el programa.

## Los programas, uno por uno

### Solo consultan

#### nota_actividad

Saca en Excel las notas por actividad o por curso, las entregas tardías y lo que
falta por calificar.

- **Ten a mano:** los ID de curso, o el ID de término para un periodo completo.
- **Pasos:** elige primero los cursos (opción 1 o 2) y después genera el informe
  (opción 3).
- **Ten en cuenta:** un periodo completo puede tardar varios minutos.

#### auditoria_cursos

Revisa los cursos de un periodo: actividades, porcentajes, profesores,
estudiantes y subgrupos.

- **Ten a mano:** el ID de término.
- **Pasos:** escribe el ID de término. Elige el informe por **curso** (opción 1) o
  por **actividad** (opción 2). Luego decide si son todos los cursos o solo algunos.

#### informe_actividades

Muestra los puntajes y las fechas de las actividades de uno o varios periodos.

- **Ten a mano:** el nivel (pregrado o posgrado) y el INGRESO.
- **Pasos:** elige el periodo. La opción 1 da los porcentajes; la 2, las fechas.

#### historial_usuario

Muestra los cursos, notas, entregas y accesos de un estudiante. Sirve para
responder reclamos.

- **Ten a mano:** el PIDM del estudiante.
- **Pasos:** escribe el PIDM, elige qué cursos ver y el rango de fechas.
- **Ten en cuenta:** los accesos de hace más de un año pueden salir vacíos.

### Cambian Canvas: simula primero

#### matricula_por_nrc

Matricula a una o varias personas en uno o varios cursos.

- **Ten a mano:** el PIDM o correo de la persona, y el NRC.
- **Para una persona:** opción 1. Escribe el PIDM o correo, el NRC y elige el rol.
- **Para muchas:** llena `matriculas_nrc.xlsx`, usa la opción 2 y presiona Enter
  cuando pregunte por el archivo.
- **Ten en cuenta:** un NRC se repite entre periodos. Si salen varios cursos,
  confirma que eliges el del periodo correcto.

#### ampliacion_actividades

Da más plazo o intentos adicionales.

- **Ten a mano:** el PIDM, la cédula o el ID Banner del estudiante.

| Opción | Para qué sirve |
|---|---|
| 4 | Un solo estudiante. **Es la mejor para empezar** |
| 5 | Estudiantes que se matricularon tarde. Llena antes `estudiantes_tardíos.xlsx` |
| 6 | Las solicitudes de la Gerencia de Operaciones. Lee el Excel de solicitudes desde tu OneDrive |
| 7 | Ver cómo están las fechas |
| 8 | Quitar una ampliación |
| 1, 2 y 3 | Ampliaciones para muchos cursos. Úsalas acompañado |

#### subgrupos

Crea los SUBGRUPOS de un curso, reparte a los estudiantes y saca la lista de
pendientes para los coordinadores.

- **Ten a mano:** el periodo y la asignatura, o el ID del curso.
- **Las más usadas:** 1 crea los subgrupos y reparte; 2 reparte solo a los nuevos;
  5 muestra el estado actual; 6 saca los pendientes.
- **Cuidado: la opción 4 elimina grupos y no se puede deshacer.**

#### forums

Revisa los foros y los configura: subgrupos, publicación, rúbrica y SpeedGrader.

- **Ten a mano:** el periodo y la asignatura.
- **Pasos:** usa primero la opción 1, que lee cómo están los foros, y la 4, que
  saca el informe. Después aplica el cambio que necesites.

#### fechas_actividades

Pone las fechas de todas las actividades de un periodo, según el calendario
institucional.

- **Ten listo:** el Excel `Calendario de actividades - Oferta Académica Virtual`
  y `recesos_academicos.csv`, **actualizados**, en la carpeta del programa.
- **Pasos:** elige el periodo. Después elige **Solo los cursos nuevos** y
  **Simular**. Para hacerlo de verdad, la opción se llama **Aplicar**.
- **Cuidado: un error aquí afecta a todos los cursos del periodo.** Revisa el
  Excel con otra persona antes de aplicar.
- **Guarda los archivos que genera.** Incluyen las fechas anteriores.

#### inventario_aulas_master

Saca informes de las Aulas Máster y permite administrarlas.

- **Para consultar:** entra a **Catálogo de aulas**. No necesitas preparar nada.
- **Para cambiar algo:** las opciones que lo hacen dicen **ESCRIBE**.
- **Para duplicar aulas:** llena antes `duplicar_master.xlsx`.
- **Ten en cuenta:** la primera consulta tarda, porque descarga todas las aulas.

#### script_cargue_contenidos

Monta un Aula Máster a partir del ZIP que entrega el proveedor.

- **Antes de cada módulo:** abre `GM_ESC562.xlsx` y llena la hoja `Cargar` con los
  textos y videos **de ese módulo**. Si no la cambias, el curso queda con los de otro.
- **El ZIP:** déjalo en tu carpeta Documentos.
- **Pasos:** al abrir, lee el texto que aparece en pantalla y confirma que es tu
  módulo. Elige Simulación, escribe el nombre del ZIP **sin** `.zip` y decide si
  el curso es nuevo o ya existe.
- **Hazlo acompañado las primeras veces**, con un curso de prueba.

## Si algo sale mal

| Lo que ves | Qué hacer |
|---|---|
| Windows dice que **protegió su PC** | Si el programa viene de la carpeta oficial, haz clic en **Más información → Ejecutar de todas formas**. Si no te deja, pide autorización a TI |
| **Token inválido** o error 401 | Crea otro token y guárdalo con `Configurar.bat` |
| Cambiaste el token y sigue fallando | Tu Windows puede tener guardado un token anterior. Pide que revisen la variable `ACCESS_TOKEN` del equipo |
| Error 403 | Tu usuario no tiene permiso para eso. Pídelo; no uses el token de otra persona |
| **No se encontró el archivo** | Revisa que el Excel esté en la carpeta del programa y tenga el nombre exacto |
| **Permission denied** o no puede escribir el Excel | Cierra el archivo en Excel e intenta otra vez |
| **El ingreso no existe** | La lista de periodos está desactualizada, o no hiciste el [paso 4](#4-conecta-la-lista-de-periodos) |
| Parece congelado | Los periodos grandes tardan. Espera unos minutos. Para cancelar, presiona `Ctrl + C` |
| Avisa que hay **matrículas de Operador** pendientes | Un proceso se cortó. En `subgrupos` usa la opción 10; en `forums`, la 9 |

**Para pedir ayuda, envía:** el nombre del programa, la primera línea que muestra
(tiene la versión), la opción que elegiste y una foto del mensaje. Revisa que no se
vea tu token ni datos de estudiantes.

## Otros 14 programas

Se usan menos y no tienen doble clic: hay que instalar Python. Si los necesitas,
pide a quien mantiene el proyecto que te ayude con la
[instalación](getting-started.md).

Para abrirlos: entra a la carpeta del proyecto, escribe `powershell` en la barra
de dirección, presiona Enter y escribe `.venv\Scripts\python.exe`, un espacio y la
ruta del programa. Por ejemplo:

```powershell
.venv\Scripts\python.exe scripts/03_users/03_course_users/00_export_course_users.py
```

Los Excel vacíos están en [plantillas](../plantillas/README.md). Copia el que
necesites y llena la copia.

**Solo consultan**

| Programa | Para qué sirve | Qué necesita |
|---|---|---|
| `scripts/03_users/03_course_users/00_export_course_users.py` | Lista los usuarios de un curso | ID de curso |
| `scripts/03_users/02_profile/00_user_profile.py` | Muestra los datos de una persona | ID de usuario de Canvas |
| `scripts/02_courses/05_content_links/contenido_pages.py` | Busca enlaces e imágenes rotos. Tarda mucho | ID de término |
| `scripts/02_courses/03_aulas_master/agregar_profesores_estudiantes.py` | Agrega profesor, correo y número de estudiantes a un Excel de cursos | Un Excel con la columna `curso_id` o `url` |

**Cambian Canvas**

| Programa | Para qué sirve | Qué necesita |
|---|---|---|
| `scripts/03_users/01_enrollments/00_enrollment.py` | Matricula o retira a muchas personas | `matriculaciones.xlsx` |
| `scripts/03_users/01_enrollments/00_docentes/01_enrollment_docentes.py` | Matricula o retira docentes | `data_docentes.xlsx` y `terms.csv` |
| `scripts/03_users/01_enrollments/01_paresmen/02_enrollment_paresmen.py` | Reasigna los cursos de un par evaluador. **Borra sus matrículas anteriores y no se puede deshacer** | `paresmen.xlsx` |
| `scripts/04_activities/ampliacion_tardios/00_ampliacion_por_sis.py` | Amplía cuestionarios vencidos cuando conoces el curso | `data.xlsx` |
| `scripts/04_activities/ampliacion_tardios/01_ampliacion_por_pidm.py` | Lo mismo, cuando no conoces el curso | `data_pidm.xlsx` |
| `scripts/02_courses/01_pregrado_presencial/00_courses.py` | Crea cursos y les copia el contenido de un modelo | `GruposPorFranja.xlsx` |
| `scripts/02_courses/04_plantilla/00_crear_desde_plantilla.py` | Crea cursos desde una plantilla | `cursos_plantilla.xlsx` |
| `scripts/02_courses/duplicacion/duplicate_courses.py` | Duplica y **publica** cursos. Revisa después que hayan quedado completos | `cursos.xlsx` |
| `scripts/02_courses/03_aulas_master/contents_migration.py` | Copia un Aula Máster a sus cursos. **Antes borra el contenido que tenían** | ID del aula y periodos |

**Cambia archivos de OneDrive, no Canvas**

| Programa | Para qué sirve | Qué necesita |
|---|---|---|
| `scripts/local/planes_de_estudio/01_planes_estudio.py` | Reemplaza la hoja `Estructura` en todos los planes de estudio. Guarda respaldo | La carpeta de planes de estudio en tu OneDrive |

## Para quien mantiene el proyecto

- Tareas de cada periodo y pendientes de la entrega: [entrega](entrega.md).
- Corregir un programa y volver a crear su `.exe`:
  [ejecutables](automatizacion/ejecutables.md).
- Detalle técnico de cada programa:
  [catálogo](automatizacion/catalogo-scripts.md).

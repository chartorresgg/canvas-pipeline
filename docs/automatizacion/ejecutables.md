# Ejecutables (.exe) para los scripts de mayor valor

**Estado: construidos y probados el 23 de diciembre de 2026 en un solo equipo.
Falta comprobar que abren en el equipo de un compañero.**

Un `.exe` permite usar un script con doble clic, sin instalar Python ni el
proyecto. No reemplaza al token ni a los Excel de entrada: cada persona sigue
usando los suyos.

## Cómo se construyen

Desde la raíz del proyecto, en Windows:

```powershell
.venv\Scripts\python.exe -m pip install pyinstaller      # una sola vez
.venv\Scripts\python.exe ejecutables/construir.py        # todos, unos 3 minutos
.venv\Scripts\python.exe ejecutables/construir.py forums # solo uno
```

Quedan en `ejecutables/Ejecutables Canvas/`. Volver a construir reemplaza el
`.exe` y su `LEEME.txt`, pero no los Excel de entrada, que pueden estar llenos.
Para agregar otro script, se añade a la lista `EJECUTABLES` de `construir.py`.

## Cómo publicar una versión nueva

1. Corre las pruebas y construye el `.exe` del script que cambió.
2. Ábrelo y haz una consulta o una simulación.
3. Comprueba que la carpeta no tenga `.env` ni informes en `data/`.
4. Comprime `Ejecutables Canvas` y reemplaza `scripts_ejecutables_canvas.zip` en
   SharePoint.
5. Avisa al equipo: quien ya tenía el `.exe` debe cambiarlo por el nuevo. Conserva
   su `.env` y sus Excel.

## Cómo se usan

La explicación completa para el equipo está en la [guía de usuario](../guia-usuario.md).

1. Copiar la carpeta `Ejecutables Canvas` al equipo, fuera de OneDrive.
2. Abrir `Configurar.bat`, reemplazar `tu_token_aqui` por el token propio y
   guardar. Se hace una sola vez y sirve para todos.
3. Entrar a la carpeta del script y abrir el `.exe` con doble clic.

Si el equipo no permite archivos `.bat`, basta copiar `env.ejemplo.txt` con el
nombre `.env` y editarlo.

## Qué se comprobó

Se ejecutaron con datos reales, sin Python disponible y a través de un filtro
que bloqueaba toda escritura en Canvas.

| Comprobación | Resultado |
|---|---|
| Arrancan, leen el `.env` compartido y llegan a su menú | Los 11 |
| Recorrido completo | `nota_actividad` (informe real) y `script_cargue_contenidos` (simulación) |
| Tamaño | Unos 35 MB cada uno, 371 MB en total |
| Tiempo de apertura | Unos 6 segundos |
| Intentos de escribir en Canvas durante la prueba | Ninguno |
| Antivirus de Windows en el equipo de prueba | Microsoft Defender no encontró amenazas |

**No se probó:** ninguna escritura real desde un `.exe`, ni su ejecución en otro
equipo o con las políticas de seguridad de la institución.

## Estructura

```
Ejecutables Canvas/                 en cada equipo, fuera de OneDrive
├── Configurar.bat                  crea el .env y lo abre para poner el token
├── env.ejemplo.txt
├── .env                            token de esa persona: uno para todos
├── matricula_por_nrc/
│   ├── matricula_por_nrc.exe
│   ├── matriculas_nrc.xlsx         archivo de entrada
│   ├── LEEME.txt
│   └── data/                       informes que genera
└── ...                             una carpeta por script
```

El `.env` va una sola vez, en la carpeta principal. Con una copia por carpeta
habría que cambiar el token en 11 sitios cada vez que venza. Allí mismo se
define `TERMS_FILE`, para que todos lean el `terms_power_bi.csv` de SharePoint
y no 11 copias que se desactualizan por separado.

## Qué lleva cada carpeta

"Periodos" es `terms_power_bi.csv`, compartido mediante `TERMS_FILE`.

| Script | Archivos junto al `.exe` | Además necesita |
|---|---|---|
| `inventario_aulas_master.py` | `duplicar_master.xlsx`, solo para duplicar aulas. `diseno_instruccional_aulas_master.xlsx` va en `data/` | Periodos |
| `06_auditoria_cursos.py` | Ninguno | — |
| `script_cargue_contenidos.py` | `templates_aulasmaster.xlsx`, `GM_ESC562.xlsx` y `course_front.html` | El ZIP, en Documentos |
| `03_matricula_por_nrc.py` | `matriculas_nrc.xlsx`, solo para matrícula en lote | Periodos |
| `00_subgrupos.py` | `asignaturas_subgrupos.xlsx`, en `data/00_asignaturas/` | Periodos |
| `02_ampliacion_actividades.py` | `estudiantes_tardíos.xlsx`, solo para tardíos | `Ampliación de Fechas.xlsx` y `Matriculados_con_Materias.xlsx`, que busca en OneDrive |
| `01_fechas_actividades.py` | `Calendario de actividades - Oferta Académica Virtual.xlsx` y `recesos_academicos.csv` | Periodos |
| `01_forums.py` | `asignaturas_subgrupos.xlsx`, en `data/00_asignaturas/` | Periodos |
| `03_informe_actividades.py` | Ninguno | Periodos |
| `nota_actividad.py` | Ninguno | — |
| `00_historial_usuario.py` | Ninguno | Periodos |

## Cómo funciona por dentro

- **Rutas.** Dentro de un `.exe`, la carpeta del código es temporal y se borra al
  cerrar. Por eso los scripts usan `carpeta_script()`, `find_project_root()` y
  `get_output_dir()`, que en un `.exe` devuelven la carpeta del ejecutable. Una
  prueba falla si algún script de la lista vuelve a usar `__file__` directamente.
- **Token.** `canvas_toolkit/config.py` busca el `.env` junto al `.exe` y luego en
  la carpeta de arriba. Una variable de Windows con el token gana sobre ambos.
- **Ventana.** Espera un ENTER antes de cerrarse, para poder leer los errores.
- **Versión.** Cada `.exe` muestra al abrir su fecha y el commit de Git.

## Riesgos y cómo manejarlos

| Riesgo | Qué hacer |
|---|---|
| El `.exe` no está firmado: Windows o la política institucional pueden advertir o bloquearlo | Probar **uno** en el equipo de un compañero antes de repartir los 11. Si se bloquea, pedir autorización a TI |
| Versiones viejas: corregir un script no actualiza los `.exe` ya repartidos | Comparar la versión que muestran al abrir, tener una sola carpeta oficial en SharePoint y reemplazar ahí |
| Un token escrito en la carpeta que se comparte | La carpeta de SharePoint nunca lleva `.env`; cada persona crea el suyo en su equipo |
| Datos de estudiantes en `data/` | Copiar la carpeta al equipo y ejecutar allí, no desde SharePoint |
| El doble clic hace parecer inofensivo un script que modifica Canvas | Todos los que modifican preguntan simulación o ejecución real, y piden confirmación |

Los `.exe` no se suben a Git: son pesados y se pueden volver a generar. En Git
queda el código y el comando de construcción; en SharePoint, los ejecutables.

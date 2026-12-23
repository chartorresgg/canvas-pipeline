# Ejecutables (.exe) para los scripts de mayor valor

**Estado: viable, comprobado con un prototipo el 23 de diciembre de 2026. Los
ejecutables definitivos todavía no se han creado.**

Un `.exe` permite usar un script con doble clic, sin instalar Python ni el
proyecto. No reemplaza al token ni a los Excel de entrada: cada persona sigue
usando los suyos.

## Qué se comprobó

Se construyeron los 11 con PyInstaller, en una copia temporal del proyecto, y se
ejecutaron con datos reales a través de un filtro que bloqueaba toda escritura.

| Comprobación | Resultado |
|---|---|
| Se construyen | Los 11 |
| Arrancan, leen el token y llegan a su menú | Los 11 |
| Terminan una consulta y generan el Excel | Los 2 que se probaron: `nota_actividad` e `inventario_aulas_master` |
| Tamaño | 33 MB cada uno, unos 370 MB en total |
| Tiempo de apertura | Unos 5 segundos |
| Intentos de escribir en Canvas durante la prueba | Ninguno |
| Antivirus de Windows en el equipo de prueba | Microsoft Defender no encontró amenazas |

**No se probó:** ninguna escritura real desde un `.exe`, ni su ejecución en un
equipo sin Python o con las políticas de seguridad de la institución.

## Estructura propuesta

```
Ejecutables/                        en cada equipo, fuera de OneDrive
├── .env                            token de esa persona: uno para todos
├── 03_matricula_por_nrc/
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

## Cambios que necesita el código

1. **Rutas.** Los scripts ubican sus archivos según la carpeta del código, y
   dentro de un `.exe` esa carpeta es temporal: se borra al cerrar. Hay que
   usar la carpeta del `.exe`. Afecta a `canvas_toolkit/io_utils.py` y a 9 de
   los 11 scripts, en una a cinco líneas cada uno.
2. **Token compartido.** `canvas_toolkit/config.py` ya busca el `.env` junto al
   `.exe`; falta que busque también en la carpeta principal.
3. **Ventana.** Debe esperar un ENTER antes de cerrarse; si no, un error
   desaparece sin que se alcance a leer.
4. **Construcción.** Un solo comando que genere los 11 y arme las carpetas, para
   que cualquiera pueda repetirlo después de un cambio.

## Riesgos y cómo manejarlos

| Riesgo | Qué hacer |
|---|---|
| El `.exe` no está firmado: Windows o la política institucional pueden advertir o bloquearlo | Probar **uno** en el equipo de un compañero antes de repartir los 11. Si se bloquea, pedir autorización a TI |
| Versiones viejas: corregir un script no actualiza los `.exe` ya repartidos | Mostrar la versión al abrir, tener una sola carpeta oficial en SharePoint y reemplazar ahí |
| Un token escrito en la carpeta que se comparte | La carpeta de SharePoint nunca lleva `.env`; cada persona crea el suyo en su equipo |
| Datos de estudiantes en `data/` | Copiar la carpeta al equipo y ejecutar allí, no desde SharePoint |
| El doble clic hace parecer inofensivo un script que modifica Canvas | Se mantienen la simulación y la confirmación. `script_cargue_contenidos.py` **no tiene simulación**: conviene agregarla antes de repartirlo |

Los `.exe` no se suben a Git: son pesados y se pueden volver a generar. En Git
queda el código y el comando de construcción; en SharePoint, los ejecutables.

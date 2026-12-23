# Entrega y mantenimiento del proyecto

Para quien queda a cargo. Actualizado el 23 de diciembre de 2026.

## Dónde está todo

| Qué | Dónde |
|---|---|
| Los 11 programas con doble clic | SharePoint, `18 - Automatización de Procesos / Automatización Canvas - Entrega`, `scripts_ejecutables_canvas.zip` |
| Copia del código | La misma carpeta, `scripts_código_canvas.zip` |
| Código oficial, con su historial | GitHub, repositorio privado, rama `main` |
| Guía de uso | [guia-usuario.md](guia-usuario.md) |

Si el código cambia, el oficial es el de GitHub. El ZIP es solo una copia.

## Qué hay que mantener al día

| Archivo | Cuándo | Qué pasa si no se actualiza |
|---|---|---|
| `terms_power_bi.csv`, en `Ambientes de Aprendizaje BI / Canvas Data` | Al abrir un periodo | Los programas dicen que "el ingreso no existe" |
| `Calendario de actividades - Oferta Académica Virtual.xlsx` y `recesos_academicos.csv` | Antes de poner fechas | Se ponen fechas equivocadas en todo un periodo |
| `asignaturas_subgrupos.xlsx` | Cuando cambian las asignaturas | Faltan asignaturas en subgrupos y foros |
| Hoja `Cargar` de `GM_ESC562.xlsx` | Antes de cada módulo | El curso queda con textos y videos de otro módulo |
| Token de cada persona | Cuando venza | Error 401 |

El calendario y las asignaturas están **copiados** dentro de la carpeta de cada
programa: hay que reemplazarlos en cada equipo.

## Cómo corregir un programa con ayuda de IA

1. Instala el proyecto con la [guía de instalación](getting-started.md).
2. Abre la carpeta con la herramienta de IA. El archivo [CLAUDE.md](../CLAUDE.md)
   le explica las reglas del proyecto.
3. Describe el problema con el mensaje de error y los pasos. No pegues el token ni
   datos de estudiantes.
4. Pide que corra todas las pruebas y haz tú una simulación.
5. Vuelve a crear el `.exe` como indica [ejecutables](automatizacion/ejecutables.md)
   y reemplázalo en SharePoint. Los que ya se repartieron **no** se actualizan solos.

## Pendientes de la entrega

- [x] Código y documentación en GitHub
- [x] Programas, código y guía en SharePoint
- [ ] Probar `nota_actividad` en el equipo de cada compañero
- [ ] Dar acceso al repositorio de GitHub, o transferirlo
- [ ] Definir quién actualiza `terms_power_bi.csv` y el calendario
- [ ] Definir quién corrige los programas y a quién se pide ayuda
- [ ] Entregar `terms.csv`, si van a matricular docentes en lote. No está en GitHub
- [ ] Pasar a SharePoint lo que el equipo necesite del OneDrive personal de Carlos
- [ ] Confirmar que la cuenta de Canvas de Carlos quedó desactivada. Un token
      antiguo sigue en el historial de Git y funciona hasta entonces

## Qué se probó y qué falta

Las pruebas del 23 de diciembre de 2026 se hicieron **sin escribir en Canvas**.

| Qué | Resultado |
|---|---|
| Los 11 `.exe` abren, leen el token y llegan a su menú | Sí, en un solo equipo |
| Recorrido completo como `.exe` | `nota_actividad`, y el cargue de contenidos en simulación con un ZIP de ejemplo |
| Pruebas automáticas del código | Pasan todas |

**No se ha probado:** un cambio real en Canvas desde un `.exe`, `Configurar.bat`, el
cargue con un ZIP real ni el uso en otro equipo. La primera vez que hagas un cambio
real, usa un solo curso o estudiante y revísalo en Canvas.

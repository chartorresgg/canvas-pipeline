# Documentación

Toda la documentación del proyecto vive aquí, en Markdown y versionada con el
código (*docs-as-code*). Los diagramas se escriben en Mermaid para que GitHub
los dibuje y queden en el historial como cualquier otro cambio.

## Qué leer según lo que necesitas

| Necesito… | Documento |
|---|---|
| Usar los scripts sin ser programador | [guia-usuario.md](guia-usuario.md) |
| Recibir el proyecto o hacerle mantenimiento | [entrega.md](entrega.md) |
| Crear o repartir los `.exe` | [automatizacion/ejecutables.md](automatizacion/ejecutables.md) |
| Preparar el entorno y ejecutar algo | [getting-started.md](getting-started.md) |
| Entender el proyecto completo en una lectura | [arquitectura/ficha-tecnica.md](arquitectura/ficha-tecnica.md) |
| Saber qué script hace qué | [automatizacion/catalogo-scripts.md](automatizacion/catalogo-scripts.md) |
| Escribir o modificar un script | [automatizacion/README.md](automatizacion/README.md) |
| Operar el warehouse | [warehouse/guia-operacion.md](warehouse/guia-operacion.md) |
| Contribuir: ramas, commits, convenciones y cómo reorganizar el repo | [contribuir.md](contribuir.md) |

## Estructura

```
docs/
├── README.md               Este índice
├── guia-usuario.md         Guía paso a paso para quienes usan los programas
├── entrega.md              Qué mantener al día y qué falta por entregar
├── getting-started.md      Entorno local (sirve para todo el proyecto)
├── contribuir.md           Convenciones de git, commits y ramas
├── arquitectura/           El proyecto como sistema
├── automatizacion/         Los scripts operativos
├── warehouse/              El pipeline de datos y su modelo
├── referencia-canvas/      Conocimiento de Canvas que usan scripts y warehouse
└── historico/              Registros de su momento: no se editan
```

### `arquitectura/`

| Documento | Contenido |
|---|---|
| [ficha-tecnica.md](arquitectura/ficha-tecnica.md) | Arquitectura, stack y justificación de cada decisión. Autocontenida, para lectores externos |
| [vision-y-arquitectura-objetivo.md](arquitectura/vision-y-arquitectura-objetivo.md) | Qué tipo de proyecto es, cómo se justifica, stack objetivo y hoja de ruta |
| [preguntas-y-decisiones.md](arquitectura/preguntas-y-decisiones.md) | Decisiones abiertas: distribución, dependencia de Canvas, riesgos |
| [canvas-toolkit.md](arquitectura/canvas-toolkit.md) | La librería central: cliente HTTP, configuración, logging, utilidades |

### `automatizacion/`

| Documento | Contenido |
|---|---|
| [README.md](automatizacion/README.md) | Organización por dominio, estándar de script v3 y dónde se documenta cada cosa |
| [catalogo-scripts.md](automatizacion/catalogo-scripts.md) | Una ficha por script: entrada, salida, cuota y cuidados |
| [ejecutables.md](automatizacion/ejecutables.md) | Cómo construir, repartir y usar los `.exe` de los 11 scripts de mayor valor |

### `warehouse/`

| Documento | Contenido |
|---|---|
| [guia-operacion.md](warehouse/guia-operacion.md) | Cómo se ejecuta, dónde quedan los datos, cómo verlos y problemas conocidos |
| [flujo-de-datos.md](warehouse/flujo-de-datos.md) | Diagramas: dónde vive el dato en cada paso y en qué orden ocurre la extracción |
| [modelo-de-datos.md](warehouse/modelo-de-datos.md) | Capas, diagrama entidad-relación, granularidad de cada vista y reglas de negocio |
| [arquitectura-warehouse.md](warehouse/arquitectura-warehouse.md) | Explicación narrativa: qué es un pipeline y un warehouse, y cómo encaja |
| [sistema-evaluacion.md](warehouse/sistema-evaluacion.md) | Catálogo del Sistema de Evaluación como referencia versionada |
| [canvas-data-2/diccionario-datos.md](warehouse/canvas-data-2/diccionario-datos.md) | Tablas y campos de Canvas Data 2 a solicitar |
| [canvas-data-2/campos-seguimiento.md](warehouse/canvas-data-2/campos-seguimiento.md) | Recorte de campos para seguimiento académico |

### `referencia-canvas/`

| Documento | Contenido |
|---|---|
| [periodos-canvas.md](referencia-canvas/periodos-canvas.md) | Períodos (enrollment terms) y sus IDs |
| [subcuentas-canvas.md](referencia-canvas/subcuentas-canvas.md) | Subcuentas y destinos de las Aulas Máster |

### `historico/`

Documentos que registran cómo estaba el proyecto en una fecha. Se conservan
tal cual porque explican *por qué* se llegó a lo que hay hoy; si algo cambió
después, se documenta en los documentos vigentes, no aquí. Solo se corrigen
sus enlaces cuando un archivo se mueve.

| Documento | Contenido |
|---|---|
| [historial_desarrollo.md](historico/historial_desarrollo.md) | Evolución del proyecto por fases |
| [auditoria_2026-07.md](historico/auditoria_2026-07.md) | Auditoría técnica de julio de 2026 |
| [arquitectura_v3.md](historico/arquitectura_v3.md) | Propuesta de arquitectura v3 (ya implementada) |
| [estado_proyecto_2026-07-07.md](historico/estado_proyecto_2026-07-07.md) | Revisión de estado tras la v3 |
| [bitacora-2026-08-18-warehouse.md](historico/bitacora-2026-08-18-warehouse.md) | Bitácora de la sesión en que nació el warehouse |
| [conversacion-2026-08-18-warehouse.md](historico/conversacion-2026-08-18-warehouse.md) | Transcripción de esa sesión |

## Reglas

1. **Un cambio y su documentación van en el mismo commit.** Si renombras un
   script, su ficha del catálogo cambia en ese commit.
2. **Cómo se usa algo se documenta junto al código** (docstring, `--help`,
   `README.md` de la carpeta). Aquí va el *qué existe* y el *por qué*.
3. **Los enlaces se validan.** `tests/test_docs_enlaces.py` falla si un enlace
   relativo apunta a un archivo que no existe.
4. **Un documento nuevo se agrega a este índice** en la carpeta que le
   corresponde.

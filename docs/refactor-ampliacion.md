# Propuesta de refactor — `ampliacion_actividades.py`

Plan para fraccionar el mayor monolito activo del proyecto. Es una propuesta:
no se ha ejecutado. Registrada el 2026-07-31.

---

## Motivación

`scripts/04_activities/assignments/ampliacion_actividades.py` tiene ~1.740
líneas en un solo archivo que mezcla todas las responsabilidades (lectura de
Canvas, mutaciones, formato de consola, lógica de fechas, 8 flujos de menú e
informes). Cualquier cambio obliga a navegar el archivo completo y el riesgo
de romper algo no relacionado es alto.

Ya tiene dos cosas a favor para partirlo:
- Usa un único `client` global por el que pasan todas las llamadas.
- Desde 2026-07-31 tiene modo simulación (`_ClienteSimulado`, `preguntar_modo`),
  que es el primer bloque candidato a extraer.

Nota: `canvas_toolkit/cli.py` ya existe para absorber utilidades repetidas
(banners, selector de modo, formateo de fechas, extracción de nombre de curso).

---

## Estructura propuesta

Convertir el archivo suelto en un paquete `ampliacion/` separando por
responsabilidad:

| Módulo | Contenido (lo que hoy está mezclado) |
|---|---|
| `ampliacion_actividades.py` | Solo el **menú y el despacho** de opciones. Queda delgado; sigue siendo el punto de entrada. |
| `cliente.py` | **Cliente + modo simulación** (`_ClienteSimulado`, `_RespuestaSimulada`, `preguntar_modo`). |
| `canvas_io.py` | **Lecturas** de Canvas: fechas del curso, overrides, submissions, quiz settings, cursos por periodo. |
| `operaciones.py` | **Mutaciones**: extender actividad, eliminar override, agregar intento extra, ampliar fechas del curso. |
| `fechas.py` | **Presets y validación** de fechas (`calcular_fechas_preset`, `solicitar_fechas_extension`, `validar_fechas_actividad`). |
| `formato.py` | **Presentación** en consola (`mostrar_*`, `_formatear_*`, formateo ISO→local). |
| `flujos.py` | Los **`flujo_*`** que orquestan cada opción del menú. |
| `informe.py` | **Log de operaciones e informe** de sesión (`log_ampliaciones`, `generar_informe_detallado`). |

Lo repetido con otros scripts (p. ej. `extraer_nombre_curso`, formateo de
fechas ISO→hora Colombia) sube a `canvas_toolkit/cli.py`.

---

## Orden incremental (clave: por pasos, no de golpe)

Cada paso mueve un bloque a su módulo y **verifica que las 34 pruebas sigan en
verde** antes del siguiente. En todo momento el script sigue funcionando.

1. **`informe.py`** — el log y el informe de sesión son casi independientes;
   arranque de bajo riesgo.
2. **`cliente.py`** — extraer el modo simulación y la creación del cliente.
3. **`formato.py`** — funciones de presentación puras (sin efectos sobre Canvas).
4. **`fechas.py`** — presets y validación de fechas.
5. **`canvas_io.py`** — todas las lecturas.
6. **`operaciones.py`** — todas las mutaciones.
7. **`flujos.py`** — los `flujo_*`, que ahora solo orquestan los módulos anteriores.
8. **Limpieza final** — el archivo raíz queda como menú + despacho; subir a
   `cli.py` lo que se comparte con otros scripts.

---

## Esfuerzo y prioridad

- **Esfuerzo:** mediano, varias sesiones.
- **Prioridad:** no urgente. El script funciona y ahora tiene dry-run.
- **Beneficio:** después, cada cambio toca un archivo pequeño en vez de navegar
  ~1.700 líneas; y el patrón sirve de molde para el siguiente monolito
  (`03_aulas_master/script_cargue_contenidos.py`).

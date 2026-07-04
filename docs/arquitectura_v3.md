# Arquitectura v3 — Propuesta

Principio: **la v2 ya tiene la forma correcta** (capa `canvas_toolkit` + scripts delgados por dominio). La v3 no reorganiza carpetas: endurece el toolkit, elimina las fallas silenciosas y convierte el patrón de los scripts "segunda generación" en el estándar obligatorio. Sin frameworks nuevos, sin dependencias nuevas de runtime.

---

## 1. Paquete instalable (mata el hack de `sys.path`)

Se agrega `pyproject.toml` mínimo y el paquete se instala en modo editable:

```
pip install -e .
```

- `from canvas_toolkit import …` funciona desde cualquier script, a cualquier profundidad, desde cualquier cwd.
- Los `sys.path.insert(0, parents[N])` quedan obsoletos (se corrigen los 5 rotos y se dejan los demás como redundancia inofensiva; se eliminan gradualmente al tocar cada script).

## 2. `canvas_toolkit` v3 — cambios de contrato

| Cambio | Motivo (audit §) |
|---|---|
| `_handle_response` acepta **200–299** (no solo 200) | §2.2 — un 201 ya no es "error"; se elimina la razón por la que los scripts usaban `_send` |
| Nueva excepción `CanvasAPIError` (endpoint, status, cuerpo) | base para errores explícitos |
| `paginate()` **lanza `CanvasAPIError`** si una página intermedia falla (parámetro `strict=False` para recuperar el comportamiento viejo donde un parcial sea aceptable) | §2.1 — nunca más informes truncados en silencio |
| Nuevo método público `request(method, endpoint, **kwargs) -> Response` | reemplaza los usos de `client._send` privado en 3 scripts |
| Nuevo `get_by_sis_user_id(pidm)` → `users/sis_user_id:{id}` | §2.3 — lookup exacto en vez de `search_term` paginado |
| `get_logger` escribe por defecto en `<raíz>/logs/` (no en el cwd) | §4.4 — deja de regar `.log` por el repo |
| `io_utils.find_project_root()` expuesto (hoy es lógica interna de `get_output_dir`) | reutilizable por scripts que aún calculen rutas |

Compatibilidad: `get/post/put/delete` siguen devolviendo el JSON o `None` — los ~60 call sites existentes no se tocan. Lo único que cambia de semántica es `paginate` (falla ruidosa), que es exactamente lo que se quiere.

## 3. `canvas_toolkit/cli.py` — utilidades de consola compartidas

Solo lo que hoy está copiado ≥3 veces (audit §4.1), nada más:

- `titulo(texto)` — banner de sección.
- `preguntar_modo()` — selector dry-run / ejecución real con confirmación.
- `pedir_periodos()` — captura y validación de IDs de término.
- `listar_cursos_por_termino(client, term_id, account_id)` — la llamada paginada que 7 scripts reimplementan.
- `formatear_fecha(iso)` / `a_fecha_local(iso)` — conversión ISO-UTC → hora Colombia en un solo lugar.
- `extraer_nombre_curso(nombre)` — regla institucional "lo que sigue al último `/`".

## 4. Estándar de script v3 (el patrón que ya cumplen los de 2.ª generación)

Todo script que **mute** Canvas debe tener: (1) dry-run, (2) validación previa de existencia, (3) confirmación explícita, (4) reporte Excel con resultado por fila, (5) salida con timestamp en `data/<dominio>/` vía `get_output_dir`. Los de solo lectura: (4) y (5).

## 5. Orden de implementación (crítico primero)

1. **Toolkit v3** (client + logging + cli) **con pruebas unitarias** (`unittest` + mocks, sin dependencias nuevas; `tests/` deja de estar vacío).
2. **Fixes quirúrgicos** en scripts rotos/incorrectos: `contenido_pages.py` (crash `api_url`), 5 imports `parents[2]`, `nota_actividad.py` (`None.lower()`), nombres de informe sin timestamp en las dos auditorías, reemplazo de `_send` por `request()`, lookup por `sis_user_id:` en `ampliacion_actividades.py` y `00_historial_usuario.py`, paginación real de overrides.
3. **Migración de bypass**: `00_forums.py` y `01_questions.py` pasan de `client.session.*` a `client.get/put/post/paginate` (ganan retry, 429 y paginación).

## 6. Decisiones que requieren al dueño (no se ejecutan sin confirmación)

- **Consolidar** `06_auditoría_cursos.py` + `auditoria_bancos.py` en un solo script (85 % duplicados) y separar "aplicar fechas" de "informes" (ya existen versiones limpias de ambos: `fechas_actividades_periodos.py` y `01_informe_actividades.py`). Propuesta: retirar los dos combinados y quedarse con los especializados + añadir métricas de bancos a `01_informe_actividades.py`.
- **`03_aulas_master`**: migrar los managers a canvas_toolkit (esfuerzo medio) o declarar el monolito `script_cargue_contenidos.py` como único punto de entrada y borrar el pipeline modular roto.
- **`task=delete` en desmatriculación**: confirmar si el borrado irreversible es intencional o se cambia a `conclude`.
- Mover la plantilla de `fechas_actividades_periodos.py` fuera de `Downloads/` a una ruta estable (env var como en `enrollment_docentes`).

# Estado del proyecto — Revisión del 7 de julio de 2026

Revisión profunda del estado actual del pipeline: avance de la arquitectura v3, salud del código y las pruebas, estado de la documentación, próximos pasos y decisiones de arquitectura abiertas.

Complementa la [auditoría técnica de julio 2026](auditoria_2026-07.md) y la [propuesta de arquitectura v3](arquitectura_v3.md): aquellas dicen *qué había que hacer*; este documento registra *qué se hizo y qué falta*.

---

## Resumen ejecutivo

El proyecto está en plena **transición a la arquitectura v3** y va muy avanzado:

- El toolkit v3 está implementado, con **34 pruebas unitarias que pasan**.
- Los bugs 🔴 críticos de la auditoría de julio 2026 están **corregidos**.
- En el árbol de trabajo hay cambios sin commitear que implementan la primera "decisión pendiente" del §6 de la v3 (consolidación de las auditorías duplicadas) — **a medio camino**.
- Hay **7 commits locales sin push** a `origin/main`.
- Quedan **3 decisiones de arquitectura abiertas** que requieren al dueño del proyecto.

**Veredicto:** proyecto sano, con dirección clara y bien documentada. Lo más valioso ahora es terminar y commitear la consolidación en curso, hacer push, y resolver las tres decisiones abiertas antes de abrir frentes nuevos.

---

## 1. Qué es el proyecto

Pipeline de automatización en Python para Canvas LMS del Politécnico Grancolombiano: creación masiva de cursos, matriculación, fechas de actividades y reportería institucional.

Arquitectura en dos capas:

- **`canvas_toolkit/`** — librería central: cliente HTTP con reintentos/backoff/paginación (`client.py`), configuración desde `.env` (`config.py`), caché thread-safe (`cache.py`), logging con rotación (`logging_setup.py`), I/O Excel/CSV (`io_utils.py`) y, desde la v3, utilidades de consola compartidas (`cli.py`).
- **`scripts/`** — 21 scripts operativos organizados por dominio Canvas: `02_courses`, `03_users`, `04_activities`, `06_notas`, `local`.

---

## 2. Estado de la implementación v3

Comparación de la propuesta (`arquitectura_v3.md`) contra el código real:

| Ítem de la v3 | Estado | Evidencia |
|---|---|---|
| Toolkit v3: `CanvasAPIError`, aceptar 2xx, `paginate()` estricto, `request()` público, lookup `sis_user_id:`, logs en `logs/` | ✅ Hecho | commit `7e59291` |
| Paquete instalable (`pyproject.toml` + `pip install -e .`) | ✅ Hecho | `pyproject.toml` v3.0.0; `canvas_toolkit` importa desde el venv |
| Suite de pruebas (de `tests/` vacío a cobertura inicial) | ✅ Hecho | commit `13f4a31` — 5 archivos, 34 pruebas, todas pasan |
| Fixes quirúrgicos de la auditoría (imports rotos, crashes, timestamps, overrides paginados, retiro de `_send`) | ✅ Hecho | commit `10e1a00` |
| Migración de bypass: `00_forums.py` y `01_questions.py` al CanvasClient | ✅ Hecho | commit `10e1a00` |
| `03_aulas_master`: retirar pipeline modular muerto, migrar monolito al toolkit | ✅ Hecho | commit `5750162` |
| Consolidar `06_auditoría_cursos.py` + `auditoria_bancos.py` | 🔶 **En curso, sin commitear** | ver §3 |
| `task=delete` en desmatriculación: ¿confirmar o cambiar a `conclude`? | ⬜ Decisión abierta | ver §6 |
| Plantilla de fechas fuera de `Downloads/` | ⬜ Pendiente | ver §6 |

**Nota sobre las pruebas:** en consola Windows (cp1252), 3 pruebas fallan con `UnicodeEncodeError` por los emojis de la salida. Con `PYTHONIOENCODING=utf-8` pasan las 34. Conviene fijar la variable en el entorno de ejecución de pruebas o retirar los emojis de la salida testeada.

---

## 3. Trabajo en curso (sin commitear)

Los 3 archivos modificados en el árbol de trabajo implementan la **primera decisión del §6 de la v3** (separar "aplicar fechas" de "informes" y absorber las métricas de bancos):

| Archivo | Cambio |
|---|---|
| `scripts/02_courses/00_auditoria/06_auditoría_cursos.py` | Pasó a **solo lectura** (−369 líneas): se retiró la aplicación masiva de fechas, que ya vive en `fechas_actividades_periodos.py` |
| `scripts/04_activities/assignments/01_informe_actividades.py` | Nuevo **Informe 4 — Bancos de preguntas** (+137 líneas): cantidad, preguntas totales, promedio por banco, Top-20, cursos sin bancos. Absorbe las métricas de `auditoria_bancos.py` |
| `docs/scripts-catalog.md` | Catálogo actualizado en consecuencia |

**Lo que falta para cerrar esta consolidación:**

1. Probar el Informe 4 contra un período real (es el informe más lento: cuenta preguntas banco por banco).
2. Retirar `auditoria_bancos.py` (1 278 líneas, ~85 % duplicado de la auditoría de cursos).
3. Commitear los 3 archivos.

---

## 4. Estado del repositorio

- **Rama:** `main`, **7 commits adelante** de `origin/main` — todo el trabajo v3 vive solo en esta máquina (y OneDrive). Hacer push es prioritario.
- **Sin commitear:** los 3 archivos del §3.
- Últimos commits: auditoría + propuesta v3 (`81b5991`), migración aulas_master (`5750162`), fixes críticos (`10e1a00`), suite de pruebas (`13f4a31`), toolkit v3 (`7e59291`).

---

## 5. Estado de la documentación

En buen estado general. La dupla `auditoria_2026-07.md` + `arquitectura_v3.md` es documentación de decisión de alta calidad. Desfases detectados:

1. **`historial_desarrollo.md` congelado en junio 2026**: dice "Tests unitarios: Pendiente" y lista como próximos pasos cosas ya hechas (migrar scripts, eliminar `utils/`). Falta una "Fase 7 — v3" que documente la auditoría, el toolkit v3, la suite de pruebas y la retirada del pipeline de aulas_master.
2. **`README.md`**: no menciona `canvas_toolkit/cli.py`, no incluye `pip install -e .` como paso de instalación (solo `pip install -r requirements.txt`), y el árbol del proyecto aún lista `scripts/legacy/`, que ya no existe.
3. **`scripts-catalog.md`**: actualizado, pero como parte del cambio sin commitear.

---

## 6. Próximos pasos

### Inmediatos

1. **Cerrar la consolidación en curso** (§3): validar Informe 4, retirar `auditoria_bancos.py`, commitear.
2. **`git push`** de los 7 commits pendientes.
3. **Fix del entorno de pruebas**: `UnicodeEncodeError` cp1252/emojis.
4. ~~**Actualizar `historial_desarrollo.md` y `README.md`** con la fase v3.~~ ✅ Hecho el mismo día (también `arquitectura.md` y `getting-started.md`).

### Decisiones de arquitectura abiertas (requieren al dueño)

1. **`task=delete` en desmatriculación** (`00_enrollment.py:106`, `01_enrollment_docentes.py:182`): borra matrícula y calificaciones de forma **irreversible**. Decidir: cambiar a `task=conclude` (recuperable) o documentarlo como intencional con advertencia explícita al operador.
2. **Plantilla en Downloads**: `fechas_actividades_periodos.py:65` lee `C:\Users\Charlie\Downloads\Calendario de actividades - Oferta Académica Virtual.xlsx` como fuente de producción. Mover a una ruta estable configurable por variable de entorno (patrón ya usado en `enrollment_docentes`).
3. **`ampliacion_actividades.py` (1 727 líneas)**: el mayor monolito restante — 9 flujos de menú, cachés globales a mano (ignora `ThreadSafeCache`), sección "FUNCIONES LEGACY" interna. Candidato natural a la siguiente ronda de refactor, ahora que `cli.py` existe para absorber sus utilidades repetidas.

### Deuda menor persistente

- Dry-run retroactivo en los scripts viejos que mutan Canvas (el estándar v3 lo exige; los de 2.ª generación ya lo tienen).
- Tres esquemas de logging conviviendo (`print`, `logging.basicConfig`, `get_logger`).
- Nombres problemáticos para tooling en shell: `06_auditoría_cursos.py` (tilde) y carpeta `quizzes_&_question_banks` (`&`).
- `validate_token()` existe pero ningún script lo invoca al arrancar.

---

*Revisión realizada el 2026-07-07 sobre el commit `81b5991` + árbol de trabajo.*

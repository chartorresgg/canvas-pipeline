# Guía de instalación

> **¿Solo vas a usar los programas?** Los 11 principales se abren con doble clic y
> no necesitan esta instalación: sigue la [guía de usuario](guia-usuario.md).
> Esta página es para usar los otros 14 o para cambiar el código.

## Requisitos previos

| Herramienta | Versión mínima | Notas |
|---|---|---|
| Python | 3.10 a 3.14 | Recomendado: 3.13. **Con 3.15 la instalación falla** (pandas 2.x no lo soporta). El código usa anotaciones del tipo `str \| None`, que Python 3.9 no admite |
| Git | cualquiera | Para clonar y versionar |
| VS Code o PyCharm | cualquiera | IDE recomendado |
| Token de Canvas API | — | Ver sección de credenciales |

---

## 1. Clonar el repositorio

```bash
git clone <url-del-repositorio>
cd canvas-pipeline
```

---

## 2. Crear el entorno virtual

Es obligatorio usar un entorno virtual para aislar las dependencias del proyecto.

**Windows (PowerShell):**
```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows (CMD):**
```cmd
python -m venv .venv
.venv\Scripts\activate.bat
```

**macOS / Linux:**
```bash
python -m venv .venv
source .venv/bin/activate
```

Deberías ver `(.venv)` al inicio del prompt cuando el entorno está activo.

---

## 3. Instalar dependencias

```bash
pip install -r requirements.txt
pip install -e .
```

El segundo comando instala `canvas_toolkit` en modo editable dentro del venv: `from canvas_toolkit import ...` funciona desde cualquier script, a cualquier profundidad de carpeta y desde cualquier directorio de trabajo (sin hacks de `sys.path`).

Dependencias principales:

| Paquete | Uso |
|---|---|
| `requests` | Llamadas a la API de Canvas |
| `pandas` | Lectura/escritura de Excel y CSV |
| `openpyxl` | Soporte de formato `.xlsx` |
| `python-dotenv` | Carga de variables de entorno desde `.env` |
| `tqdm` | Barras de progreso en scripts de lote |
| `colorama` | Colores en consola (Windows) |

---

## 4. Configurar las credenciales

### 4.1 Obtener el token de Canvas

1. Ingresar a [https://poli.instructure.com](https://poli.instructure.com)
2. Ir a **Cuenta → Configuraciones**
3. En la sección **Tokens de acceso aprobados**, hacer clic en **Nuevo token de acceso**
4. Asignar un propósito (ej: "Automatización Pipeline") y una fecha de expiración
5. Copiar el token generado — **Canvas solo lo muestra una vez**

### 4.2 Crear el archivo `.env`

En la raíz del proyecto (junto a `requirements.txt`), crear un archivo llamado `.env`:

```env
# Token de acceso a Canvas (obligatorio)
ACCESS_TOKEN=tu_token_aqui

# URL base de la API (opcional — ya tiene valor por defecto)
CANVAS_API_URL=https://poli.instructure.com/api/v1/

# ID de la cuenta Canvas (opcional — ya tiene valor por defecto)
CANVAS_ACCOUNT_ID=1
```

### 4.3 Varias personas, cada una con su token

No hay que cambiar nada en el código: cada equipo tiene su propio `.env` y los
scripts leen el token de ahí. Cada quien usa **su** token, porque Canvas
registra los cambios a nombre del dueño.

- El token puede llamarse `ACCESS_TOKEN` (recomendado), `Access_Token` o
  `CANVAS_ACCESS_TOKEN`. Con otro nombre no se encuentra.
- Si el equipo ya tiene una **variable de entorno de Windows** con uno de esos
  nombres, también sirve, sin `.env`. Si están las dos, **gana la de Windows**:
  si aparece otro usuario o un token vencido, revisar esa variable primero.
- El comando del paso 5 muestra a nombre de quién quedó la conexión.

> **Importante:** el archivo `.env` está en `.gitignore` y **nunca debe subirse al repositorio**. Cada desarrollador mantiene su propio `.env` local.

---

## 5. Verificar la configuración

```bash
python -c "from canvas_toolkit import CanvasClient; CanvasClient().validate_token()"
```

Salida esperada si todo está bien:
```
2026-06-26 14:30:00 | INFO     | Token válido - Usuario: Tu Nombre (ID: 12345)
```

Si aparece un error de token:
```
2026-06-26 14:30:00 | ERROR    | Token inválido o expirado (status 401)
```
Verificar que el valor en `.env` sea correcto y que el token no haya expirado.

---

## 6. Estructura de salida de reportes

Los scripts guardan sus reportes bajo `data/`, en una subcarpeta que refleja el dominio del script. La carpeta se crea automáticamente y los nombres de archivo incluyen timestamp (las corridas no se sobrescriben entre sí).

```
data/
├── 01_enrollments/
│   └── reporte_matriculaciones_20260707_143000.xlsx
├── 04_activities/
│   └── informes/
│       └── informe_fechas_20260707_160000.xlsx
└── ...
```

---

## 7. Ejecutar un script

Todos los scripts se ejecutan desde la raíz del proyecto con el entorno virtual activo:

```bash
# Desde la raíz del proyecto
python scripts/03_users/01_enrollments/00_enrollment.py
```

Cada script tiene al inicio de su código la configuración de entrada (ruta del archivo Excel, IDs, etc.). Leer los comentarios iniciales de cada script antes de ejecutarlo.

---

## 8. Logs

Cada ejecución genera un archivo `.log` en `logs/` en la raíz del proyecto (independiente del directorio desde donde se ejecute el script), con formato:

```
2026-06-26 14:30:00 | INFO     | Iniciando proceso de matriculación...
2026-06-26 14:30:01 | INFO     | Procesando usuario 001 - Juan Pérez
2026-06-26 14:30:05 | WARNING  | Cuota de la API de Canvas baja: quedan 185.0 puntos
2026-06-26 14:30:10 | INFO     | Consumo total de cuota: 42.3 puntos
```

Los logs rotan automáticamente a los 5 MB (máximo 3 archivos de respaldo por log).

---

## 9. Configuración del IDE

### VS Code

Instalar las extensiones recomendadas:
- **Python** (Microsoft)
- **Pylance** (Microsoft)
- **GitLens**

Configurar el intérprete de Python apuntando al entorno virtual:
1. `Ctrl+Shift+P` → `Python: Select Interpreter`
2. Seleccionar `.venv\Scripts\python.exe`

### PyCharm

1. **File → Settings → Project → Python Interpreter**
2. Agregar intérprete existente → apuntar a `.venv\Scripts\python.exe`

---

## 10. Ejecutar las pruebas

```bash
python -m unittest discover -s tests
```

> **Nota (Windows):** la consola cp1252 no soporta los emojis de la salida de algunos módulos y 3 pruebas fallan con `UnicodeEncodeError`. Ejecutar con UTF-8:
> ```powershell
> $env:PYTHONIOENCODING = "utf-8"; python -m unittest discover -s tests
> ```

---

## Solución de problemas comunes

| Problema | Causa probable | Solución |
|---|---|---|
| `ModuleNotFoundError: canvas_toolkit` | Falta la instalación editable | `pip install -e .` desde la raíz con el venv activo |
| `Token inválido (401)` | Token expirado o mal copiado | Regenerar token en Canvas y actualizar `.env` |
| `403 + Rate Limit` | Demasiadas requests seguidas | El cliente reintenta automáticamente; si persiste, reducir el lote |
| `FileNotFoundError` al leer Excel | Ruta relativa incorrecta | Usar ruta absoluta o ejecutar desde la raíz |
| `.env` no se carga | Archivo en ubicación incorrecta | Verificar que `.env` esté en la raíz del proyecto (junto a `requirements.txt`) |

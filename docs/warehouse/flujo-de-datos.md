# Flujo de datos del warehouse

Dos diagramas que responden preguntas distintas sobre el mismo proceso:

| Diagrama | Pregunta | Tipo |
|---|---|---|
| [Dónde vive el dato](#1-dónde-vive-el-dato) | ¿Por dónde pasa un dato desde Canvas hasta un informe, y dónde queda guardado? | Diagrama de flujo de datos (linaje) |
| [Cómo ocurre la extracción](#2-cómo-ocurre-la-extracción) | ¿En qué orden hablan las piezas al ejecutar `provisioning`? | Diagrama de secuencia |

En el catálogo de diagramas de
[preguntas-y-decisiones.md](../arquitectura/preguntas-y-decisiones.md) son el
**W1** y el **S5**.

---

## 1. Dónde vive el dato

```mermaid
flowchart LR
    subgraph canvas["Canvas LMS"]
        bd[("Base operativa<br/>de Canvas")]
        inf["Genera el informe<br/>provisioning_csv"]
        bd --> inf
    end

    subgraph disco["data/warehouse/raw/ · zona de aterrizaje"]
        csv[("Carpeta por descarga<br/>term_1330_20261003_190205/<br/>7 CSV")]
    end

    subgraph duck["data/warehouse/canvas.duckdb · un solo archivo"]
        raw[("Bronce · 7 TABLAS raw_*<br/>copia del CSV, todo texto")]
        plata["Plata · VISTAS dim_* y fact_*<br/>tipos y reglas de negocio"]
        oro["Oro · VISTAS rpt_*<br/>informes listos"]
        raw --> plata --> oro
    end

    subgraph consumo["Consumo"]
        sql["Consultas SQL"]
        pbi["Power BI"]
        scr["Scripts de<br/>automatización"]
    end

    inf -->|"1 · descarga el ZIP<br/>y lo descomprime"| csv
    csv -->|"2 · load.py copia<br/>cada CSV a una tabla"| raw
    oro --> sql & pbi & scr

    classDef guarda fill:#dbeafe,stroke:#1d4ed8,color:#0f172a
    classDef consulta fill:#ffffff,stroke:#64748b,stroke-dasharray:5 4,color:#0f172a
    classDef proceso fill:#f1f5f9,stroke:#94a3b8,color:#0f172a
    class bd,csv,raw guarda
    class plata,oro consulta
    class inf,sql,pbi,scr proceso
```

### Cómo leerlo

- **Los cilindros azules guardan datos.** Son tres: la base de Canvas, las
  carpetas de CSV y las tablas `raw_*`. Si se borra uno, sus datos
  desaparecen de ese lugar.
- **Las cajas con borde punteado no guardan datos, guardan una consulta.**
  Las vistas `dim_*`, `fact_*` y `rpt_*` se calculan cada vez que alguien las
  consulta, leyendo de las tablas `raw_*` en ese momento. Por eso cambiar una
  regla de negocio es reescribir una vista, sin recargar nada.
- **Las flechas numeradas son las dos copias del dato.** En la 1 sale de
  Canvas y queda en disco; en la 2 entra en la base. Después de la 2, la base
  ya no depende de los CSV.

### Qué se acumula y qué se reemplaza

| Lugar | En cada carga nueva | Consecuencia |
|---|---|---|
| Carpetas de CSV | **Se acumulan**: una carpeta nueva por descarga | Se puede recargar cualquier descarga sin Canvas (`--solo-cargar --carpeta`). Ocupan ~55-66 MB cada una y llevan datos personales; hoy nada las borra |
| Tablas `raw_*` | **Se reemplazan** por las de la carga nueva | La base solo tiene lo último que se cargó. No hay histórico |
| Vistas | Se recrean, y muestran los datos nuevos automáticamente | Nada que mantener |

---

## 2. Cómo ocurre la extracción

```mermaid
sequenceDiagram
    autonumber
    actor U as Persona en la terminal
    participant P as provisioning.py
    participant C as Canvas API
    participant A as Almacén de archivos<br/>de Canvas
    participant D as Disco<br/>data/warehouse/raw/
    participant W as DuckDB<br/>canvas.duckdb

    U->>P: python -m canvas_warehouse provisioning --term 1330
    P->>C: GET users/self
    C-->>P: token válido

    P->>C: POST accounts/1/reports/provisioning_csv
    Note right of P: tablas pedidas, filtro de roles<br/>y enrollment_term_id=1330
    C-->>P: informe encolado (id 3091198)

    loop Hasta que termine o venza el --timeout
        P->>C: GET .../provisioning_csv/3091198
        C-->>P: status running, progress %
        Note over P: espera 5 s al principio,<br/>hasta 30 s después
    end
    C-->>P: status complete + URL del adjunto

    P->>A: GET URL del ZIP, sin el token de Canvas
    A-->>P: ZIP de ~21 MB
    P->>D: descomprime 7 CSV en term_1330_<fecha>/

    P->>P: ¿están las 7 tablas?
    alt Falta alguna tabla
        P-->>U: error: la base no se toca
    else Están todas
        P->>W: BEGIN TRANSACTION
        P->>W: CREATE OR REPLACE TABLE raw_* (una por CSV)
        P->>W: recrea las vistas desde views.sql
        alt Todo bien
            P->>W: COMMIT
            P-->>U: resumen de filas por tabla
        else Algo falla a mitad
            P->>W: ROLLBACK: la base queda como estaba
            P-->>U: error
        end
    end
```

### Cómo leerlo

- **Cada columna es un participante** y **el tiempo avanza hacia abajo**. Una
  flecha continua es una petición; una punteada, su respuesta.
- **El bloque `loop` es la parte lenta.** Canvas genera el informe en segundo
  plano y el pipeline solo pregunta si ya terminó. Con el período 1330 esa
  espera duró unos 12 minutos; el resto del proceso, segundos.
- **La descarga va a otro participante.** El ZIP no lo entrega la API sino
  el almacén de archivos de Canvas, con una URL firmada que rechaza el token
  de Canvas. Por eso `extract.py` lo descarga con una sesión aparte.
- **Los bloques `alt` son las dos defensas de la carga.** La primera
  comprueba que estén todas las tablas antes de tocar la base. La segunda,
  la transacción, cubre lo que no se pudo prever: si algo falla a mitad, se
  deshace todo.

---

Detalle de cada tabla y vista en [modelo-de-datos.md](modelo-de-datos.md).
Comandos y opciones en [guia-operacion.md](guia-operacion.md).

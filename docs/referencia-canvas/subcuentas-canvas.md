# Subcuentas de Canvas

> Generado desde la API de Canvas el 2026-09-11.
> Se regenera con el script de inventario; no editar a mano.

Las subcuentas son el **dónde vive** un curso, distinto del periodo
(`enrollment_term_id`), que es el **cuándo**. Mover un aula máster de
subcuenta es `PUT courses/:id` con `course[account_id]`.

## Destinos de las Aulas Máster

El destino se deduce de dos datos: el **nivel** (del código SIS) y el
**diseño instruccional** (del archivo que diligencia el área).

| Diseño | Pregrado (nivel 4) | Posgrado (nivel 5) |
|---|---|---|
| Escenarios | `319` Máster-Pregrados-Escenarios | `320` Máster-Posgrados-Escenarios |
| Secuencial | `316` Máster-Pregrados-Secuencial | `321` Máster-Posgrados-Secuencial |
| Tradicional | `317` Máster-Pregrados-Tradicional | `322` Máster-Posgrados-Tradicional |
| Unidades | `318` Máster-Pregrados-Unidades | `323` Máster-Posgrados-Unidades |

## Árbol completo

- `1` — Politécnico Grancolombiano (raíz)
  - `67` — BDP-Gestion
  - `13` — Cursos Creados Manualmente
  - `205` — Cursos Master Banner
  - `66` — Demo
  - `206` — Demo Pruebas Canvas Parchment Badges
  - `68` — Master-capacitación
  - `28` — Máster-Escenarios
  - `15` — Máster-Posgrados
    - `320` — Máster-Posgrados-Escenarios  **← destino de aulas máster**
    - `321` — Máster-Posgrados-Secuencial  **← destino de aulas máster**
    - `322` — Máster-Posgrados-Tradicional  **← destino de aulas máster**
    - `323` — Máster-Posgrados-Unidades  **← destino de aulas máster**
  - `10` — Máster-Pregrados
    - `319` — Máster-Pregrados-Escenarios  **← destino de aulas máster**
    - `316` — Máster-Pregrados-Secuencial  **← destino de aulas máster**
    - `317` — Máster-Pregrados-Tradicional  **← destino de aulas máster**
    - `318` — Máster-Pregrados-Unidades  **← destino de aulas máster**
  - `11` — Plantillas Generales
  - `208` — Produccion-pregrado-presencial
  - `70` — Producción-create
  - `24` — Producción-epv
    - `104` — Homecenter
  - `64` — Producción-idiomas
  - `22` — Producción-posgrado
  - `207` — Producción-posgrado-teams
  - `21` — Producción-pregrado
  - `23` — Producción-presencial
  - `12` — Pruebas
  - `310` — Semilleros de investigación
  - `311` — Visita de pares
  - `20` — Z-Histórico
  - `3` — Z-Otros
    - `8` — Challenge canvas
    - `25` — Concursos
    - `27` — Inducción
    - `18` — Momentos
    - `29` — Papelera
    - `6` — Piloto1
    - `14` — Piloto1.2
    - `19` — Piloto1.5
    - `9` — Practicas
    - `30` — Print
    - `31` — Spro
    - `65` — Tav
  - `209` — taller ambientes

Total: 45 subcuentas bajo la raíz.

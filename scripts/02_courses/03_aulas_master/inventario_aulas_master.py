#!/usr/bin/env python3
"""
Inventario y administración de Aulas Máster (cursos semilla / BluePrint).

CASI TODO ES SOLO LECTURA. Las excepciones viven todas en la rama
"Configuración del aula" —publicar/despublicar, el filtro del SpeedGrader y
los anuncios de la portada—, van marcadas como tales en el menú, simulan por
defecto y piden confirmación con el número de aulas delante antes de tocar
nada.

Las Aulas Máster son los cursos plantilla de los que se copian, periodo tras
periodo, los cursos con estudiantes. No se dictan: se administran. Este
script es el censo previo a cualquier revisión de calidad — antes de auditar
actividades, fechas o configuraciones hace falta saber CUÁLES son las aulas
y cuáles no lo son aunque vivan en el mismo sitio.

DÓNDE VIVEN
-----------
En dos PERIODOS de Canvas (enrollment_term_id 105 y 106), no en subcuentas.
Son los IDs de término, los mismos que Canvas usa en
`accounts/1/courses?enrollment_term_id=...`. No están en
data/00_terms/terms_power_bi.csv —ese archivo cataloga los periodos
académicos con estudiantes— así que aquí van como constante
(TERMS_POR_DEFECTO) y se pueden cambiar sin tocar el código con la variable
de entorno AULAS_MASTER_TERM_IDS.

EL MISMO KIT, TAMBIÉN SOBRE LOS CURSOS DE UN PERIODO
----------------------------------------------------
El script nació sobre esos dos periodos, pero ninguna de las acciones que
escriben pregunta si el curso es un aula máster: todas reciben una fila de
`fila_de_curso` y solo usan curso_id, estado y las columnas del informe. Lo
único atado a las semillas era de dónde salía la LISTA.

Eso lo desata `Origen` (ver su sección más abajo), que se elige con «Cambiar
el origen» en el menú principal:

    Aulas Máster          los periodos 105/106, se actúa sobre las activas
    Periodos académicos   los que se elijan por nivel e INGRESO, se actúa
                          sobre TODOS los cursos del término

Los periodos académicos NO se listan a mano: los resuelve
`canvas_toolkit.cli.seleccionar_periodos`, el mismo menú (nivel de estudio →
lote vigente / INGRESO / term_id crudo) que usa 01_fechas_actividades.py.
Reusarlo es lo que hace que un periodo se elija igual en todo el repositorio.

La única acción que sigue siendo exclusiva de las semillas es el MOVIMIENTO
de aulas, y no por descuido: sus dos destinos se deducen de reglas que solo
existen para ellas —subcuenta = nivel del código + diseño instruccional del
archivo del área; periodo = NIVEL_POR_PERIODO—. Sobre un curso con NRC no hay
destino que resolver, así que se rechaza con un mensaje en vez de inventarlo.

QUÉ ES UN AULA MÁSTER "ACTIVA"
------------------------------
Lo dice el ID SIS, no el estado del curso: un aula máster activa tiene un
sis_course_id con la forma `<CÓDIGO DE MATERIA>-000000`, p. ej.

    TIC-52650-000000     Minería de Datos
    └───┬───┘ └──┬──┘
     materia   sufijo obligatorio

El mismo código de materia identifica después a sus cursos con estudiantes,
que añaden periodo y NRC: `TIC-52650-202680-E1-10639`. El sufijo `-000000`
es justamente lo que distingue a la semilla de sus hijos.

Y el código NO se puede repetir: cada materia tiene una sola semilla. Dos
aulas activas con el mismo código significan que quien copie contenido a los
NRC puede tomar la equivocada, y las dos se ven igual de válidas.

MOVER UN AULA: SUBCUENTA Y PERIODO
----------------------------------
Son dos cosas distintas y se mueven por separado. El PERIODO es el `cuándo`
(y su regla ya está arriba: el nivel del código manda). La SUBCUENTA es el
`dónde vive`, y su destino NO se puede deducir del curso: depende del diseño
instruccional de la materia —Tradicional, Escenarios, Unidades, Secuencial—,
que no está en Canvas. Lo mantiene el área en un Excel que este script
genera con los sis_id ya escritos (ver «Movimiento de Aulas Máster»), y el
destino sale de cruzarlo con el nivel:

    nivel (del código) + diseño (del archivo) -> Máster-Pregrados-Escenarios

EL NIVEL VA EN DOS SITIOS Y TIENEN QUE COINCIDIR
------------------------------------------------
El dígito que sigue al guion dice el nivel de la materia, y cada nivel tiene
su periodo:

    CSC-42239-000000   4 -> Pregrado   ->  periodo 105
    TIC-52650-000000   5 -> Posgrado   ->  periodo 106

Que las dos cosas concuerden es una regla, no una casualidad: un aula de
posgrado alojada en el periodo de pregrado queda fuera del alcance de todo
proceso que recorra su periodo, y aparecerá en el de la otra. Por eso cada
aula lleva su `nivel` y un `nivel_coherente`, y las que no cuadran salen en
su propia hoja.

OJO con dos "activo" que no son el mismo:

- `clasificacion` — lo de arriba: si el ID SIS cumple la codificación. Es el
  criterio que separa las aulas de todo lo demás que hay en esos periodos.
- `estado` — el workflow_state de Canvas (publicado / sin publicar /
  concluido). Un aula perfectamente codificada puede estar sin publicar.

Van en columnas distintas a propósito: mezclarlos haría que un aula bien
codificada pero despublicada desapareciera del informe sin que nadie lo note.

EL ÁRBOL DEL MENÚ
-----------------
Las funciones se agrupan por lo que contestan, no por el orden en que se
escribieron. El árbol está declarado ENTERO, incluidas las ramas que todavía
no tienen nada colgando (✔ = hecho):

    📚 Catálogo de aulas         ¿qué aulas hay y cuáles cumplen?
       ✔ Inventario completo de los periodos (todos los cursos)
       ✔ Solo las Aulas Máster activas
         Nombres del aula
       ✔ Duplicar Aulas Máster con un código nuevo ✏️ escribe en Canvas
           (lee duplicar_master.xlsx, junto al script)
    ⚙️  Configuración del aula    ¿cómo está montada?
       ✔ Configuraciones del curso
           Informe de configuraciones
         ✔ Publicar / despublicar aulas          ✏️ escribe en Canvas
         ✔ SpeedGrader: filtro por grupo         ✏️ escribe en Canvas
         ✔ Anuncios recientes en la portada      ✏️ escribe en Canvas
       ✔ Navegación del curso
         ✔ Habilitar / deshabilitar ítems        ✏️ escribe en Canvas
         ✔ Reordenar al orden canónico           ✏️ escribe en Canvas
       ✔ Herramientas del profesor: Validación de módulo
         ✔ Informe (nombre, grupo, publicación, URL)
         ✔ Renombrar la LTI / renombrar su grupo ✏️ escribe en Canvas
         ✔ Publicar / despublicar la LTI         ✏️ escribe en Canvas
         ✔ Crearla donde falte, o en cursos por ID ✏️ escribe en Canvas
       ✔ Gestión de LTI (las que viven en un módulo)
         ✔ LTI: Asistencia de encuentros sincrónicos
           ✔ Informe (módulo, nombres y publicación de ambos)
           ✔ Publicar / despublicar la LTI       ✏️ escribe en Canvas
           ✔ Publicar / despublicar su módulo    ✏️ escribe en Canvas
           ✔ Renombrar la LTI / renombrar su módulo ✏️ escribe en Canvas
           ✔ Crear la LTI donde falte            ✏️ escribe en Canvas
           ✔ Eliminar la LTI / eliminar su módulo 🗑️ BORRA en Canvas
           ✔ Eliminar duplicados (una sola por aula) 🗑️ BORRA en Canvas
         ✔ Simuladores (PLEXIN)
           ✔ Informe (módulo, nombres y publicación de ambos)
           ✔ Publicar / despublicar la LTI       ✏️ escribe en Canvas
           ✔ Publicar / despublicar su módulo    ✏️ escribe en Canvas
           ✔ Renombrar la LTI / renombrar su módulo ✏️ escribe en Canvas
           ✔ Crear LTI de Simulador donde falte  ✏️ escribe en Canvas
           ✔ Eliminar la LTI / eliminar su módulo 🗑️ BORRA en Canvas
           ✔ Eliminar duplicados (una sola por aula) 🗑️ BORRA en Canvas
       ✔ Movimiento de Aulas Máster
         ✔ Plantilla de diseño instruccional (genera el archivo)
         ✔ Movimiento de Subcuentas              ✏️ escribe en Canvas
         ✔ Movimiento de Periodo                 ✏️ escribe en Canvas
         Permisos
    📦 Contenidos                ¿qué recursos tiene cada aula?
       ✔ Simuladores: dónde aparecen PLEXIN y PEIBOX (censo completo)
       ✔ E-Books
       ✔ Actividades: grupos de la página de Tareas
         ✔ Informe (nombres, orden y grupos de sobra)
         ✔ Renombrar el grupo de tareas a «Tareas» ✏️ escribe en Canvas
         ✔ Reordenar: Tareas 1º, Herramientas 2º  ✏️ escribe en Canvas
         ✔ Consolidar en un solo grupo            🗑️ BORRA en Canvas
         Importación de contenidos
    👥 Usuarios                  ¿quién está dentro del aula?
         Usuarios matriculados
    📣 Comunicación              anuncios y foros
         Anuncios
         Foros
    🌐 Cambiar el origen (Aulas Máster / periodos académicos)
    🔄 Refrescar los cursos desde Canvas

Declararlo entero es lo que fija DÓNDE entra cada función que venga, para que
la próxima no invente una rama ni acabe colgada de la primera que le quedaba
a mano. Lo que falta SE MUESTRA, marcado como pendiente y con la cuenta por
rama ("2 de 3"): el menú es también el mapa de lo previsto, y un mapa que
solo se puede leer abriendo el código no le sirve a quien usa el script.

Los menús son datos —listas de `Opcion` y `Grupo`, ver `recorrer_menu`—, así
que añadir una función es una línea más en la rama que le toca, no otro
`elif` en una cadena que ya no cabe en pantalla.

EL ALCANCE DE LAS ACCIONES QUE ESCRIBEN
---------------------------------------
Todas pasan por `_elegir_alcance`: todos los cursos del origen, un periodo, o
UN SOLO CURSO pegando su URL (o su ID). Esa última vía resuelve el curso
contra Canvas en vez de buscarlo en el inventario —puede no estar en los
periodos 105/106, y probar sobre uno cualquiera es justamente el caso— y
avisa cuando lo pegado no es un aula máster activa, sin impedir la acción: es
la forma de ver el efecto real en Canvas antes de soltarlo sobre las mil
doscientas.

Trabajando sobre un periodo académico el menú añade un filtro por
CLASIFICACIÓN (cursos con NRC, sin ID SIS, otro formato...): en esos periodos
entran todos los cursos del término, y separar los que llevan NRC de lo que
comparte periodo sin serlo es lo que allí hace de filtro.

Y ahí las salvaguardas suben de tono, porque el error ya no se corrige
volviendo a copiar un aula: el aviso de estudiantes matriculados sale en los
DOS sentidos —en una semilla lo delicado es que Canvas rechace despublicar;
en un periodo, PUBLICAR es lo que le destapa el curso a gente matriculada— y
la ejecución real sobre cursos con estudiantes pide una segunda confirmación.

Todo sale de UNA sola descarga de cursos por corrida (se piden con include[]
para no gastar una petición por curso) y se guarda en data/03_aulas_master/.

LOS SIMULADORES (PLEXIN Y PEIBOX)
---------------------------------
Hay dos simuladores, y los dos son LTI: PLEXIN, que apunta a
apiplexin.poligran.edu.co, y PEIBOX ("Paibox lti prod"), que apunta a
peibox.poligran.edu.co. El censo los busca a la vez y dice cuál encontró.
Canvas deja huella de ella en sitios distintos y ninguno es "el" sitio, así
que se miran todos —herramienta instalada en el curso, ítems de módulo,
actividades con entrega por LTI y navegación del curso— y el informe dice en
cuál apareció: de eso depende qué hay que arreglar. Buscarla además dentro
del HTML de las páginas es opcional y se pregunta antes, porque Canvas no
devuelve el cuerpo en el listado y cuesta una llamada POR PÁGINA.

"Tenerlo" y "que el estudiante lo vea" van en columnas separadas: un ítem
despublicado, o una pestaña oculta, es un aula que SÍ tiene el simulador y
que NO lo muestra, y son dos arreglos distintos.

LOS E-BOOKS
-----------
No son una LTI: son un botón de HTML pegado dentro del cuerpo de una página,
con un enlace a ebooks.poligran.edu.co. Canvas no indexa eso, así que hay que
leer el HTML — lo mismo que en los simuladores sale carísimo.

Aquí sale barato porque solo viven en DOS páginas: "Inicio" y "Material de
trabajo". Se pide el listado de páginas (una llamada, y ahí vienen los
títulos) y solo se descarga el cuerpo de esas dos: ~3 llamadas por aula en
vez de ~26. Los títulos se comparan normalizados (sin tildes, sin la
numeración de delante) porque el mismo nombre aparece escrito de varias
formas, y el slug de la URL sirve de respaldo.

Un aula donde esas páginas no existan sale con
'paginas_esperadas_ausentes': ahí un "No tiene E-Book" no es concluyente y
no debe leerse como tal.

LA NAVEGACIÓN DEL CURSO
----------------------
Los ítems del menú lateral del aula (la pestaña "Navegación" de las
Configuraciones). Se habilitan y deshabilitan con PUT a
courses/:id/tabs/:tab_id, y hay tres cosas que Canvas hace y que no se
adivinan leyendo la API — están comprobadas contra la instancia y anotadas
junto al código:

- al volver a mostrar un ítem, el campo `hidden` DESAPARECE en vez de volver
  como `false`;
- `unused` no es un ítem deshabilitado sino una sección VACÍA, no se puede
  escribir, y por eso habilitarla se reporta como «sin efecto» en vez de
  como un cambio que no ocurrió;
- `home` y `settings` no se pueden administrar: Canvas responde 400.

Y el ítem se identifica por su NOMBRE, no por su id: el de las LTI lleva
pegado el id de la instalación y cambia entre aulas.

El ORDEN de los ítems se arregla aparte (ORDEN_CANONICO), y no toca la
visibilidad aunque Canvas admita las dos cosas en el mismo PUT: qué se ve y
en qué orden se ve son decisiones distintas. `position` INSERTA y desplaza
al resto, así que los ítems se colocan de arriba abajo uno a uno en vez de
mandarle a cada uno el número que ocupa en la lista. Los ítems que la lista
no nombra —SCORM entre ellos— quedan detrás conservando su orden.

GESTIÓN DE LTI: LAS QUE VIVEN DENTRO DE UN MÓDULO
-------------------------------------------------
Hay dos formas de montar una LTI en estas aulas y no se administran igual.
`Validación de módulo` (arriba) es una ACTIVIDAD, y su bloque es un grupo de
tareas. `LTI_Asistencia_Encuentros` —la de https://ltiasesorias.poligran.edu.co—
es un ÍTEM DE MÓDULO, y su bloque es un MÓDULO de Canvas.

Eso son dos objetos con su propio publicado/despublicado, y por eso son
cuatro interruptores y no dos: publicar/despublicar la LTI toca el ítem;
publicar/despublicar el bloque toca el módulo y NO arrastra al ítem
(`module[skip_content_tags]`, que es lo que manda la interfaz al elegir
"Publicar solo el módulo"). Ojo con la consecuencia práctica: un módulo
despublicado esconde su contenido aunque el ítem de dentro siga publicado.

El módulo se encuentra siguiendo al ítem, nunca por su nombre: se llama
`Asistencia` en unas aulas y `Asistencia de encuentros sincrónicos` en otras.

Sobre esa base se puede además CREAR la LTI donde falte (reutilizando el
bloque de asistencia que haya, o creando «Registro de asistencia» de primero,
con el bloque publicado y la LTI despublicada, que es como están las demás),
RENOMBRAR las dos cosas a los nombres acordados —hoy no los lleva ni una de
las 150 medidas— y ELIMINARLAS.

Renombrar es seguro por dos razones comprobadas: el título del ítem es
independiente del nombre de la herramienta, que vive en la CUENTA (el aula
ECA-51263-000000 ya tiene hoy un título distinto apuntando a la misma
herramienta), y nada aquí se busca por nombre, así que después de renombrar
se sigue encontrando todo igual.

ELIMINAR ES LO ÚNICO DE ESTE SCRIPT QUE NO SE DESHACE. Va con una segunda
confirmación, deja los ids de lo borrado en el informe para poder
reconstruirlo con «Crear», y se NIEGA a borrar un bloque que contenga algo
más que la LTI. Borrar el bloque se lleva la LTI dentro; al revés no se
puede, porque al bloque se llega siguiendo al ítem.

Y hay una tercera forma de borrar, la de ELIMINAR DUPLICADOS: cada aula debe
tener UNA sola LTI de asistencia, y en el censo de las 1227 hay 10 que la
tienen dos veces, en dos bloques distintos. Deja una y borra las demás con su
bloque. Cuál se queda se decide con una regla fija —la que esté en un bloque
con el nombre estándar si solo una lo está; si no, la de más arriba del
curso, y a igual posición la más antigua— para que la misma aula se resuelva
igual se corra cuando se corra. La publicación NO entra en el criterio.

EL SIMULADOR (PLEXIN) SE ADMINISTRA IGUAL, PERO NO SE MONTA IGUAL
-----------------------------------------------------------------
`PLEXIN` —la de apiplexin.poligran.edu.co— tiene la misma forma que la de
asistencia: ítem de módulo dentro de un bloque, y por eso comparte las once
operaciones sin duplicar una línea de motor. Lo que cambia es CÓMO NACE, y
son tres decisiones que viven en la propia declaración de la LTI
(`SIMULADOR_PLEXIN`) y no en constantes del módulo, justamente para que
añadir la segunda no cambiara el comportamiento de la primera:

  - nace PUBLICADA, y su bloque «Simuladores» también: el simulador no se
    prepara para abrirlo después, se entrega funcionando. La de asistencia
    nace despublicada dentro de un bloque publicado;
  - abre en PESTAÑA NUEVA (`module_item[new_tab]`): PLEXIN autentica contra
    su propio dominio y dentro del iframe de Canvas eso choca con las
    cookies de terceros. La de asistencia abre empotrada;
  - su bloque va en la POSICIÓN 2, detrás de `Registro de asistencia`. Los
    dos se crean arriba, y sin esto se pelearían por el primer puesto según
    el orden en que se corran las dos opciones del menú.

CUIDADO CON LOS DOS INFORMES QUE DICEN «SIMULADORES»
----------------------------------------------------
Hay dos y responden preguntas distintas, así que dan números distintos:

  - 📦 Contenidos › «Simuladores: dónde aparece PLEXIN (censo completo)» mira
    los CINCO sitios donde PLEXIN deja huella (herramienta instalada, ítem de
    módulo, actividad, navegación y HTML de páginas) e identifica por dominio
    O por nombre. Responde "¿dónde está?";
  - 🧰 Gestión de LTI › «Simuladores (PLEXIN)» mira SOLO ítems de módulo e
    identifica solo por URL. Responde "¿cómo está montado el bloque?", y es
    el único que escribe.

Consecuencia práctica que hay que tener presente: «Crear LTI de Simulador
donde falte» no ve el simulador puesto como actividad ni como pestaña de
navegación, así que en un aula que lo tenga por esa vía creará además el ítem
de módulo. Antes del lote conviene pasar el censo de 📦 Contenidos.

Requisitos:
- pip install requests pandas openpyxl colorama
- Variable de entorno ACCESS_TOKEN configurada
"""

# Las anotaciones se evalúan de forma diferida. Sin esto, una función que
# menciona en su firma una clase declarada más abajo (HerramientaLTI, que vive
# junto a su herramienta y no arriba del todo) revienta al importar el módulo.
from __future__ import annotations

import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote
from typing import (Any, Callable, Dict, Iterator, List, Optional, Protocol,
                    Sequence, Tuple, Union)

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from canvas_toolkit.io_utils import carpeta_script
from canvas_toolkit import CanvasAPIError, CanvasClient, config
from canvas_toolkit.asignaturas import PATRON_SIS_CURSO
from canvas_toolkit.docencia import consultar_docencia
from canvas_toolkit.cli import (
    a_fecha_local, confirmar, contar as _n, elegir_opcion,
    listar_cursos_por_termino, pedir_cursos_por_id, preguntar_modo,
    seleccionar_periodos, titulo,
)
from canvas_toolkit.io_utils import backup_file, generate_timestamp, get_output_dir
from canvas_toolkit.terms import TermsFileNoEncontrado, cargar_terms

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
OUTPUT_DIR = get_output_dir(__file__)

# Los periodos de Canvas donde viven las aulas máster. Son IDs de término,
# no subcuentas. Se pueden cambiar con AULAS_MASTER_TERM_IDS ("105,106") sin
# tocar el código: si mañana se abre un tercer periodo semilla, el script no
# tiene que volver a editarse ni desplegarse.
TERMS_POR_DEFECTO = (105, 106)

# Lo que se pide de más en la misma llamada que lista los cursos. Sin esto,
# saber cuántos estudiantes o qué docentes tiene cada aula costaría una
# petición por curso, y son cientos.
INCLUDES = ("term", "total_students", "teachers", "account_name", "concluded")

# El ID SIS de un aula máster: código de materia + el sufijo obligatorio.
# El código se deja variable (`[A-Za-z]+-\d+`) y no clavado a 16 caracteres:
# la longitud del prefijo de programa cambia entre facultades, y atarse al
# total dejaría fuera aulas correctas. Mismo criterio que
# canvas_toolkit.asignaturas.PATRON_CODIGO.
SUFIJO_MASTER = "-000000"
PATRON_AULA_MASTER = re.compile(r"^(?P<codigo>[A-Za-z]+-\d+)-000000$")

# El dígito que sigue al guion del código clasifica la materia, y cada nivel
# tiene su periodo. Se mapean por separado para poder CONTRASTARLOS: es la
# discrepancia entre los dos lo que señala un aula mal ubicada.
NIVEL_POR_DIGITO = {"4": "Pregrado", "5": "Posgrado"}
NIVEL_POR_PERIODO = {"105": "Pregrado", "106": "Posgrado"}

PATRON_DIGITO_NIVEL = re.compile(r"^[A-Za-z]+-(\d)")

CLASIF_ACTIVA = "Aula máster activa"
CLASIF_SIN_SIS = "Sin ID SIS"
CLASIF_SUFIJO_IRREGULAR = "Termina en -000000, código irregular"
CLASIF_CURSO_NRC = "Curso con NRC (no es aula máster)"
CLASIF_OTRO = "ID SIS con otro formato"

# El orden en que se cuentan en el resumen; también el orden en que se leen.
CLASIFICACIONES = (CLASIF_ACTIVA, CLASIF_SUFIJO_IRREGULAR, CLASIF_CURSO_NRC,
                   CLASIF_SIN_SIS, CLASIF_OTRO)

ESTADOS = {
    "available": "Publicado",
    "unpublished": "Sin publicar",
    "completed": "Concluido",
    "claimed": "En preparación",
    "created": "Creado",
    "deleted": "Eliminado",
}

COLUMNAS = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia",
    "nivel", "nivel_coherente", "clasificacion", "es_aula_master",
    "nombre_curso", "codigo_curso", "estado", "blueprint", "estudiantes",
    "docentes", "subcuenta_id", "subcuenta", "creado", "inicio", "fin", "url",
]

COLUMNAS_DUPLICADOS = ["codigo_materia", "cursos", "periodos", "sis_ids", "urls"]


# ── Clasificación por ID SIS ─────────────────────────────────────────────

def clasificar(sis_id: Optional[str]) -> Tuple[str, str]:
    """(clasificación, código de materia) de un curso según su ID SIS.

    El código sale vacío cuando no se puede leer con confianza: de un ID SIS
    con formato desconocido se puede adivinar un prefijo, pero un código
    adivinado se emparejaría después con cursos que no son suyos.
    """
    sis_id = str(sis_id or "").strip()
    if not sis_id:
        return CLASIF_SIN_SIS, ""

    aula = PATRON_AULA_MASTER.match(sis_id)
    if aula:
        return CLASIF_ACTIVA, aula.group("codigo").upper()

    # Termina bien pero el código no cumple: un dedazo en el ID SIS
    # ("TIC52650-000000") deja el aula fuera de todos los procesos que la
    # buscan por código, así que se reporta aparte y no como "otro formato".
    if sis_id.endswith(SUFIJO_MASTER):
        return CLASIF_SUFIJO_IRREGULAR, ""

    curso = PATRON_SIS_CURSO.match(sis_id)
    if curso:
        return CLASIF_CURSO_NRC, curso.group("codigo").upper()

    return CLASIF_OTRO, ""


def nivel_de(codigo: Optional[str]) -> str:
    """Pregrado / Posgrado según el dígito que sigue al guion del código.

    Vacío cuando el código no permite decidirlo: en los datos reales hay
    aulas como `MV-2324-000000`, que no es ni lo uno ni lo otro. Un nivel
    adivinado sería peor que ninguno — la comprobación de coherencia lo daría
    por bueno y el aula mal ubicada dejaría de aparecer.
    """
    coincidencia = PATRON_DIGITO_NIVEL.match(str(codigo or "").strip())
    return NIVEL_POR_DIGITO.get(coincidencia.group(1), "") if coincidencia else ""


def coherencia_nivel(nivel: str, term_id: str) -> str:
    """'Sí'/'No' según el nivel del código concuerde con el periodo que lo aloja.

    Vacío cuando no hay con qué comparar (código sin nivel legible, o un
    periodo que no está en NIVEL_POR_PERIODO porque se pasó por
    AULAS_MASTER_TERM_IDS): lo que no se pudo evaluar no se marca como
    incumplimiento.
    """
    esperado = NIVEL_POR_PERIODO.get(str(term_id))
    if not esperado or not nivel:
        return ""
    return "Sí" if nivel == esperado else "No"


# ── Descarga ─────────────────────────────────────────────────────────────

def terms_configurados() -> List[str]:
    """Los IDs de término a inventariar, del entorno o los de por defecto."""
    crudo = os.getenv("AULAS_MASTER_TERM_IDS", "")
    ids = [t.strip() for t in crudo.replace(";", ",").split(",") if t.strip()]
    return ids or [str(t) for t in TERMS_POR_DEFECTO]


def _host_canvas() -> str:
    """La URL de la instancia sin /api/v1/, para los enlaces del informe."""
    base = str(config.CANVAS_API_URL or "").rstrip("/")
    sufijo = "/api/v1"
    return base[: -len(sufijo)] if base.endswith(sufijo) else base


def _fecha(iso: Optional[str]) -> str:
    """Timestamp de Canvas (UTC) -> 'YYYY-MM-DD HH:MM' en hora de Colombia."""
    try:
        fecha = a_fecha_local(iso)
    except (ValueError, TypeError):
        return str(iso or "")
    return fecha.strftime("%Y-%m-%d %H:%M") if fecha else ""


def _publicado_o_no(publicado: bool, femenino: bool = False) -> str:
    """Para los avisos del menú, donde «Sí»/«No» sueltos no dicen de qué.

    `femenino` porque el mismo estado se dice de «la LTI» y de «el bloque».
    """
    terminacion = "a" if femenino else "o"
    return (f"publicad{terminacion}" if publicado
            else f"despublicad{terminacion}")


def _booleano(valor: Any) -> str:
    """'Sí'/'No', o vacío si Canvas no devolvió el campo.

    El vacío no es cosmético: `blueprint` no viene en todas las respuestas, y
    mostrar "No" cuando en realidad no se sabe convertiría un dato ausente en
    una afirmación falsa.
    """
    if valor is None:
        return ""
    return "Sí" if valor else "No"


def _docentes(curso: dict) -> str:
    """Los docentes que trae el include, en una celda."""
    nombres = [str(d.get("display_name") or d.get("name") or "").strip()
               for d in (curso.get("teachers") or [])]
    return "; ".join(n for n in nombres if n)


def fila_de_curso(curso: dict, term_id: str, periodo: str) -> dict:
    """Un curso de Canvas como fila del informe, ya clasificado."""
    clasificacion, codigo = clasificar(curso.get("sis_course_id"))
    estado_crudo = str(curso.get("workflow_state") or "").strip()
    nivel = nivel_de(codigo)
    return {
        "periodo_id": term_id,
        "periodo": periodo,
        "curso_id": curso.get("id"),
        "sis_id": str(curso.get("sis_course_id") or "").strip(),
        "codigo_materia": codigo,
        "nivel": nivel,
        "nivel_coherente": coherencia_nivel(nivel, term_id),
        "clasificacion": clasificacion,
        "es_aula_master": "Sí" if clasificacion == CLASIF_ACTIVA else "No",
        "nombre_curso": str(curso.get("name") or "").strip(),
        "codigo_curso": str(curso.get("course_code") or "").strip(),
        "estado": ESTADOS.get(estado_crudo, estado_crudo),
        "blueprint": _booleano(curso.get("blueprint")),
        "estudiantes": curso.get("total_students"),
        "docentes": _docentes(curso),
        # El ID va aparte del nombre porque son para cosas distintas: el
        # nombre se lee, el ID es lo único que sirve para MOVER el aula
        # (course[account_id]) y para saber si ya está donde debería.
        "subcuenta_id": curso.get("account_id"),
        "subcuenta": str(curso.get("account_name") or "").strip(),
        "creado": _fecha(curso.get("created_at")),
        "inicio": _fecha(curso.get("start_at")),
        "fin": _fecha(curso.get("end_at")),
        "url": f"{_host_canvas()}/courses/{curso.get('id')}",
    }


def nombre_periodo(client: CanvasClient, term_id: str, cursos: Sequence[dict]) -> str:
    """El nombre del periodo: del include de los cursos, y si el periodo está
    vacío, preguntándoselo a Canvas. Como último recurso, 'term-105'."""
    for curso in cursos:
        nombre = str((curso.get("term") or {}).get("name") or "").strip()
        if nombre:
            return nombre

    termino = client.get(f"accounts/{ACCOUNT_ID}/terms/{term_id}",
                         operation=f"Nombre del periodo {term_id}")
    if isinstance(termino, dict) and termino.get("name"):
        return str(termino["name"]).strip()
    return f"term-{term_id}"


@dataclass
class Inventario:
    """El censo de una corrida: las filas y los periodos de los que salieron.

    `solo_master` dice de qué universo salieron (ver `Origen`): de los periodos
    semilla 105/106, donde lo que interesa son las aulas bien codificadas, o de
    periodos académicos, donde los cursos llevan NRC y no hay ninguna aula
    activa que filtrar. Viaja con los datos y no como parámetro suelto porque
    las acciones ya reciben el inventario, y un flag que se pasa aparte se
    acaba olvidando justo en la llamada que importa.
    """
    filas: List[dict] = field(default_factory=list)
    periodos: Dict[str, str] = field(default_factory=dict)  # term_id -> nombre
    solo_master: bool = True

    @property
    def activas(self) -> List[dict]:
        return [f for f in self.filas if f["clasificacion"] == CLASIF_ACTIVA]

    @property
    def objetivo(self) -> List[dict]:
        """Los cursos sobre los que actúan las acciones que escriben.

        Es el reemplazo de `activas` al principio de cada `ejecutar_*`: en las
        aulas máster devuelve exactamente lo de antes, y en un periodo
        académico devuelve todos los cursos del término.
        """
        return self.activas if self.solo_master else self.filas

    @property
    def etiqueta_objetivo(self) -> Tuple[str, str]:
        """(singular, plural) de lo que se está tocando, para los mensajes."""
        return ("aula máster activa", "aulas máster activas") if self.solo_master \
            else ("curso", "cursos")

    @property
    def en_periodo_equivocado(self) -> List[dict]:
        """Las aulas máster activas cuyo nivel no concuerda con su periodo.

        Se acota a las activas a propósito. La regla del nivel es una regla
        SOBRE las aulas máster: que un curso con NRC esté alojado en un
        periodo semilla ya es un defecto distinto, y lo reporta
        `clasificacion`. Mezclarlos llenaría la hoja de filas que se arreglan
        de otra manera.

        Y solo las que se pudieron evaluar: `nivel_coherente` vacío significa
        "no había con qué comparar", que no es lo mismo que "no cumple".
        """
        return [f for f in self.activas if f["nivel_coherente"] == "No"]

    def por_clasificacion(self, filas: Optional[Sequence[dict]] = None) -> Dict[str, int]:
        filas = self.filas if filas is None else filas
        conteo = {c: 0 for c in CLASIFICACIONES}
        for fila in filas:
            conteo[fila["clasificacion"]] = conteo.get(fila["clasificacion"], 0) + 1
        return conteo


def descargar(client: CanvasClient, term_ids: Sequence[str],
              solo_master: bool = True) -> Inventario:
    """Los cursos de cada periodo, clasificados. Una llamada paginada por periodo.

    `solo_master` no cambia lo que se descarga —siempre son todos los cursos
    del término— sino cómo se lee después: ver `Inventario.objetivo`.
    """
    inventario = Inventario(solo_master=solo_master)
    for term_id in term_ids:
        print(Fore.WHITE + f"\n📥 Periodo {term_id}: listando cursos…")
        cursos = listar_cursos_por_termino(client, term_id, ACCOUNT_ID, include=INCLUDES)
        periodo = nombre_periodo(client, term_id, cursos)
        inventario.periodos[str(term_id)] = periodo

        filas = [fila_de_curso(c, str(term_id), periodo) for c in cursos]
        inventario.filas.extend(filas)

        activas = sum(1 for f in filas if f["clasificacion"] == CLASIF_ACTIVA)
        # En un periodo académico contar aulas activas no dice nada (son cero
        # por definición: sus cursos llevan NRC), así que se informa de lo que
        # sí importa allí — cuántos cursos con NRC trae el periodo.
        if solo_master:
            detalle = _n(activas, "aula máster activa", "aulas máster activas")
        else:
            con_nrc = sum(1 for f in filas if f["clasificacion"] == CLASIF_CURSO_NRC)
            detalle = f"{_n(con_nrc, 'curso')} con NRC"
        print(Fore.GREEN + f"   ✅ {periodo} — {_n(len(filas), 'curso')}, {detalle}")
    return inventario


# ── Escritura de los informes ────────────────────────────────────────────

@contextmanager
def _excel(path: Path):
    """ExcelWriter que nunca deja un informe a medias en la carpeta.

    openpyxl guarda lo escrito al cerrar el writer, así que un Ctrl+C a mitad
    de las hojas dejaba un .xlsx con solo algunas y con pinta de completo. Se
    escribe en un temporal y se renombra cuando están todas.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    parcial = path.with_name(path.name + ".parcial")
    try:
        with pd.ExcelWriter(parcial, engine="openpyxl") as writer:
            yield writer
        parcial.replace(path)
    except BaseException:
        parcial.unlink(missing_ok=True)
        raise


def _a_dataframe(filas: Sequence[dict], columnas: Sequence[str]) -> pd.DataFrame:
    """DataFrame que conserva sus columnas aunque no haya ni una fila.

    Con una lista vacía pandas devuelve un DataFrame sin columnas y cualquier
    df["columna"] posterior revienta con KeyError. Pasa cuando un periodo no
    tiene aulas activas.
    """
    return (pd.DataFrame(list(filas))[list(columnas)] if filas
            else pd.DataFrame(columns=list(columnas)))


def _hoja(writer, nombre: str, filas: Sequence[dict],
          columnas: Sequence[str]) -> None:
    """Escribe una hoja SIEMPRE, vacía con encabezados si no hay filas.

    Que una hoja desaparezca en las corridas sin datos rompe cualquier consumo
    automático del Excel, y justo la hoja vacía es la que informa de que no
    hubo hallazgos — no la ausencia de la hoja."""
    _a_dataframe(filas, columnas).to_excel(writer, sheet_name=nombre, index=False)


def duplicados_por_codigo(activas: Sequence[dict]) -> List[dict]:
    """Códigos de materia con más de un aula máster activa.

    Cada materia debería tener UNA semilla. Dos aulas con el mismo código
    —una por periodo, o dos en el mismo— significa que quien copie contenido
    a los NRC puede tomar la equivocada, y las dos se ven igual de válidas.
    """
    por_codigo: Dict[str, List[dict]] = {}
    for fila in activas:
        por_codigo.setdefault(fila["codigo_materia"], []).append(fila)

    duplicados = []
    for codigo, filas in sorted(por_codigo.items()):
        if len(filas) < 2:
            continue
        duplicados.append({
            "codigo_materia": codigo,
            "cursos": len(filas),
            "periodos": "; ".join(sorted({f["periodo_id"] for f in filas})),
            "sis_ids": "; ".join(f["sis_id"] for f in filas),
            "urls": "; ".join(f["url"] for f in filas),
        })
    return duplicados


def _resumen_inventario(inventario: Inventario) -> List[dict]:
    """Una fila por periodo con el conteo de cada clasificación, más el total."""
    def _fila(clave, etiqueta, del_periodo, nivel_esperado):
        return {"periodo_id": clave, "periodo": etiqueta,
                "nivel_esperado": nivel_esperado,
                "total_cursos": len(del_periodo),
                **inventario.por_clasificacion(del_periodo),
                # Solo las activas, para que el número cuadre con las filas de
                # la hoja 'Periodo_Equivocado' (ver Inventario.en_periodo_equivocado).
                "en_periodo_equivocado": sum(
                    1 for f in del_periodo
                    if f["clasificacion"] == CLASIF_ACTIVA and f["nivel_coherente"] == "No")}

    filas = [_fila(term_id, periodo,
                   [f for f in inventario.filas if f["periodo_id"] == term_id],
                   NIVEL_POR_PERIODO.get(str(term_id), ""))
             for term_id, periodo in inventario.periodos.items()]

    filas.append(_fila("TOTAL", "", inventario.filas, ""))
    return filas


def generar_inventario_completo(inventario: Inventario) -> Path:
    """Informe 1: todos los cursos alojados en los periodos, clasificados."""
    activas = inventario.activas
    inactivas = [f for f in inventario.filas if f["clasificacion"] != CLASIF_ACTIVA]
    resumen = _resumen_inventario(inventario)
    columnas_resumen = ["periodo_id", "periodo", "nivel_esperado", "total_cursos",
                        *CLASIFICACIONES, "en_periodo_equivocado"]

    path = OUTPUT_DIR / f"inventario_aulas_master_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, columnas_resumen)
        _hoja(writer, "Todos_los_cursos", inventario.filas, COLUMNAS)
        _hoja(writer, "Aulas_Master_Activas", activas, COLUMNAS)
        _hoja(writer, "No_Son_Aulas_Master", inactivas, COLUMNAS)
        _hoja(writer, "Codigos_Duplicados", duplicados_por_codigo(activas),
              COLUMNAS_DUPLICADOS)
        _hoja(writer, "Periodo_Equivocado", inventario.en_periodo_equivocado, COLUMNAS)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(inventario.filas), 'curso')} en total · "
                       f"{_n(len(activas), 'aula máster activa', 'aulas máster activas')} · "
                       f"{_n(len(inactivas), 'curso', 'cursos')} que no lo son")
    _avisar_hallazgos(inventario)
    return path


def _avisar_hallazgos(inventario: Inventario) -> None:
    """Los incumplimientos, en la consola y no solo enterrados en una hoja.

    Son las dos reglas duras del catálogo —un código, una semilla; cada nivel
    en su periodo—, y si solo salieran dentro del Excel nadie las vería hasta
    abrirlo y buscar la hoja correcta.
    """
    duplicados = duplicados_por_codigo(inventario.activas)
    if duplicados:
        print(Fore.RED + f"   ⚠️  {_n(len(duplicados), 'código de materia repetido', 'códigos de materia repetidos')}"
                         f" (hoja 'Codigos_Duplicados'): cada materia debe tener UNA sola aula")
    mal_ubicadas = inventario.en_periodo_equivocado
    if mal_ubicadas:
        print(Fore.RED + f"   ⚠️  {_n(len(mal_ubicadas), 'aula', 'aulas')} en el periodo equivocado"
                         f" (hoja 'Periodo_Equivocado'): el nivel del código no concuerda con el periodo")
    if not duplicados and not mal_ubicadas:
        print(Fore.GREEN + "   ✔️  Sin códigos repetidos ni aulas en el periodo equivocado.")


def generar_informe_activas(inventario: Inventario) -> Path:
    """Informe 2: solo las aulas máster que cumplen la codificación."""
    activas = inventario.activas

    def _fila(clave, etiqueta, del_periodo, nivel_esperado):
        return {
            "periodo_id": clave,
            "periodo": etiqueta,
            "nivel_esperado": nivel_esperado,
            "aulas_master_activas": len(del_periodo),
            "publicadas": sum(1 for f in del_periodo if f["estado"] == "Publicado"),
            "sin_publicar": sum(1 for f in del_periodo if f["estado"] == "Sin publicar"),
            "otros_estados": sum(1 for f in del_periodo
                                 if f["estado"] not in ("Publicado", "Sin publicar")),
            "codigos_distintos": len({f["codigo_materia"] for f in del_periodo}),
            "en_periodo_equivocado": sum(1 for f in del_periodo
                                         if f["nivel_coherente"] == "No"),
        }

    resumen = [_fila(term_id, periodo,
                     [f for f in activas if f["periodo_id"] == term_id],
                     NIVEL_POR_PERIODO.get(str(term_id), ""))
               for term_id, periodo in inventario.periodos.items()]
    resumen.append(_fila("TOTAL", "", activas, ""))

    columnas_resumen = ["periodo_id", "periodo", "nivel_esperado",
                        "aulas_master_activas", "publicadas", "sin_publicar",
                        "otros_estados", "codigos_distintos", "en_periodo_equivocado"]

    ordenadas = sorted(activas, key=lambda f: (f["codigo_materia"], f["periodo_id"]))

    path = OUTPUT_DIR / f"aulas_master_activas_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, columnas_resumen)
        _hoja(writer, "Aulas_Master_Activas", ordenadas, COLUMNAS)
        _hoja(writer, "Codigos_Duplicados", duplicados_por_codigo(activas),
              COLUMNAS_DUPLICADOS)
        _hoja(writer, "Periodo_Equivocado", inventario.en_periodo_equivocado, COLUMNAS)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(activas), 'aula máster activa', 'aulas máster activas')} "
                       f"en {_n(len(inventario.periodos), 'periodo')}")
    _avisar_hallazgos(inventario)
    return path


# ── Inventario de contenidos: dónde aparece PLEXIN (censo completo) ──────
#
# NO CONFUNDIR con `Gestión de LTI › Simuladores (PLEXIN)`, más abajo. Este
# informe es el CENSO: mira los cinco sitios donde PLEXIN deja huella y
# responde "¿dónde está?". El otro ADMINISTRA un solo sitio —el ítem de
# módulo— y responde "¿cómo está montado el bloque de simuladores?".
#
# Dan números distintos a propósito, y por eso los dos encabezados lo dicen:
# este identifica por dominio O por nombre y cuenta actividades, pestañas y
# HTML; el otro identifica solo por URL y solo mira ítems de módulo.
#
# El simulador se instala como una LTI llamada PLEXIN que apunta a
# apiplexin.poligran.edu.co. En Canvas eso deja huella en sitios distintos, y
# ninguno es "el" sitio: la herramienta puede estar instalada en el curso, y
# además colocada como ítem de módulo, como actividad, en la navegación, o
# embebida a mano en el HTML de una página. Se miran todos y se reporta dónde
# apareció cada uno, porque de eso depende qué hay que arreglar.

DOMINIO_PLEXIN = "apiplexin.poligran.edu.co"
NOMBRE_PLEXIN = "plexin"

# PEIBOX es el otro simulador y deja huella en los mismos sitios. En los
# cursos aparece como ítem de módulo "Paibox lti prod" → peibox.poligran.edu.co
# (curso 101570): el nombre visible viene escrito "Paibox", así que se aceptan
# las dos grafías.
DOMINIO_PEIBOX = "peibox.poligran.edu.co"
NOMBRES_PEIBOX = ("peibox", "paibox")


@dataclass(frozen=True)
class SimuladorCenso:
    """Un simulador que el censo sabe reconocer, por dominio o por nombre."""
    nombre: str
    dominio: str
    nombres: Tuple[str, ...]

    def reconoce(self, *textos: Any) -> bool:
        for texto in textos:
            minusculas = str(texto or "").lower()
            if self.dominio in minusculas or any(n in minusculas for n in self.nombres):
                return True
        return False


PLEXIN = SimuladorCenso("PLEXIN", DOMINIO_PLEXIN, (NOMBRE_PLEXIN,))
PEIBOX = SimuladorCenso("PEIBOX", DOMINIO_PEIBOX, NOMBRES_PEIBOX)
SIMULADORES_CENSO: Tuple[SimuladorCenso, ...] = (PLEXIN, PEIBOX)

# Se compara por DOMINIO y no por la URL completa
# (…/ApiPlexin/Auth/AuthorizationCanvas): la ruta cambia entre instalaciones y
# atarse a ella daría "no lo tiene" en aulas que sí lo tienen. Las URLs
# encontradas se reportan tal cual, para poder confirmar cuál se usa de verdad.

TIPO_HERRAMIENTA = "Herramienta instalada"
TIPO_ITEM_MODULO = "Ítem de módulo"
TIPO_ACTIVIDAD = "Actividad"
TIPO_NAVEGACION = "Navegación del curso"
TIPO_PAGINA = "HTML de una página"

COLUMNAS_SIMULADORES = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "profesor", "correo_profesor", "estudiantes_activos",
    "estado", "tiene_simulador", "simuladores", "simuladores_publicados",
    "tiene_plexin", "plexin_publicado", "plexin_visible",
    "tiene_peibox", "peibox_publicado", "peibox_visible",
    "visible_estudiantes", "donde_aparece", "herramienta_instalada", "items_modulo", "items_publicados",
    "actividades", "actividades_publicadas", "en_navegacion", "paginas_html",
    "urls_detectadas", "revision_incompleta", "url",
]

COLUMNAS_HALLAZGOS = [
    "sis_id", "codigo_materia", "curso_id", "nombre_curso", "simulador", "tipo", "titulo",
    "publicado", "donde", "url_lti", "url",
]

COLUMNAS_ERRORES = ["sis_id", "curso_id", "nombre_curso", "error"]

# Timeout más largo que el del cliente por defecto (10s): este barrido pide
# módulos, actividades y a veces decenas de páginas por curso, y son los
# listados grandes los que vencen. Cada vencimiento cuesta cinco reintentos
# con backoff, así que salir barato aquí sale caro en total.
TIMEOUT_HTTP = 30

HILOS_POR_DEFECTO = 6


def _hilos() -> int:
    """Cursos en paralelo. Se comparte CANVAS_HILOS con el informe de
    actividades: la cuota de la API es única para el token, así que el número
    que funciona allí funciona aquí."""
    try:
        valor = int(os.getenv("CANVAS_HILOS", HILOS_POR_DEFECTO))
    except ValueError:
        return HILOS_POR_DEFECTO
    return max(1, valor)


def es_plexin(*textos: Any) -> bool:
    """True si alguno de los textos delata a PLEXIN, por nombre o por dominio.

    Basta con que uno acierte: el nombre pilla la herramienta y el ítem que
    alguien tituló "PLEXIN", y el dominio pilla la URL aunque le hayan puesto
    otro nombre visible ("Simulador", "Laboratorio virtual").
    """
    return PLEXIN.reconoce(*textos)


def simulador_de(*textos: Any) -> str:
    """El nombre del simulador que delatan los textos (PLEXIN, PEIBOX), o "".

    Un mismo ítem no lanza dos simuladores, así que gana el primero que
    acierte; el orden de SIMULADORES_CENSO solo importa en ese caso absurdo.
    """
    for simulador in SIMULADORES_CENSO:
        if simulador.reconoce(*textos):
            return simulador.nombre
    return ""


@dataclass(frozen=True)
class Hallazgo:
    """Un sitio concreto de un curso donde aparece un simulador."""
    tipo: str
    titulo: str = ""
    url_lti: str = ""
    # "Sí"/"No" donde Canvas tiene ese concepto; vacío donde no aplica (una
    # herramienta instalada no se publica, se coloca).
    publicado: str = ""
    donde: str = ""
    # Qué simulador es (PLEXIN, PEIBOX). Vacío en los hallazgos que no son de
    # simuladores, como los E-Books.
    simulador: str = ""


@dataclass
class RevisionCurso:
    """Lo encontrado en un curso y lo que no se pudo mirar.

    Los avisos importan tanto como los hallazgos: sin ellos, un curso donde
    la API negó el permiso para leer los módulos se leería como "no tiene
    simulador", que es exactamente la conclusión contraria a la verdad.
    """
    aula: dict
    hallazgos: List[Hallazgo] = field(default_factory=list)
    avisos: List[str] = field(default_factory=list)
    # Qué se miró, qué se esperaba encontrar y no estaba, y hasta dónde se
    # llegó a mirar. Lo usa el inventario de E-Books, donde el "No" solo vale
    # si las páginas donde debía estar el recurso existen de verdad, y donde
    # una misma corrida puede revisar unas aulas a fondo y otras no.
    revisadas: List[str] = field(default_factory=list)
    ausentes: List[str] = field(default_factory=list)
    alcance: str = ""
    # Profesor, correo y estudiantes activos (canvas_toolkit.docencia). Solo
    # lo llena el censo de simuladores; vacío si no se pidió o falló.
    docencia: Dict[str, Any] = field(default_factory=dict)

    def de_tipo(self, tipo: str) -> List[Hallazgo]:
        return [h for h in self.hallazgos if h.tipo == tipo]


def _sondear(revision: RevisionCurso, descripcion: str,
             sonda: Callable[[], List[Hallazgo]]) -> None:
    """Ejecuta una sonda y guarda lo que encuentre, aislando sus fallos.

    Cada sitio donde se busca va por separado a propósito: que `tabs` devuelva
    403 en un curso no debe borrar lo que sí se encontró en sus módulos. El
    fallo queda anotado en `avisos` y acaba en la columna
    'revision_incompleta', para que un "No" por falta de permisos nunca se
    confunda con un "No" de verdad.
    """
    try:
        revision.hallazgos.extend(sonda())
    except CanvasAPIError as e:
        revision.avisos.append(f"{descripcion}: {e.status_code or 'sin respuesta'}")
    except Exception as e:  # noqa: BLE001 — una sonda rota no invalida el resto
        revision.avisos.append(f"{descripcion}: {type(e).__name__}")


def _buscar_en_herramientas(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La LTI instalada EN el curso.

    No se pide `include_parents`: una herramienta instalada en la cuenta sale
    en los mil doscientos cursos y no distinguiría nada. Lo que interesa aquí
    es la instalación propia del aula.
    """
    herramientas = client.paginate(
        f"courses/{course_id}/external_tools", params={"per_page": 100},
        operation=f"Herramientas del curso {course_id}")
    hallazgos = []
    for h in herramientas:
        simulador = simulador_de(h.get("name"), h.get("url"), h.get("domain"))
        if not simulador:
            continue
        hallazgos.append(Hallazgo(tipo=TIPO_HERRAMIENTA,
                                  titulo=str(h.get("name") or "").strip(),
                                  url_lti=str(h.get("url") or h.get("domain") or "").strip(),
                                  simulador=simulador))
    return hallazgos


def _items_de_modulos(client: CanvasClient, course_id: Any) -> Iterator[Tuple[dict, dict]]:
    """(módulo, ítem) de todos los módulos del curso.

    Canvas omite la clave 'items' cuando el módulo tiene demasiados; en ese
    caso hay que pedirlos aparte o se perderían justo los módulos más
    cargados, que son los que más probabilidades tienen de traer el simulador.
    """
    modulos = client.paginate(f"courses/{course_id}/modules",
                              params={"include[]": ["items"], "per_page": 100},
                              operation=f"Módulos del curso {course_id}")
    for modulo in modulos:
        items = modulo.get("items")
        if items is None and modulo.get("items_count"):
            items = client.paginate(
                f"courses/{course_id}/modules/{modulo['id']}/items",
                params={"per_page": 100},
                operation=f"Ítems del módulo {modulo['id']}")
        for item in items or []:
            yield modulo, item


def _buscar_en_modulos(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """Los ítems de módulo que lanzan la LTI. Aquí es donde vive el
    publicado/despublicado que se ve en la interfaz."""
    hallazgos = []
    for modulo, item in _items_de_modulos(client, course_id):
        if str(item.get("type") or "") != "ExternalTool":
            continue
        simulador = simulador_de(item.get("title"), item.get("external_url"))
        if not simulador:
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_ITEM_MODULO,
            titulo=str(item.get("title") or "").strip(),
            url_lti=str(item.get("external_url") or "").strip(),
            publicado=_booleano(item.get("published")),
            donde=str(modulo.get("name") or "").strip(),
            simulador=simulador))
    return hallazgos


def _buscar_en_actividades(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """Las actividades cuya entrega es la propia LTI (submission_types
    external_tool)."""
    actividades = client.paginate(
        f"courses/{course_id}/assignments", params={"per_page": 100},
        operation=f"Actividades del curso {course_id}")
    hallazgos = []
    for actividad in actividades:
        if "external_tool" not in (actividad.get("submission_types") or []):
            continue
        url_lti = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "").strip()
        simulador = simulador_de(actividad.get("name"), url_lti)
        if not simulador:
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_ACTIVIDAD,
            titulo=str(actividad.get("name") or "").strip(),
            url_lti=url_lti,
            publicado=_booleano(actividad.get("published")),
            simulador=simulador))
    return hallazgos


def _buscar_en_navegacion(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La pestaña de la navegación del curso.

    Aquí "publicado" es `hidden`: una pestaña oculta existe pero el estudiante
    no la ve, que es el mismo efecto práctico que despublicarla.
    """
    tabs = client.get(f"courses/{course_id}/tabs",
                      operation=f"Navegación del curso {course_id}") or []
    hallazgos = []
    for tab in tabs:
        simulador = simulador_de(tab.get("label"), tab.get("url"))
        if not simulador:
            continue
        hallazgos.append(Hallazgo(
            tipo=TIPO_NAVEGACION,
            titulo=str(tab.get("label") or "").strip(),
            url_lti=str(tab.get("url") or tab.get("html_url") or "").strip(),
            publicado="No" if tab.get("hidden") else "Sí",
            simulador=simulador))
    return hallazgos


def _buscar_en_paginas(client: CanvasClient, course_id: Any) -> List[Hallazgo]:
    """La URL embebida a mano en el HTML de una página.

    Es la sonda CARA: el listado de páginas no devuelve el cuerpo, así que hay
    que pedir cada página por separado — una llamada por página, decenas por
    curso. Por eso es opcional y no entra en el barrido normal.
    """
    paginas = client.paginate(f"courses/{course_id}/pages", params={"per_page": 100},
                              operation=f"Páginas del curso {course_id}")
    hallazgos = []
    for pagina in paginas:
        url_pagina = str(pagina.get("url") or "").strip()
        if not url_pagina:
            continue
        detalle = client.get(f"courses/{course_id}/pages/{url_pagina}",
                             operation=f"Página {url_pagina} del curso {course_id}")
        if not isinstance(detalle, dict):
            continue
        # Solo el dominio: en el cuerpo de una página, la palabra "plexin"
        # suelta puede ser texto que alguien escribió, no un simulador.
        cuerpo = str(detalle.get("body") or "").lower()
        for simulador in SIMULADORES_CENSO:
            if simulador.dominio not in cuerpo:
                continue
            hallazgos.append(Hallazgo(
                tipo=TIPO_PAGINA,
                titulo=str(detalle.get("title") or url_pagina).strip(),
                url_lti=simulador.dominio,
                publicado=_booleano(detalle.get("published")),
                donde=url_pagina,
                simulador=simulador.nombre))
    return hallazgos


def revisar_simulador(client: CanvasClient, aula: dict,
                      revisar_paginas: bool = False,
                      incluir_docencia: bool = False) -> RevisionCurso:
    """Busca los simuladores (PLEXIN, PEIBOX) en un aula, sitio por sitio.

    Con `incluir_docencia` pide además profesor, correo y estudiantes activos
    (dos llamadas más por curso). Si eso falla, el curso se sigue revisando y
    el fallo queda en 'revision_incompleta'.
    """
    revision = RevisionCurso(aula=aula)
    course_id = aula["curso_id"]

    if incluir_docencia:
        try:
            revision.docencia = consultar_docencia(client, course_id).como_columnas()
        except CanvasAPIError as e:
            revision.avisos.append(f"docentes: {e.status_code or 'sin respuesta'}")
        except Exception as e:  # noqa: BLE001
            revision.avisos.append(f"docentes: {type(e).__name__}")

    _sondear(revision, "herramientas", lambda: _buscar_en_herramientas(client, course_id))
    _sondear(revision, "módulos", lambda: _buscar_en_modulos(client, course_id))
    _sondear(revision, "actividades", lambda: _buscar_en_actividades(client, course_id))
    _sondear(revision, "navegación", lambda: _buscar_en_navegacion(client, course_id))
    if revisar_paginas:
        _sondear(revision, "páginas", lambda: _buscar_en_paginas(client, course_id))

    return revision


def _fila_simulador(revision: RevisionCurso, revisadas_paginas: bool) -> dict:
    """La revisión de un aula como fila del informe."""
    aula = revision.aula
    items = revision.de_tipo(TIPO_ITEM_MODULO)
    actividades = revision.de_tipo(TIPO_ACTIVIDAD)
    navegacion = revision.de_tipo(TIPO_NAVEGACION)
    paginas = revision.de_tipo(TIPO_PAGINA)
    herramientas = revision.de_tipo(TIPO_HERRAMIENTA)

    publicados = [h for h in items + actividades + paginas if h.publicado == "Sí"]
    nav_visible = any(h.publicado == "Sí" for h in navegacion)

    urls = sorted({h.url_lti for h in revision.hallazgos if h.url_lti})
    donde = sorted({h.tipo for h in revision.hallazgos})

    def _de(simulador: SimuladorCenso) -> Tuple[str, str, str]:
        """(lo tiene, está publicado, el estudiante lo ve) para un simulador.

        "Publicado" es el chulo verde: un ítem de módulo, actividad o página
        del simulador con published=True. Si el curso no lo tiene queda
        vacío, para no confundir "no lo tiene" con "lo tiene despublicado".
        "Visible" suma además la pestaña de navegación no oculta.
        """
        propios = [h for h in revision.hallazgos if h.simulador == simulador.nombre]
        if not propios:
            return "No", "", "No"
        publicable = [h for h in propios
                      if h.tipo in (TIPO_ITEM_MODULO, TIPO_ACTIVIDAD, TIPO_PAGINA)]
        publicado = any(h.publicado == "Sí" for h in publicable)
        # Una herramienta instalada no se publica: no cuenta como visible.
        visible = any(h.publicado == "Sí" for h in propios if h.tipo != TIPO_HERRAMIENTA)
        return ("Sí", "Sí" if publicado else "No", "Sí" if visible else "No")

    tiene_plexin, plexin_publicado, plexin_visible = _de(PLEXIN)
    tiene_peibox, peibox_publicado, peibox_visible = _de(PEIBOX)
    simuladores = [s.nombre for s in SIMULADORES_CENSO
                   if any(h.simulador == s.nombre for h in revision.hallazgos)]
    publicados_por_simulador = {"PLEXIN": plexin_publicado, "PEIBOX": peibox_publicado}
    simuladores_publicados = [n for n in simuladores
                              if publicados_por_simulador.get(n) == "Sí"]

    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "profesor": revision.docencia.get("profesor", ""),
        "correo_profesor": revision.docencia.get("correo_profesor", ""),
        "estudiantes_activos": revision.docencia.get("estudiantes_activos", ""),
        "estado": aula["estado"],
        "tiene_simulador": "Sí" if revision.hallazgos else "No",
        "simuladores": "; ".join(simuladores),
        # Cuáles tienen el chulo verde; vacío si ninguno está publicado.
        "simuladores_publicados": "; ".join(simuladores_publicados),
        "tiene_plexin": tiene_plexin,
        "plexin_publicado": plexin_publicado,
        "plexin_visible": plexin_visible,
        "tiene_peibox": tiene_peibox,
        "peibox_publicado": peibox_publicado,
        "peibox_visible": peibox_visible,
        # Tenerlo y que el estudiante lo vea no es lo mismo: un ítem
        # despublicado cuenta como "lo tiene" y como "no lo ve".
        "visible_estudiantes": "Sí" if (publicados or nav_visible) else "No",
        "donde_aparece": "; ".join(donde),
        "herramienta_instalada": "Sí" if herramientas else "No",
        "items_modulo": len(items),
        "items_publicados": sum(1 for h in items if h.publicado == "Sí"),
        "actividades": len(actividades),
        "actividades_publicadas": sum(1 for h in actividades if h.publicado == "Sí"),
        "en_navegacion": "" if not navegacion else ("Visible" if nav_visible else "Oculta"),
        "paginas_html": len(paginas) if revisadas_paginas else "",
        "urls_detectadas": "; ".join(urls),
        "revision_incompleta": "; ".join(revision.avisos),
        "url": aula["url"],
    }


def _revisar_en_paralelo(revisar: Callable[[dict], Any], aulas: Sequence[dict],
                         descripcion: str = "  Revisando aulas"
                         ) -> Tuple[List[Any], List[dict]]:
    """Aplica `revisar(aula)` a cada aula en paralelo, aislando sus fallos.

    Un aula que reviente entera se anota en la hoja 'Errores' y el recorrido
    sigue: perder cientos de aulas ya procesadas porque la mil doscientos uno
    falló no tiene arreglo salvo volver a empezar.

    `revisar` recibe solo el aula y DEVUELVE lo que produjo; no acumula nada
    por su cuenta. Es lo que hace segura la concurrencia —ningún hilo toca
    estructuras compartidas— y lo que permite usar esto tanto para los
    inventarios (que devuelven RevisionCurso) como para las acciones que
    escriben en Canvas (que devuelven la fila de su resultado).
    """
    revisiones: Dict[int, Any] = {}
    errores: List[dict] = []

    barra = tqdm(total=len(aulas), desc=descripcion, unit="aula",
                 bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}")
    with ThreadPoolExecutor(max_workers=_hilos()) as pool:
        futuros = {pool.submit(revisar, aula): i for i, aula in enumerate(aulas)}
        try:
            for futuro in as_completed(futuros):
                indice = futuros[futuro]
                try:
                    revisiones[indice] = futuro.result()
                except Exception as e:  # noqa: BLE001
                    aula = aulas[indice]
                    errores.append({"sis_id": aula["sis_id"], "curso_id": aula["curso_id"],
                                    "nombre_curso": aula["nombre_curso"],
                                    "error": f"{type(e).__name__}: {e}"})
                barra.update(1)
        except KeyboardInterrupt:
            # Sin cancelar la cola, salir del `with` esperaría a que corran
            # TODAS las aulas encoladas: un Ctrl+C sobre 1200 tardaría minutos
            # en surtir efecto.
            pool.shutdown(wait=False, cancel_futures=True)
            raise
        finally:
            barra.close()

    return [revisiones[i] for i in sorted(revisiones)], errores


def generar_informe_simuladores(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Informe de qué cursos tienen los simuladores PLEXIN y PEIBOX, y dónde.

    Es solo lectura y la sonda no distingue aulas de cursos con NRC, así que
    sirve igual para un periodo académico: saber qué cursos del periodo
    heredaron el simulador de su semilla es justamente una de las preguntas
    que se hacen tras el despliegue.
    """
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]} que revisar.")
        return None

    unidad = "aula" if inventario.solo_master else "curso"
    titulo(f"🎮 Simuladores: dónde aparecen PLEXIN y PEIBOX (censo completo) — "
           f"{_n(len(aulas), unidad)} por revisar")
    print(Fore.WHITE + "Se buscan las LTI PLEXIN y PEIBOX en la herramienta instalada, los ítems de "
                       "módulo,\nlas actividades y la navegación del curso, y se anota el "
                       "profesor, su correo\ny los estudiantes activos de cada curso.")
    print(Fore.WHITE + "Este es el censo de los CINCO sitios donde puede aparecer. Para "
                       "administrar\nsolo la LTI del módulo —publicarla, renombrarla, "
                       "crearla, borrarla— está\n⚙️ Configuración del aula › 🧰 Gestión de "
                       "LTI › 🎮 Simuladores (PLEXIN).")

    # El barrido de páginas se pregunta en vez de asumirse: multiplica el
    # costo por diez largo, y la respuesta depende de si ya se sabe que el
    # contenido está embebido a mano o no.
    print(Fore.YELLOW + f"\nOpcionalmente se puede buscar también '{DOMINIO_PLEXIN}' y "
                        f"'{DOMINIO_PEIBOX}'\ndentro del HTML de cada página del curso. Canvas no devuelve el cuerpo en el "
                        "listado, así que\ncuesta UNA llamada POR PÁGINA: sobre "
                        f"{len(aulas)} aulas son decenas de miles de\nllamadas y el barrido "
                        "pasa de minutos a horas.")
    revisar_paginas = confirmar("¿Revisar también el HTML de las páginas?")

    revisiones, errores = _revisar_en_paralelo(
        lambda aula: revisar_simulador(client, aula, revisar_paginas,
                                       incluir_docencia=True), aulas)

    filas = [_fila_simulador(r, revisar_paginas) for r in revisiones]
    con_simulador = [f for f in filas if f["tiene_simulador"] == "Sí"]
    hallazgos = [
        {"sis_id": r.aula["sis_id"], "codigo_materia": r.aula["codigo_materia"],
         "curso_id": r.aula["curso_id"], "nombre_curso": r.aula["nombre_curso"],
         "simulador": h.simulador, "tipo": h.tipo, "titulo": h.titulo, "publicado": h.publicado,
         "donde": h.donde, "url_lti": h.url_lti, "url": r.aula["url"]}
        for r in revisiones for h in r.hallazgos
    ]

    resumen = _resumen_simuladores(inventario, filas, revisar_paginas, len(errores))

    path = OUTPUT_DIR / f"simuladores_plexin_peibox_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", resumen, ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_SIMULADORES)
        _hoja(writer, "Con_Simulador", con_simulador, COLUMNAS_SIMULADORES)
        _hoja(writer, "Con_PLEXIN",
              [f for f in filas if f["tiene_plexin"] == "Sí"], COLUMNAS_SIMULADORES)
        _hoja(writer, "Con_PEIBOX",
              [f for f in filas if f["tiene_peibox"] == "Sí"], COLUMNAS_SIMULADORES)
        _hoja(writer, "Sin_Simulador",
              [f for f in filas if f["tiene_simulador"] == "No"], COLUMNAS_SIMULADORES)
        _hoja(writer, "Detalle_Hallazgos", hallazgos, COLUMNAS_HALLAZGOS)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con_simulador), 'aula')} con simulador de "
                       f"{_n(len(filas), 'aula revisada', 'aulas revisadas')}")
    for nombre in ("PLEXIN", "PEIBOX"):
        clave = nombre.lower()
        tienen = sum(1 for f in filas if f[f"tiene_{clave}"] == "Sí")
        publicados = sum(1 for f in filas if f[f"{clave}_publicado"] == "Sí")
        print(Fore.WHITE + f"     · {nombre}: {_n(tienen, 'aula')}, "
                           f"{publicados} con el ítem publicado")
    incompletas = [f for f in filas if f["revision_incompleta"]]
    if incompletas:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(incompletas), 'aula')} con revisión incompleta: "
                            "su 'No' puede ser falta de permisos, no ausencia del simulador.")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo revisar "
                         "(hoja 'Errores') y queda FUERA del conteo.")
    return path


def _resumen_simuladores(inventario: Inventario, filas: Sequence[dict],
                         revisadas_paginas: bool, errores: int) -> List[dict]:
    """Resumen en formato indicador/valor: son cifras de distinta naturaleza
    (conteos, sí/no, cobertura) y una tabla por periodo las mezclaría mal."""
    def _cuenta(condicion) -> int:
        return sum(1 for f in filas if condicion(f))

    con = _cuenta(lambda f: f["tiene_simulador"] == "Sí")
    resumen = [
        {"indicador": "Aulas máster activas", "valor": len(inventario.activas)},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Aulas que no se pudieron revisar", "valor": errores},
        {"indicador": "Con algún simulador (PLEXIN o PEIBOX)", "valor": con},
        {"indicador": "Sin ningún simulador", "valor": len(filas) - con},
        {"indicador": "Con PLEXIN", "valor": _cuenta(lambda f: f["tiene_plexin"] == "Sí")},
        {"indicador": "Con PLEXIN publicado (chulo verde)",
         "valor": _cuenta(lambda f: f["plexin_publicado"] == "Sí")},
        {"indicador": "Con PLEXIN pero despublicado",
         "valor": _cuenta(lambda f: f["plexin_publicado"] == "No")},
        {"indicador": "Con PLEXIN visible para estudiantes",
         "valor": _cuenta(lambda f: f["plexin_visible"] == "Sí")},
        {"indicador": "Con PEIBOX", "valor": _cuenta(lambda f: f["tiene_peibox"] == "Sí")},
        {"indicador": "Con PEIBOX publicado (chulo verde)",
         "valor": _cuenta(lambda f: f["peibox_publicado"] == "Sí")},
        {"indicador": "Con PEIBOX pero despublicado",
         "valor": _cuenta(lambda f: f["peibox_publicado"] == "No")},
        {"indicador": "Con PEIBOX visible para estudiantes",
         "valor": _cuenta(lambda f: f["peibox_visible"] == "Sí")},
        {"indicador": "Con PLEXIN y PEIBOX a la vez",
         "valor": _cuenta(lambda f: f["tiene_plexin"] == "Sí"
                          and f["tiene_peibox"] == "Sí")},
        {"indicador": "Con simulador visible para estudiantes",
         "valor": _cuenta(lambda f: f["visible_estudiantes"] == "Sí")},
        {"indicador": "Con simulador pero NO visible",
         "valor": _cuenta(lambda f: f["tiene_simulador"] == "Sí"
                          and f["visible_estudiantes"] == "No")},
        {"indicador": "Con la herramienta instalada en el curso",
         "valor": _cuenta(lambda f: f["herramienta_instalada"] == "Sí")},
        {"indicador": "Con revisión incompleta (permisos o error)",
         "valor": _cuenta(lambda f: bool(f["revision_incompleta"]))},
        {"indicador": "¿Se revisó el HTML de las páginas?",
         "valor": "Sí" if revisadas_paginas else "No"},
    ]
    for periodo_id, periodo in inventario.periodos.items():
        resumen.append({
            "indicador": f"Con simulador — periodo {periodo_id} ({periodo})",
            "valor": _cuenta(lambda f: f["periodo_id"] == periodo_id
                             and f["tiene_simulador"] == "Sí"),
        })
        for clave, nombre in (("tiene_plexin", "PLEXIN"), ("tiene_peibox", "PEIBOX")):
            resumen.append({
                "indicador": f"Con {nombre} — periodo {periodo_id} ({periodo})",
                "valor": _cuenta(lambda f, c=clave: f["periodo_id"] == periodo_id
                                 and f[c] == "Sí"),
            })
    return resumen


# ── Inventario de contenidos: E-Books ────────────────────────────────────
#
# A diferencia del simulador, el E-Book no es una LTI: es un botón de HTML
# pegado dentro del cuerpo de una página, con un enlace a
# ebooks.poligran.edu.co. Canvas no indexa eso, así que hay que leer el HTML.
#
# Lo que lo hace barato es que solo vive en DOS páginas: "Inicio" y "Material
# de trabajo". En vez de pedir el cuerpo de las ~25 páginas de cada aula, se
# pide el listado (una llamada, y ahí vienen los títulos) y solo se descarga
# el cuerpo de esas dos. Son ~3 llamadas por aula en vez de ~26.

DOMINIO_EBOOKS = "ebooks.poligran.edu.co"

# Los caracteres excluidos son los que cierran una URL dentro de un atributo
# HTML; sin ellos la captura se comería la comilla de cierre y la etiqueta.
PATRON_EBOOK = re.compile(r"https?://ebooks\.poligran\.edu\.co/[^\s\"'<>)]+", re.I)

# Las dos páginas donde se inserta el botón, ya normalizadas.
PAGINAS_EBOOK = ("inicio", "material de trabajo")

ALCANCE_CLAVE = "Inicio y Material de trabajo"
ALCANCE_TODAS = "Todas las páginas"

COLUMNAS_EBOOKS = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "estado", "tiene_ebook", "ebooks", "paginas_con_ebook",
    "urls_ebooks", "alcance", "paginas_revisadas", "paginas_esperadas_ausentes",
    "revision_incompleta", "url",
]

COLUMNAS_DETALLE_EBOOKS = [
    "sis_id", "codigo_materia", "curso_id", "nombre_curso", "pagina",
    "pagina_publicada", "url_ebook", "url",
]


def normalizar_titulo(texto: Any) -> str:
    """Título de página comparable: sin tildes, sin mayúsculas, sin la
    numeración de delante y con los separadores unificados.

    El mismo título aparece escrito de varias formas según quién montó el
    aula —"3. Material de trabajo", "Material de Trabajo",
    "material-de-trabajo"—, y comparar en crudo dejaría fuera la mayoría.
    Unificar '-' y '_' con el espacio hace además que el slug de la URL de la
    página sirva de respaldo cuando el título no coincide.
    """
    limpio = unicodedata.normalize("NFD", str(texto or ""))
    limpio = "".join(c for c in limpio if unicodedata.category(c) != "Mn").lower()
    limpio = re.sub(r"^\s*\d+\s*[.\-)]\s*", "", limpio)   # "3. ", "3- ", "3) "
    limpio = re.sub(r"[_\-]+", " ", limpio)
    return re.sub(r"\s+", " ", limpio).strip()


def es_pagina_de_ebooks(pagina: dict) -> bool:
    """Si la página es una de las dos donde se insertan los E-Books.

    Se mira el título y, como respaldo, el slug de la URL: son dos formas de
    escribir lo mismo y basta con que una coincida.
    """
    return (normalizar_titulo(pagina.get("title")) in PAGINAS_EBOOK
            or normalizar_titulo(pagina.get("url")) in PAGINAS_EBOOK)


def extraer_ebooks(html: Any) -> List[str]:
    """Las URLs de E-Book del HTML, sin repetir y en orden de aparición.

    El botón suele traer la misma URL dos veces (el href y el data-api-
    endpoint que Canvas añade solo), así que contar coincidencias en bruto
    duplicaría todos los E-Books del informe. Se compara sin la barra final
    ni mayúsculas, que es la misma dirección escrita de otro modo.
    """
    urls: List[str] = []
    vistas: set = set()
    for encontrada in PATRON_EBOOK.findall(str(html or "")):
        # Una URL escapada en un atributo ("...Algoritmos&quot;") arrastra el
        # resto de la entidad, que no es parte de la dirección.
        limpia = re.split(r"&quot|&#|&amp;quot", encontrada)[0].rstrip(".,;")
        clave = limpia.rstrip("/").lower()
        if clave in vistas:
            continue
        vistas.add(clave)
        urls.append(limpia)
    return urls


def revisar_ebooks(client: CanvasClient, aula: dict,
                   todas_las_paginas: bool = False) -> RevisionCurso:
    """Busca los E-Books de un aula en sus páginas.

    Por defecto solo mira "Inicio" y "Material de trabajo", que es donde se
    insertan. Con `todas_las_paginas` recorre el curso entero: sirve para
    comprobar una vez si hay E-Books colocados fuera de sitio, y cuesta una
    llamada por página en vez de dos por aula.
    """
    revision = RevisionCurso(
        aula=aula, alcance=ALCANCE_TODAS if todas_las_paginas else ALCANCE_CLAVE)
    course_id = aula["curso_id"]

    def sonda() -> List[Hallazgo]:
        paginas = list(client.paginate(
            f"courses/{course_id}/pages", params={"per_page": 100},
            operation=f"Páginas del curso {course_id}"))

        elegidas = paginas if todas_las_paginas else [
            p for p in paginas if es_pagina_de_ebooks(p)]

        # Qué páginas se miraron y cuáles de las esperadas no existen: sin
        # esto, un aula cuya página "Inicio" se llama de otra forma sale como
        # "no tiene E-Book" en vez de "no se pudo comprobar".
        revision.revisadas = [str(p.get("title") or p.get("url") or "") for p in elegidas]
        if not todas_las_paginas:
            presentes = {normalizar_titulo(p.get("title")) for p in elegidas}
            presentes |= {normalizar_titulo(p.get("url")) for p in elegidas}
            revision.ausentes = [p for p in PAGINAS_EBOOK if p not in presentes]

        hallazgos = []
        for pagina in elegidas:
            url_pagina = str(pagina.get("url") or "").strip()
            if not url_pagina:
                continue
            detalle = client.get(f"courses/{course_id}/pages/{url_pagina}",
                                 operation=f"Página {url_pagina} del curso {course_id}")
            if not isinstance(detalle, dict):
                continue
            titulo_pagina = str(detalle.get("title") or url_pagina).strip()
            for url_ebook in extraer_ebooks(detalle.get("body")):
                hallazgos.append(Hallazgo(
                    tipo=TIPO_PAGINA, titulo=titulo_pagina, url_lti=url_ebook,
                    publicado=_booleano(detalle.get("published")),
                    donde=titulo_pagina))
        return hallazgos

    _sondear(revision, "páginas", sonda)
    return revision


def _fila_ebooks(revision: RevisionCurso) -> dict:
    """La revisión de E-Books de un aula como fila del informe."""
    aula = revision.aula
    # Un mismo E-Book puede estar enlazado en las dos páginas; como recurso
    # del aula es UNO, así que el conteo va sobre direcciones distintas.
    urls = []
    vistas = set()
    for hallazgo in revision.hallazgos:
        clave = hallazgo.url_lti.rstrip("/").lower()
        if clave not in vistas:
            vistas.add(clave)
            urls.append(hallazgo.url_lti)

    paginas = sorted({h.donde for h in revision.hallazgos if h.donde})
    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "estado": aula["estado"],
        "tiene_ebook": "Sí" if urls else "No",
        "ebooks": len(urls),
        "paginas_con_ebook": "; ".join(paginas),
        "urls_ebooks": "; ".join(urls),
        "alcance": revision.alcance,
        "paginas_revisadas": "; ".join(revision.revisadas),
        "paginas_esperadas_ausentes": "; ".join(revision.ausentes),
        "revision_incompleta": "; ".join(revision.avisos),
        "url": aula["url"],
    }


def generar_informe_ebooks(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Informe de qué cursos tienen E-Books, cuántos y en qué página.

    Solo lectura, y las dos páginas donde vive el botón ('Inicio' y 'Material
    de trabajo') son las mismas en un curso con NRC que en su semilla, porque
    se copian de ella.
    """
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]} que revisar.")
        return None

    unidad = "aula" if inventario.solo_master else "curso"
    titulo(f"📚 E-Books — {_n(len(aulas), unidad)} por revisar")
    print(Fore.WHITE + f"Se buscan enlaces a {DOMINIO_EBOOKS} dentro del HTML de las páginas\n"
                       "'Inicio' y 'Material de trabajo', que es donde se inserta el botón.")

    modo = elegir_opcion("¿Hasta dónde mirar?", [
        f"Solo esas dos páginas — ~3 llamadas por aula, minutos",
        f"Esas dos y, en las aulas donde no exista ninguna, todas las páginas "
        f"(recomendado)",
        f"Todas las páginas de todas las aulas — ~26 llamadas por aula, horas",
    ])

    revisiones, errores = _revisar_en_paralelo(
        lambda aula: revisar_ebooks(client, aula, todas_las_paginas=(modo == "3")),
        aulas)

    if modo == "2":
        revisiones, errores = _rescatar_aulas_ciegas(client, revisiones, errores)

    filas = [_fila_ebooks(r) for r in revisiones]
    con_ebook = [f for f in filas if f["tiene_ebook"] == "Sí"]
    detalle = [
        {"sis_id": r.aula["sis_id"], "codigo_materia": r.aula["codigo_materia"],
         "curso_id": r.aula["curso_id"], "nombre_curso": r.aula["nombre_curso"],
         "pagina": h.donde, "pagina_publicada": h.publicado,
         "url_ebook": h.url_lti, "url": r.aula["url"]}
        for r in revisiones for h in r.hallazgos
    ]

    path = OUTPUT_DIR / f"ebooks_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_ebooks(inventario, filas, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_EBOOKS)
        _hoja(writer, "Con_EBook", con_ebook, COLUMNAS_EBOOKS)
        _hoja(writer, "Sin_EBook",
              [f for f in filas if f["tiene_ebook"] == "No"], COLUMNAS_EBOOKS)
        _hoja(writer, "Detalle_EBooks", detalle, COLUMNAS_DETALLE_EBOOKS)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    total = sum(f["ebooks"] for f in filas)
    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con_ebook), 'aula')} con E-Book de "
                       f"{_n(len(filas), 'aula revisada', 'aulas revisadas')} · "
                       f"{_n(total, 'E-Book', 'E-Books')} en total")

    ciegas = [f for f in filas if _sin_paginas_donde_mirar(f)]
    if ciegas:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(ciegas), 'aula')} sin NINGUNA de las dos páginas: "
                            "ahí no se miró nada y el 'No' no dice nada.")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo revisar "
                         "(hoja 'Errores') y queda FUERA del conteo.")
    return path


def _rescatar_aulas_ciegas(client: CanvasClient, revisiones: List[RevisionCurso],
                           errores: List[dict]
                           ) -> Tuple[List[RevisionCurso], List[dict]]:
    """Segunda pasada, a fondo, solo sobre las aulas donde no había nada que mirar.

    Un aula sin ninguna de las dos páginas esperadas sale de la primera pasada
    con un "No tiene E-Book" que no significa nada: puede no tenerlo, o
    tenerlo en una página que se llama de otra forma. Barrer TODAS sus páginas
    lo resuelve, y sale barato porque son unas pocas: en la instancia real,
    135 de 1231 aulas — ~3.500 llamadas en vez de las ~32.000 que costaría
    hacerlo con el corpus entero.

    Las aulas rescatadas sustituyen a su versión ciega; el resto se queda como
    estaba, y cada fila lleva en 'alcance' hasta dónde se miró.
    """
    ciegas = [r for r in revisiones if not r.revisadas]
    if not ciegas:
        print(Fore.GREEN + "\n✔️  Todas las aulas tenían alguna de las dos páginas: "
                           "no hace falta la segunda pasada.")
        return revisiones, errores

    print(Fore.CYAN + f"\n🔎 {_n(len(ciegas), 'aula')} sin ninguna de las dos páginas. "
                      "Revisando TODAS sus páginas...")
    rescatadas, errores_rescate = _revisar_en_paralelo(
        lambda aula: revisar_ebooks(client, aula, todas_las_paginas=True),
        [r.aula for r in ciegas])

    por_curso = {r.aula["curso_id"]: r for r in rescatadas}
    resultado = [por_curso.get(r.aula["curso_id"], r) for r in revisiones]

    encontrados = sum(1 for r in rescatadas if r.hallazgos)
    if encontrados:
        print(Fore.GREEN + f"   ✅ {_n(encontrados, 'aula')} tenía E-Books fuera de las "
                           "dos páginas habituales.")
    else:
        print(Fore.WHITE + "   Ninguna de ellas tiene E-Books: ahora su 'No' sí concluye.")

    return resultado, errores + errores_rescate


def _sin_paginas_donde_mirar(fila: dict) -> bool:
    """Si en esa aula no se llegó a mirar NINGUNA página.

    Es lo único que hace que un "No tiene E-Book" no signifique nada. Que
    falte una de las dos páginas no basta: hay aulas que solo tienen
    "Inicio", y avisar de todas ellas ahoga el aviso que sí importa. El
    detalle de cuál falta sigue en 'paginas_esperadas_ausentes'.
    """
    return not fila["paginas_revisadas"]


def _resumen_ebooks(inventario: Inventario, filas: Sequence[dict],
                    errores: int) -> List[dict]:
    def _cuenta(condicion) -> int:
        return sum(1 for f in filas if condicion(f))

    con = _cuenta(lambda f: f["tiene_ebook"] == "Sí")
    total = sum(f["ebooks"] for f in filas)
    resumen = [
        {"indicador": "Aulas máster activas", "valor": len(inventario.activas)},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Aulas que no se pudieron revisar", "valor": errores},
        {"indicador": "Con E-Book", "valor": con},
        {"indicador": "Sin E-Book", "valor": len(filas) - con},
        {"indicador": "E-Books en total", "valor": total},
        {"indicador": "E-Books distintos (por URL)",
         "valor": len({u for f in filas for u in f["urls_ebooks"].split("; ") if u})},
        {"indicador": "Aulas con más de un E-Book",
         "valor": _cuenta(lambda f: f["ebooks"] > 1)},
        {"indicador": "Aulas donde faltaba alguna de las dos páginas",
         "valor": _cuenta(lambda f: bool(f["paginas_esperadas_ausentes"]))},
        {"indicador": "Aulas sin NINGUNA página que mirar (el 'No' no concluye)",
         "valor": _cuenta(_sin_paginas_donde_mirar)},
        {"indicador": "Con revisión incompleta (permisos o error)",
         "valor": _cuenta(lambda f: bool(f["revision_incompleta"]))},
        # El alcance puede variar entre aulas dentro de una misma corrida (el
        # modo de rescate barre a fondo solo las que quedaron ciegas), así que
        # se cuenta por aula en vez de declarar un modo global que mentiría.
        {"indicador": f"Aulas revisadas en «{ALCANCE_CLAVE}»",
         "valor": _cuenta(lambda f: f["alcance"] == ALCANCE_CLAVE)},
        {"indicador": f"Aulas revisadas en «{ALCANCE_TODAS}»",
         "valor": _cuenta(lambda f: f["alcance"] == ALCANCE_TODAS)},
    ]
    for periodo_id, periodo in inventario.periodos.items():
        resumen.append({
            "indicador": f"E-Books — periodo {periodo_id} ({periodo})",
            "valor": sum(f["ebooks"] for f in filas if f["periodo_id"] == periodo_id),
        })
    return resumen


# ── Configuración del aula: publicar y despublicar ───────────────────────
#
# LA ÚNICA PARTE DEL SCRIPT QUE ESCRIBE EN CANVAS. Todo lo demás son
# informes, y por eso esta opción va etiquetada como acción en el menú: quien
# entra a "Configuración del aula" buscando un inventario no debe encontrarse
# con un cambio masivo disfrazado de informe.
#
# Publicar es `course[event]=offer` y despublicar `claim` (mismo endpoint que
# usa duplicate_courses.py). Canvas SE NIEGA a despublicar un curso que ya
# tenga entregas de estudiantes; eso no se adivina desde aquí, así que se deja
# que Canvas responda y su negativa se reporta tal cual en vez de intentar
# predecirla.

EVENTO_PUBLICAR = "offer"
EVENTO_DESPUBLICAR = "claim"

ESTADO_OBJETIVO = {EVENTO_PUBLICAR: "Publicado", EVENTO_DESPUBLICAR: "Sin publicar"}
VERBO = {EVENTO_PUBLICAR: "publicar", EVENTO_DESPUBLICAR: "despublicar"}
# El participio va escrito y no derivado del infinitivo: recortar la 'r' y
# pegar "ada" daba "publicaada" en los mensajes de la consola.
PARTICIPIO = {EVENTO_PUBLICAR: "publicadas", EVENTO_DESPUBLICAR: "despublicadas"}

RESULTADO_CAMBIADA = "Cambiada"
RESULTADO_SIMULADA = "Se cambiaría (simulación)"
RESULTADO_SIN_CAMBIO = "Ya estaba así"
RESULTADO_ERROR = "Error"

COLUMNAS_PUBLICACION = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "estado_antes", "resultado", "estado_despues",
    "estudiantes", "detalle", "url",
]


def _fila_publicacion(aula: dict, resultado: str, estado_despues: str,
                      detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "estado_antes": aula["estado"],
        "resultado": resultado,
        "estado_despues": estado_despues,
        "estudiantes": aula["estudiantes"],
        "detalle": detalle,
        "url": aula["url"],
    }


def cambiar_publicacion(client: CanvasClient, aula: dict, evento: str,
                        simular: bool) -> dict:
    """Publica o despublica UN aula. Devuelve la fila de su resultado.

    No lanza: un fallo de Canvas —típicamente su negativa a despublicar un
    curso con entregas— es un resultado que hay que reportar por aula, no un
    motivo para tumbar el lote entero.
    """
    objetivo = ESTADO_OBJETIVO[evento]
    if aula["estado"] == objetivo:
        return _fila_publicacion(aula, RESULTADO_SIN_CAMBIO, aula["estado"])

    if simular:
        return _fila_publicacion(aula, RESULTADO_SIMULADA, objetivo)

    respuesta = client.request("PUT", f"courses/{aula['curso_id']}",
                               data={"course[event]": evento})
    if 200 <= respuesta.status_code < 300:
        return _fila_publicacion(aula, RESULTADO_CAMBIADA, objetivo)

    return _fila_publicacion(
        aula, RESULTADO_ERROR, aula["estado"],
        detalle=f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}")


def _elegir_alcance(inventario: Inventario, aulas: List[dict],
                    client: Optional[CanvasClient] = None,
                    solo_master: bool = True) -> Optional[List[dict]]:
    """Sobre qué cursos se va a actuar. None si el usuario se echa atrás.

    Actuar sobre las 1200 de golpe es lo normal aquí, pero poder acotar a un
    periodo es la diferencia entre probar y no probar antes de soltar el
    lote. Y poder acotar a UN curso pegando su URL es lo que permite ver el
    efecto de verdad —en Canvas, no en un Excel de simulación— antes de
    soltarlo sobre las mil doscientas.

    Con `client` se ofrece esa opción; sin él el menú queda como estaba, para
    no obligar a todos los llamadores a pasarlo.

    `solo_master` distingue los dos universos (ver `Origen`). En las aulas
    máster la lista ya viene filtrada a las activas y el menú habla de aulas.
    En un periodo académico entran TODOS los cursos del término, así que se
    añade el filtro por clasificación: es la forma de separar los cursos con
    NRC de lo que comparte periodo con ellos sin serlo.
    """
    nombre_uno, nombre_varios = ("aula", "aulas") if solo_master else ("curso", "cursos")
    todas = (f"Todas las aulas máster activas ({_n(len(aulas), 'aula')})" if solo_master
             else f"Todos los cursos de los periodos ({_n(len(aulas), 'curso')})")

    etiquetas = [todas]
    periodos = list(inventario.periodos.items())
    for term_id, nombre in periodos:
        cuantas = sum(1 for a in aulas if a["periodo_id"] == term_id)
        etiquetas.append(f"Solo el periodo {term_id} — {nombre} "
                         f"({_n(cuantas, nombre_uno, nombre_varios)})")

    # Solo tiene sentido ofrecer el filtro cuando hay más de una clasificación
    # entre los cursos: en las aulas máster todas son activas por definición.
    clasificaciones: List[str] = []
    if not solo_master:
        presentes = {a["clasificacion"] for a in aulas}
        clasificaciones = [c for c in CLASIFICACIONES if c in presentes]
        if len(clasificaciones) > 1:
            for clasificacion in clasificaciones:
                cuantos = sum(1 for a in aulas if a["clasificacion"] == clasificacion)
                etiquetas.append(f"Solo «{clasificacion}» ({_n(cuantos, 'curso')})")
        else:
            clasificaciones = []

    if client is not None:
        etiquetas.append("Un solo curso, pegando su URL o su ID")
    etiquetas.append("Cancelar")

    pregunta = "¿Sobre qué aulas?" if solo_master else "¿Sobre qué cursos?"
    opcion = int(elegir_opcion(pregunta, etiquetas))
    if opcion == len(etiquetas):
        return None
    if opcion == 1:
        return aulas
    if client is not None and opcion == len(etiquetas) - 1:
        return _elegir_curso_suelto(client, aulas)

    indice = opcion - 2
    if indice < len(periodos):
        term_id = periodos[indice][0]
        return [a for a in aulas if a["periodo_id"] == term_id]

    clasificacion = clasificaciones[indice - len(periodos)]
    return [a for a in aulas if a["clasificacion"] == clasificacion]


def _elegir_curso_suelto(client: CanvasClient,
                         aulas: Sequence[dict]) -> Optional[List[dict]]:
    """Un curso pegado a mano, como fila de aula. None si se cancela.

    Se resuelve contra Canvas en vez de buscarlo en el inventario porque el
    curso puede no estar en él: los periodos 105/106 no contienen todos los
    cursos, y probar sobre uno cualquiera es justamente el caso de uso. Se
    avisa cuando el curso no es un aula máster activa —la acción se ejecuta
    igual, pero quien la lanza debe saber sobre qué está escribiendo.
    """
    elegidos = cursos_por_id_como_aulas(client)
    if not elegidos:
        return None

    conocidas = {str(a["curso_id"]) for a in aulas}
    for curso in elegidos:
        if curso["clasificacion"] != CLASIF_ACTIVA:
            print(Fore.YELLOW + f"  ⚠️  {curso['nombre_curso']} no es un aula máster "
                                f"activa ({curso['clasificacion']}).")
        elif str(curso["curso_id"]) not in conocidas:
            print(Fore.YELLOW + f"  ⚠️  {curso['sis_id']} no está en los periodos "
                                "inventariados.")
    return elegidos


def ejecutar_publicacion(client: CanvasClient, inventario: Inventario,
                         evento: str) -> Optional[Path]:
    """Publica o despublica en bloque los cursos elegidos."""
    verbo = VERBO[evento]
    objetivo = ESTADO_OBJETIVO[evento]

    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    que = "Aulas Máster" if inventario.solo_master else "cursos"
    titulo(f"🚦 {verbo.capitalize()} {que} — ESCRIBE EN CANVAS")

    elegidas = _elegir_alcance(inventario, aulas, client, inventario.solo_master)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    # Solo se tocan las que no están ya como se quiere: en la instancia real
    # 1226 de 1231 están publicadas, así que "publicar todas" son 5 escrituras
    # y no 1231. Menos cuota, menos riesgo y un informe que se lee.
    por_cambiar = [a for a in elegidas if a["estado"] != objetivo]
    ya_estaban = [a for a in elegidas if a["estado"] == objetivo]

    unidad = "aula" if inventario.solo_master else "curso"
    print(Fore.WHITE + f"\n  {unidad.capitalize()}s elegidos:   {len(elegidas)}")
    print(Fore.WHITE + f"  Ya están «{objetivo}»: {len(ya_estaban)} (no se tocan)")
    print(Fore.CYAN + Style.BRIGHT + f"  Se van a {verbo}:    {len(por_cambiar)}")

    if not por_cambiar:
        print(Fore.GREEN + f"\n✅ No hay nada que hacer: todos están ya «{objetivo}».")
        return None

    # El aviso de estudiantes va en los DOS sentidos, y no solo al despublicar
    # como cuando el kit vivía únicamente sobre las semillas. En un aula máster
    # tener estudiantes es la excepción y lo único delicado es que Canvas
    # rechace despublicar; en un periodo académico es la norma, y PUBLICAR es
    # justamente lo que le destapa el curso a gente matriculada.
    con_estudiantes = [a for a in por_cambiar if (a["estudiantes"] or 0) > 0]
    if con_estudiantes and evento == EVENTO_DESPUBLICAR:
        print(Fore.YELLOW + f"\n⚠️  {_n(len(con_estudiantes), f'de esos {unidad}s tiene', f'de esos {unidad}s tienen')} "
                            "estudiantes matriculados.")
        print(Fore.WHITE + "   Canvas rechaza despublicar un curso que ya tenga entregas; "
                           f"esos\n   {unidad}s fallarán y quedarán como están, anotados en el informe.")
    elif con_estudiantes:
        print(Fore.YELLOW + f"\n⚠️  {_n(len(con_estudiantes), f'de esos {unidad}s tiene', f'de esos {unidad}s tienen')} "
                            "estudiantes matriculados.")
        print(Fore.WHITE + "   Publicarlos les destapa el contenido de inmediato. "
                           "Revisa el informe\n   de simulación antes de aplicar.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas {verbo.upper()} {_n(len(por_cambiar), unidad)} en Canvas?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    # Segunda confirmación solo fuera de las semillas: aquí un error no se
    # corrige volviendo a copiar el aula, lo ven estudiantes reales.
    if not simular and not inventario.solo_master and con_estudiantes:
        if not confirmar(f"⚠️  {_n(len(con_estudiantes), 'curso')} con estudiantes "
                         "matriculados. ¿Seguro?"):
            print(Fore.YELLOW + "Cancelado.")
            return None

    filas, errores = _revisar_en_paralelo(
        lambda aula: cambiar_publicacion(client, aula, evento, simular),
        por_cambiar, descripcion=f"  {verbo.capitalize()}")
    filas += [_fila_publicacion(a, RESULTADO_SIN_CAMBIO, a["estado"]) for a in ya_estaban]

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"publicacion_{verbo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_publicacion(filas, evento, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_PUBLICACION)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_PUBLICACION)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: se habrían {PARTICIPIO[evento]} "
                          f"{_n(len(cambiadas), 'aula')}. No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'aula')} {PARTICIPIO[evento]} · "
                           f"{_n(len(ya_estaban), 'aula')} sin cambio (ya estaban así)")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló y quedó como estaba "
                         "(hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_publicacion(filas: Sequence[dict], evento: str, simular: bool,
                         errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Acción", "valor": VERBO[evento].capitalize()},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas consideradas", "valor": len(filas)},
        {"indicador": "Cambiadas" if not simular else "Se cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": f"Ya estaban «{ESTADO_OBJETIVO[evento]}»",
         "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── Configuración del aula: ajustes de courses/:id/settings ──────────────
#
# ESCRIBE EN CANVAS. Los ajustes de esta familia comparten mecánica —leer
# courses/:id/settings, comparar con lo que se quiere, y hacer PUT solo si
# difiere—, así que se declaran como datos (`Ajuste`) y el motor es uno.
#
# La diferencia con publicar/despublicar no es cosmética: allí el estado
# venía gratis en el listado de cursos, así que se podía filtrar ANTES de
# tocar nada. Aquí hay que preguntarle a Canvas curso por curso, de modo que
# el barrido visita todas las aulas elegidas (1 GET cada una) y el "ya estaba
# así" se decide dentro. Por eso la simulación es especialmente útil: hace
# los GET y dice cuántas cambiarían, sin escribir.

# El selector de la interfaz de Canvas ofrece de 1 a 15 anuncios.
LIMITE_ANUNCIOS_MIN = 1
LIMITE_ANUNCIOS_MAX = 15

COLUMNAS_AJUSTE = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "ajuste", "valor_antes", "valor_objetivo", "resultado",
    "detalle", "url",
]


@dataclass(frozen=True)
class Ajuste:
    """Un ajuste de courses/:id/settings que se cambia en bloque.

    `objetivo` es el cuerpo del PUT, y puede llevar VARIOS campos: "mostrar
    anuncios recientes" no se entiende sin "cuántos", y Canvas los guarda
    como dos campos distintos. Que sea un diccionario hace que la comparación
    "¿ya está como se quiere?" salga sola: lo está cuando todos sus campos ya
    coinciden.
    """
    nombre: str
    slug: str
    objetivo: Dict[str, Any]

    def ya_esta(self, actual: dict) -> bool:
        return all(actual.get(campo) == valor for campo, valor in self.objetivo.items())

    def describir(self, valores: dict) -> str:
        """Los campos del ajuste, leídos de un diccionario de settings."""
        return " · ".join(f"{campo}={valores.get(campo)}" for campo in self.objetivo)


def ajuste_speedgrader(activar: bool) -> Ajuste:
    """El filtro del SpeedGrader por grupo de estudiantes.

    Mismo campo que usa 01_forums.py, para que los dos scripts no discrepen
    sobre qué significa "SpeedGrader activado".
    """
    return Ajuste(
        nombre=f"SpeedGrader filtrado por grupo — {'activar' if activar else 'desactivar'}",
        slug=f"speedgrader_{'on' if activar else 'off'}",
        objetivo={"filter_speed_grader_by_student_group": activar})


def ajuste_anuncios(activar: bool, limite: Optional[int] = None) -> Ajuste:
    """Mostrar anuncios recientes en la página de inicio, y cuántos.

    Al desactivar no se toca el límite: Canvas lo conserva, y cambiarlo de
    paso borraría el número que el aula ya tenía configurado para cuando se
    vuelva a activar.
    """
    objetivo: Dict[str, Any] = {"show_announcements_on_home_page": activar}
    if activar and limite is not None:
        objetivo["home_page_announcement_limit"] = limite
    return Ajuste(
        nombre=("Anuncios recientes en la página de inicio — "
                + (f"activar, mostrando {_n(limite or 0, 'anuncio')}" if activar
                   else "desactivar")),
        slug=f"anuncios_{'on' if activar else 'off'}",
        objetivo=objetivo)


def aplicar_ajuste(client: CanvasClient, aula: dict, ajuste: Ajuste,
                   simular: bool) -> dict:
    """Aplica un ajuste a UN aula. Devuelve la fila de su resultado.

    No lanza: un fallo de Canvas es un resultado que hay que reportar por
    aula, no un motivo para tumbar el lote entero.
    """
    def fila(resultado, antes, detalle=""):
        return {
            "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
            "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
            "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
            "nombre_curso": aula["nombre_curso"], "ajuste": ajuste.nombre,
            "valor_antes": antes,
            "valor_objetivo": ajuste.describir(ajuste.objetivo),
            "resultado": resultado, "detalle": detalle, "url": aula["url"],
        }

    respuesta = client.request("GET", f"courses/{aula['curso_id']}/settings")
    if not 200 <= respuesta.status_code < 300:
        return fila(RESULTADO_ERROR, "",
                    f"no se pudo leer la configuración — HTTP {respuesta.status_code}")
    actual = respuesta.json() or {}
    antes = ajuste.describir(actual)

    if ajuste.ya_esta(actual):
        return fila(RESULTADO_SIN_CAMBIO, antes)
    if simular:
        return fila(RESULTADO_SIMULADA, antes)

    escritura = client.request("PUT", f"courses/{aula['curso_id']}/settings",
                               json=ajuste.objetivo)
    if 200 <= escritura.status_code < 300:
        return fila(RESULTADO_CAMBIADA, antes)
    return fila(RESULTADO_ERROR, antes,
                f"HTTP {escritura.status_code}: {(escritura.text or '')[:200]}")


def ejecutar_ajuste(client: CanvasClient, inventario: Inventario,
                    ajuste: Ajuste) -> Optional[Path]:
    """Aplica un ajuste de configuración a las Aulas Máster elegidas."""
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo(f"🔧 {ajuste.nombre} — ESCRIBE EN CANVAS")

    elegidas = _elegir_alcance(inventario, aulas, client, inventario.solo_master)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    print(Fore.WHITE + f"\n  Se va a dejar: {ajuste.describir(ajuste.objetivo)}")
    print(Fore.WHITE + f"  Aulas elegidas: {len(elegidas)}")
    # A diferencia de publicar, aquí no se sabe de antemano cuántas cambian:
    # el estado hay que leerlo curso por curso.
    print(Fore.WHITE + "  Hay que consultar la configuración de cada una para saber "
                       "cuáles\n  ya están así, de modo que se visitan todas.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas aplicar «{ajuste.nombre}» sobre {_n(len(elegidas), 'aula')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(
        lambda aula: aplicar_ajuste(client, aula, ajuste, simular),
        elegidas, descripcion="  Aplicando")

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"ajuste_{ajuste.slug}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_ajuste(ajuste, filas, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_AJUSTE)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_AJUSTE)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    sin_cambio = [f for f in filas if f["resultado"] == RESULTADO_SIN_CAMBIO]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: cambiarían {_n(len(cambiadas), 'aula')} · "
                          f"{_n(len(sin_cambio), 'aula')} ya está(n) así. "
                          "No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'aula')} cambiada(s) · "
                           f"{_n(len(sin_cambio), 'aula')} sin cambio (ya estaban así)")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló y quedó como estaba "
                         "(hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_ajuste(ajuste: Ajuste, filas: Sequence[dict], simular: bool,
                    errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Ajuste", "valor": ajuste.nombre},
        {"indicador": "Se deja en", "valor": ajuste.describir(ajuste.objetivo)},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Cambiadas" if not simular else "Cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Ya estaban así", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


def pedir_limite_anuncios() -> Optional[int]:
    """Cuántos anuncios recientes mostrar. None si se cancela."""
    while True:
        crudo = input(Fore.YELLOW + f"\n¿Cuántos anuncios mostrar? "
                                    f"[{LIMITE_ANUNCIOS_MIN}-{LIMITE_ANUNCIOS_MAX}, "
                                    f"Enter para cancelar]: " + Style.RESET_ALL).strip()
        if not crudo:
            return None
        try:
            valor = int(crudo)
        except ValueError:
            print(Fore.RED + "Escribe un número.")
            continue
        if LIMITE_ANUNCIOS_MIN <= valor <= LIMITE_ANUNCIOS_MAX:
            return valor
        print(Fore.RED + f"El selector de Canvas admite de {LIMITE_ANUNCIOS_MIN} "
                         f"a {LIMITE_ANUNCIOS_MAX}.")


# ── Configuración del aula: navegación del curso ─────────────────────────
#
# ESCRIBE EN CANVAS. La pestaña "Navegación" de las Configuraciones del curso:
# los ítems que el estudiante ve en el menú lateral del aula. Se habilitan y
# deshabilitan con PUT a courses/:id/tabs/:tab_id.
#
# TRES COSAS QUE CANVAS HACE Y QUE NO SE ADIVINAN (comprobadas contra la
# instancia, aula 76519):
#
# 1. Al ocultar, Canvas devuelve `hidden: true`. Al volver a mostrar, la clave
#    DESAPARECE en vez de volver como `false`. Por eso la lectura es
#    `bool(tab.get("hidden"))` y no una comparación con False: un aula visible
#    y otra que se acaba de mostrar traen el campo distinto y están igual.
#
# 2. `unused: true` NO es un ítem deshabilitado: es Canvas diciendo que esa
#    sección está VACÍA (Anuncios sin anuncios, Competencias sin competencias).
#    No se escribe. El PUT devuelve 200 y el ítem se queda como estaba —
#    probado—, así que habilitarlo se reporta como SIN EFECTO y no como
#    "cambiado": un 200 que no cambia nada, contado como éxito, es exactamente
#    el falso "sí" que el resto del script evita.
#
# 3. `home` y `settings` no se pueden tocar: Canvas responde
#    `400 {"error":"No se puede administrar home"}`. Se filtran antes de
#    elegir, para no gastar 1237 llamadas en una negativa segura.
#
# EL ÍTEM SE IDENTIFICA POR SU NOMBRE, NO POR SU ID. Los ítems internos
# mantienen el id en todas las aulas (`files`, `quizzes`...), pero los de las
# LTI lo llevan pegado al id de la instalación: "Office 365" es
# `context_external_tool_160` en unas aulas y `context_external_tool_45` en
# otras. Buscar por id daría "no lo tiene" en la mitad de ellas. El id se
# guarda igual y sirve de respaldo, mismo criterio que `es_plexin`: ninguno de
# los dos identificadores es fiable por sí solo.

TABS_NO_ADMINISTRABLES = ("home", "settings")

ESTADO_VISIBLE = "Visible"
ESTADO_OCULTO = "Oculto"
ESTADO_VACIO = "Sin usar (sección vacía)"

RESULTADO_SIN_EFECTO = "Sin efecto: la sección está vacía"
RESULTADO_NO_ESTA = "El aula no tiene ese ítem"

COLUMNAS_NAVEGACION = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "item", "tab_id", "estado_antes", "estado_despues",
    "resultado", "detalle", "url",
]


@dataclass(frozen=True)
class ItemNavegacion:
    """Un ítem del menú lateral del aula, tal como lo devuelve Canvas."""
    tab_id: str
    etiqueta: str
    oculto: bool = False
    vacio: bool = False
    posicion: Optional[int] = None

    @property
    def administrable(self) -> bool:
        return self.tab_id not in TABS_NO_ADMINISTRABLES

    @property
    def estado(self) -> str:
        """Los tres estados van por separado a propósito: 'oculto' es una
        decisión de alguien y 'vacío' es una consecuencia del contenido, y se
        arreglan de maneras distintas."""
        if self.vacio:
            return ESTADO_VACIO
        return ESTADO_OCULTO if self.oculto else ESTADO_VISIBLE


def leer_navegacion(client: CanvasClient, course_id: Any) -> List[ItemNavegacion]:
    """Los ítems de navegación de un aula, en el orden en que se muestran."""
    tabs = client.get(f"courses/{course_id}/tabs",
                      operation=f"Navegación del curso {course_id}") or []
    return [ItemNavegacion(tab_id=str(t.get("id") or "").strip(),
                           etiqueta=str(t.get("label") or "").strip(),
                           # `hidden` desaparece cuando el ítem es visible, así
                           # que se lee por presencia y no comparando con False.
                           oculto=bool(t.get("hidden")),
                           vacio=bool(t.get("unused")),
                           posicion=t.get("position"))
            for t in tabs]


def buscar_item(items: Sequence[ItemNavegacion], etiqueta: str,
                tab_id: str = "") -> Optional[ItemNavegacion]:
    """El ítem que corresponde a `etiqueta` en un aula concreta.

    Por NOMBRE primero y por id como respaldo: el id de los ítems de LTI
    cambia entre aulas (ver la nota de arriba), así que emparejar por id
    perdería el ítem justo en las aulas donde está instalado con otro número.
    El nombre se compara normalizado porque Canvas lo devuelve con las tildes
    y mayúsculas que tenga puesta la instalación.
    """
    buscada = normalizar_titulo(etiqueta)
    for item in items:
        if normalizar_titulo(item.etiqueta) == buscada:
            return item
    if tab_id:
        for item in items:
            if item.tab_id == tab_id:
                return item
    return None


def _fila_navegacion(aula: dict, item: str, resultado: str, tab_id: str = "",
                     antes: str = "", despues: str = "", detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"], "item": item, "tab_id": tab_id,
        "estado_antes": antes, "estado_despues": despues,
        "resultado": resultado, "detalle": detalle, "url": aula["url"],
    }


def cambiar_navegacion(client: CanvasClient, aula: dict, etiqueta: str,
                       ocultar: bool, tab_id: str = "",
                       simular: bool = True) -> dict:
    """Habilita o deshabilita UN ítem en UN aula. Devuelve su fila.

    No lanza: el aula que no tiene el ítem, o cuya sección está vacía, son
    resultados que hay que reportar por aula y no motivos para tumbar el lote.
    """
    objetivo = ESTADO_OCULTO if ocultar else ESTADO_VISIBLE
    try:
        items = leer_navegacion(client, aula["curso_id"])
    except CanvasAPIError as e:
        return _fila_navegacion(aula, etiqueta, RESULTADO_ERROR,
                                detalle=f"no se pudo leer la navegación — {e.status_code or 'sin respuesta'}")

    item = buscar_item(items, etiqueta, tab_id)
    if item is None:
        # Que el aula no lo tenga no es un fallo: "Office 365" solo está
        # instalado en parte de las aulas, y eso es información del informe.
        return _fila_navegacion(aula, etiqueta, RESULTADO_NO_ESTA)

    antes = item.estado

    if not item.administrable:
        return _fila_navegacion(aula, etiqueta, RESULTADO_ERROR, item.tab_id, antes,
                                antes, "Canvas no permite administrar este ítem")

    # Una sección vacía ya está invisible para el estudiante: deshabilitarla no
    # cambia nada, y habilitarla tampoco la hace aparecer. Canvas contesta 200
    # en los dos casos, así que el "no pasó nada" hay que decirlo aquí.
    if item.vacio:
        return _fila_navegacion(
            aula, etiqueta, RESULTADO_SIN_EFECTO, item.tab_id, antes, antes,
            "Canvas la oculta por estar vacía; reaparecerá sola cuando tenga contenido")

    if item.oculto == ocultar:
        return _fila_navegacion(aula, etiqueta, RESULTADO_SIN_CAMBIO, item.tab_id,
                                antes, antes)
    if simular:
        return _fila_navegacion(aula, etiqueta, RESULTADO_SIMULADA, item.tab_id,
                                antes, objetivo)

    ok, detalle = _put(client, f"courses/{aula['curso_id']}/tabs/{item.tab_id}",
                       {"hidden": "true" if ocultar else "false"})
    return _fila_navegacion(aula, etiqueta,
                            RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                            item.tab_id, antes, objetivo if ok else antes, detalle)


def catalogo_navegacion(client: CanvasClient, aulas: Sequence[dict]
                        ) -> Tuple[List[ItemNavegacion], Optional[dict]]:
    """Los ítems que se pueden elegir, leídos de UN aula de muestra.

    Una llamada en vez de 1237: el catálogo es casi idéntico en todas (21 de
    los 23 ítems vistos coinciden en toda la muestra). Lo que NO sale aquí son
    los ítems que solo tienen algunas aulas —"Office 365" está en unas
    pocas—, y por eso el menú deja además escribir un nombre a mano.
    """
    for aula in aulas:
        try:
            items = leer_navegacion(client, aula["curso_id"])
        except CanvasAPIError:
            continue  # aula sin permisos: se prueba con la siguiente
        if items:
            return items, aula
    return [], None


def elegir_items(items: Sequence[ItemNavegacion]) -> List[Tuple[str, str]]:
    """Los ítems sobre los que actuar, como (etiqueta, tab_id).

    Se admiten varios ("3,7") porque la pregunta real casi nunca es por uno
    solo, y un nombre escrito a mano para los ítems que el aula de muestra no
    tenga.
    """
    administrables = [i for i in items if i.administrable]
    print(Fore.CYAN + "\n  Ítems de la navegación del aula de muestra:")
    for numero, item in enumerate(administrables, start=1):
        color = {ESTADO_OCULTO: Fore.YELLOW, ESTADO_VACIO: Fore.WHITE}.get(
            item.estado, Fore.GREEN)
        print(color + f"   {numero:2}. {item.etiqueta:<28} {item.estado}")
    for item in items:
        if not item.administrable:
            print(Fore.WHITE + Style.DIM + f"       {item.etiqueta:<28} "
                                           "(Canvas no permite administrarlo)")

    print(Fore.WHITE + "\n  Escribe los números separados por coma (p. ej. 3,7), o el")
    print(Fore.WHITE + "  nombre exacto si el ítem no está en esta lista. ENTER cancela.")
    respuesta = input(Fore.YELLOW + "\nÍtems: " + Style.RESET_ALL).strip()
    if not respuesta:
        return []

    elegidos: List[Tuple[str, str]] = []
    for trozo in (t.strip() for t in respuesta.split(",") if t.strip()):
        if trozo.isdigit() and 1 <= int(trozo) <= len(administrables):
            item = administrables[int(trozo) - 1]
            elegidos.append((item.etiqueta, item.tab_id))
            continue
        item = buscar_item(items, trozo)
        if item and not item.administrable:
            print(Fore.RED + f"  «{item.etiqueta}»: Canvas no permite administrarlo. Se omite.")
            continue
        # Un nombre que no está en la muestra se acepta igual: puede existir en
        # otras aulas, y es justo para eso que se puede escribir a mano.
        elegidos.append((item.etiqueta if item else trozo, item.tab_id if item else ""))

    # Sin duplicados y en el orden en que se escribieron: elegir "3,3" no debe
    # aplicar dos veces la misma escritura sobre las mismas aulas.
    unicos: List[Tuple[str, str]] = []
    for elegido in elegidos:
        if elegido not in unicos:
            unicos.append(elegido)
    return unicos


def ejecutar_navegacion(client: CanvasClient, inventario: Inventario,
                        ocultar: bool) -> Optional[Path]:
    """Habilita o deshabilita ítems de navegación en las Aulas Máster elegidas."""
    verbo = "deshabilitar" if ocultar else "habilitar"
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo(f"🧭 Navegación: {verbo} ítems — ESCRIBE EN CANVAS")

    elegidas = _elegir_alcance(inventario, aulas, client, inventario.solo_master)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    print(Fore.WHITE + "\n  Leyendo los ítems de un aula de muestra…")
    items, muestra = catalogo_navegacion(client, elegidas)
    if not items:
        print(Fore.RED + "  No se pudo leer la navegación de ninguna aula.")
        return None
    print(Fore.WHITE + f"  Muestra: {muestra['sis_id']} — {muestra['nombre_curso']}")

    elegidos = elegir_items(items)
    if not elegidos:
        print(Fore.YELLOW + "Cancelado.")
        return None

    print(Fore.CYAN + Style.BRIGHT + f"\n  Se van a {verbo}: "
                                     + ", ".join(f"«{e}»" for e, _ in elegidos))
    print(Fore.WHITE + f"  Sobre {_n(len(elegidas), 'aula')} · "
                       f"{_n(len(elegidas) * len(elegidos), 'escritura')} como máximo")
    print(Fore.WHITE + "  Hay que leer la navegación de cada aula para saber cuáles hay\n"
                       "  que tocar, así que se visitan todas.")

    if not ocultar:
        vacios = [e for e, tid in elegidos
                  if (i := buscar_item(items, e, tid)) is not None and i.vacio]
        if vacios:
            print(Fore.YELLOW + f"\n  ⚠️  {', '.join(vacios)}: Canvas los oculta por estar "
                                "VACÍOS.\n     Habilitarlos no los hará visibles — "
                                "reaparecen solos cuando tengan\n     contenido. Salen en el "
                                "informe como «sin efecto».")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas {verbo.upper()} {_n(len(elegidos), 'ítem')} en "
            f"{_n(len(elegidas), 'aula')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas: List[dict] = []
    errores: List[dict] = []
    for etiqueta, tab_id in elegidos:
        parciales, fallos = _revisar_en_paralelo(
            lambda aula, e=etiqueta, t=tab_id: cambiar_navegacion(
                client, aula, e, ocultar, t, simular),
            elegidas, descripcion=f"  {etiqueta[:18]}")
        filas.extend(parciales)
        errores.extend(fallos)

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"navegacion_{verbo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen",
              _resumen_navegacion(elegidos, filas, ocultar, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_NAVEGACION)
        _hoja(writer, "Sin_Efecto",
              [f for f in filas if f["resultado"] == RESULTADO_SIN_EFECTO],
              COLUMNAS_NAVEGACION)
        _hoja(writer, "No_Lo_Tienen",
              [f for f in filas if f["resultado"] == RESULTADO_NO_ESTA],
              COLUMNAS_NAVEGACION)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_NAVEGACION)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    sin_efecto = [f for f in filas if f["resultado"] == RESULTADO_SIN_EFECTO]
    no_lo_tienen = [f for f in filas if f["resultado"] == RESULTADO_NO_ESTA]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: cambiarían {_n(len(cambiadas), 'ítem')}. "
                          "No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'ítem')} {verbo[:-1]}ado(s) · "
                           f"{_n(len(filas) - len(cambiadas), 'sin cambio')}")
    if sin_efecto:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(sin_efecto), 'caso')} sin efecto: la sección está "
                            "vacía (hoja 'Sin_Efecto').")
    if no_lo_tienen:
        print(Fore.WHITE + f"   ℹ️  {_n(len(no_lo_tienen), 'aula')} no tiene(n) ese ítem "
                           "(hoja 'No_Lo_Tienen').")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'caso')} falló (hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_navegacion(elegidos: Sequence[Tuple[str, str]], filas: Sequence[dict],
                        ocultar: bool, simular: bool, errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    resumen = [
        {"indicador": "Acción", "valor": "Deshabilitar" if ocultar else "Habilitar"},
        {"indicador": "Ítems", "valor": ", ".join(e for e, _ in elegidos)},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Casos revisados (ítem × aula)", "valor": len(filas)},
        {"indicador": "Cambiados" if not simular else "Cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Ya estaban así", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Sin efecto (sección vacía)", "valor": _cuenta(RESULTADO_SIN_EFECTO)},
        {"indicador": "Aulas que no tienen el ítem", "valor": _cuenta(RESULTADO_NO_ESTA)},
        {"indicador": "Rechazados por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]
    for etiqueta, _ in elegidos:
        del_item = [f for f in filas if f["item"] == etiqueta]
        resumen.append({
            "indicador": f"«{etiqueta}» — cambiados",
            "valor": sum(1 for f in del_item if f["resultado"] in
                         (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)),
        })
    return resumen


# ── Configuración del aula: orden de la navegación ───────────────────────
#
# ESCRIBE EN CANVAS. El mismo endpoint que habilitar/deshabilitar
# (PUT courses/:id/tabs/:tab_id) pero mandando `position`.
#
# NO TOCA LA VISIBILIDAD, a propósito. Canvas admite `position` y `hidden` en
# el mismo PUT —comprobado—, pero son dos decisiones distintas: qué se ve lo
# resuelve habilitar/deshabilitar, y mezclarlas aquí haría que reordenar
# cambiara en silencio lo que cada aula muestra.
#
# `position` INSERTA, NO ASIGNA. Al mover un ítem a la posición 4, todos los
# de abajo corren un puesto (comprobado en el aula 76519: Módulos de la 13 a
# la 4 desplazó a los demás sin dejar huecos). Por eso el orden NO se aplica
# mandando a cada ítem el número que ocupa en la lista: se colocan de arriba
# abajo, uno a uno, y cada uno se inserta sobre el estado que dejó el
# anterior. Mandar los números de la lista de golpe dejaría el menú en un
# orden que no es el pedido.
#
# Una posición fuera de rango se rechaza con
# `400 {"error":"La ubicación de la pestaña no es válida"}`, así que los
# destinos se calculan sobre los ítems QUE EL AULA TIENE y no sobre la
# longitud de la lista: las aulas no traen todas los mismos ítems.

# El orden canónico. Los ítems no nombrados aquí —SCORM entre ellos, por
# decisión del área— conservan su orden relativo detrás de los nombrados.
# Se comparan normalizados (ver `normalizar_titulo`), así que las tildes y
# mayúsculas de cada instalación no importan.
ORDEN_CANONICO = (
    "Página de Inicio",
    "Chat",
    "Anuncios",
    "Microsoft Education",
    "Tareas",
    "Evaluaciones",
    "Foros de discusión",
    "Calificaciones",
    "Personas",
    "Módulos",
    "Páginas",
    "Archivos",
    "Búsqueda con IgniteAI",
    "Bancos de ítems",
    "Analíticas del curso",
    "Lucid (pizarra)",
    "Rúbricas",
    "Competencias",
    "Programa del curso",
    "Colaboraciones",
    "Office 365",
)

RESULTADO_YA_ORDENADA = "Ya estaba en ese orden"

COLUMNAS_ORDEN = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "resultado", "movimientos", "orden_antes", "orden_despues",
    "no_nombrados", "detalle", "url",
]


def orden_objetivo(items: Sequence[ItemNavegacion],
                   canonico: Sequence[str] = ORDEN_CANONICO) -> List[ItemNavegacion]:
    """Los ítems del aula en el orden canónico.

    Los nombrados van primero y en el orden de la lista; los demás detrás,
    conservando el orden relativo que ya tenían. Así una LTI que se instale
    mañana no desaparece del menú ni obliga a tocar el código: simplemente
    queda al final, que es donde el área decidió dejar también a SCORM.
    """
    por_nombre = {normalizar_titulo(c): i for i, c in enumerate(canonico)}

    def clave(item_con_indice):
        indice, item = item_con_indice
        rango = por_nombre.get(normalizar_titulo(item.etiqueta))
        # Los no nombrados van después (len(canonico)) y entre ellos se
        # ordenan por la posición que ya ocupaban, no alfabéticamente.
        return (len(canonico), indice) if rango is None else (rango, indice)

    return [item for _, item in sorted(enumerate(items), key=clave)]


def movimientos_para_ordenar(items: Sequence[ItemNavegacion],
                             canonico: Sequence[str] = ORDEN_CANONICO
                             ) -> List[Tuple[ItemNavegacion, int]]:
    """Los PUT necesarios para dejar el aula en el orden canónico.

    Se simula el desplazamiento que hace Canvas: se recorre el objetivo de
    arriba abajo y, cuando un ítem no está donde toca, se anota su
    movimiento y se reordena la lista en memoria igual que la reordenaría
    Canvas. Los ítems que ya están en su sitio no generan escritura, que en
    aulas ya ordenadas significa CERO llamadas.
    """
    objetivo = orden_objetivo(items, canonico)
    actual = list(items)
    movimientos: List[Tuple[ItemNavegacion, int]] = []

    for destino, item in enumerate(objetivo):
        # `home` y `settings` no se pueden administrar: Canvas responde 400.
        if not item.administrable:
            continue
        actual_idx = next(i for i, x in enumerate(actual) if x.tab_id == item.tab_id)
        if actual_idx == destino:
            continue
        actual.insert(destino, actual.pop(actual_idx))
        # Canvas numera desde 1, la lista desde 0.
        movimientos.append((item, destino + 1))

    return movimientos


def _fila_orden(aula: dict, resultado: str, movimientos: int = 0,
                antes: str = "", despues: str = "", no_nombrados: str = "",
                detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"], "resultado": resultado,
        "movimientos": movimientos, "orden_antes": antes,
        "orden_despues": despues, "no_nombrados": no_nombrados,
        "detalle": detalle, "url": aula["url"],
    }


def ordenar_navegacion(client: CanvasClient, aula: dict,
                       simular: bool = True) -> dict:
    """Deja la navegación de UN aula en el orden canónico. Devuelve su fila.

    No lanza: un aula que no se pueda leer o que Canvas rechace es un
    resultado que se reporta, no un motivo para tumbar el lote.
    """
    try:
        items = leer_navegacion(client, aula["curso_id"])
    except CanvasAPIError as e:
        return _fila_orden(aula, RESULTADO_ERROR,
                           detalle=f"no se pudo leer la navegación — {e.status_code or 'sin respuesta'}")
    if not items:
        return _fila_orden(aula, RESULTADO_ERROR, detalle="el aula no devolvió ítems")

    antes = " > ".join(i.etiqueta for i in items)
    objetivo = orden_objetivo(items)
    despues = " > ".join(i.etiqueta for i in objetivo)
    nombrados = {normalizar_titulo(c) for c in ORDEN_CANONICO}
    # Los que la lista no nombra quedan al final; se dicen en el informe para
    # que nadie tenga que deducir por qué están ahí.
    no_nombrados = "; ".join(i.etiqueta for i in items
                             if normalizar_titulo(i.etiqueta) not in nombrados
                             and i.administrable)

    movimientos = movimientos_para_ordenar(items)
    if not movimientos:
        return _fila_orden(aula, RESULTADO_YA_ORDENADA, 0, antes, antes, no_nombrados)
    if simular:
        return _fila_orden(aula, RESULTADO_SIMULADA, len(movimientos),
                           antes, despues, no_nombrados)

    for item, destino in movimientos:
        ok, detalle = _put(client, f"courses/{aula['curso_id']}/tabs/{item.tab_id}",
                           {"position": destino})
        if not ok:
            # Se para en el primer fallo: seguir moviendo sobre un orden que
            # ya no es el previsto dejaría el menú peor que como estaba.
            return _fila_orden(aula, RESULTADO_ERROR, len(movimientos), antes, despues,
                               no_nombrados, f"«{item.etiqueta}» -> {destino}: {detalle}")

    return _fila_orden(aula, RESULTADO_CAMBIADA, len(movimientos), antes, despues,
                       no_nombrados)


def ejecutar_orden(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Aplica el orden canónico de navegación a las Aulas Máster elegidas."""
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo("↕️  Orden de la navegación — ESCRIBE EN CANVAS")
    print(Fore.WHITE + "  Se deja el menú lateral en este orden:")
    for numero, etiqueta in enumerate(ORDEN_CANONICO, start=1):
        print(Fore.WHITE + f"   {numero:2}. {etiqueta}")
    print(Fore.WHITE + "\n  Los ítems que no estén en la lista (SCORM, y cualquier LTI que se\n"
                       "  instale después) quedan detrás, conservando su orden actual.")
    print(Fore.CYAN + "  La visibilidad NO se toca: para eso están habilitar y deshabilitar.")

    elegidas = _elegir_alcance(inventario, aulas, client, inventario.solo_master)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    print(Fore.WHITE + f"\n  Aulas elegidas: {len(elegidas)}")
    print(Fore.WHITE + "  Hay que leer la navegación de cada una para saber qué mover,\n"
                       "  así que se visitan todas. Las que ya estén ordenadas no se tocan.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas REORDENAR la navegación de {_n(len(elegidas), 'aula')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(
        lambda aula: ordenar_navegacion(client, aula, simular),
        elegidas, descripcion="  Ordenando")

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"navegacion_orden_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_orden(filas, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_ORDEN)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_ORDEN)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    ya_estaban = [f for f in filas if f["resultado"] == RESULTADO_YA_ORDENADA]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: se reordenarían {_n(len(cambiadas), 'aula')} "
                          f"({sum(f['movimientos'] for f in cambiadas)} movimientos) · "
                          f"{_n(len(ya_estaban), 'aula')} ya está(n) en orden. "
                          "No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(cambiadas), 'aula')} reordenada(s) · "
                           f"{_n(len(ya_estaban), 'aula')} ya estaba(n) en orden")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló (hoja 'Fallidas'). "
                         "El reordenamiento se detiene en el primer fallo de cada aula.")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_orden(filas: Sequence[dict], simular: bool, errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    return [
        {"indicador": "Acción", "valor": "Reordenar la navegación"},
        {"indicador": "Orden aplicado", "valor": " > ".join(ORDEN_CANONICO)},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Reordenadas" if not simular else "Se reordenarían",
         "valor": len(cambiadas)},
        {"indicador": "Ya estaban en ese orden", "valor": _cuenta(RESULTADO_YA_ORDENADA)},
        {"indicador": "Movimientos (PUT) en total",
         "valor": sum(f["movimientos"] for f in cambiadas)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


def menu_navegacion(client: CanvasClient, sesion: "Sesion") -> None:
    """Habilitar, deshabilitar y reordenar los ítems del menú lateral."""
    recorrer_menu("🧭 Navegación del curso", [
        Opcion("👁️  Habilitar ítems (hacerlos visibles)  ✏️ ESCRIBE EN CANVAS",
               lambda: _generar(lambda: ejecutar_navegacion(
                   client, sesion.datos(), ocultar=False))),
        Opcion("🚫 Deshabilitar ítems (ocultarlos)  ✏️ ESCRIBE EN CANVAS",
               lambda: _generar(lambda: ejecutar_navegacion(
                   client, sesion.datos(), ocultar=True))),
        Opcion("↕️  Reordenar los ítems al orden canónico  ✏️ ESCRIBE EN CANVAS",
               lambda: _generar(lambda: ejecutar_orden(client, sesion.datos()))),
    ])


def aulas_para_lti(inventario: Inventario, solo_sin_lti: bool = False,
                   client: Optional[CanvasClient] = None,
                   herramienta: Optional[HerramientaLTI] = None) -> Optional[List[dict]]:
    """Las aulas máster sobre las que actuar. None si se cancela.

    Con `solo_sin_lti` hace primero una pasada de lectura y se queda con las
    que no tienen la herramienta: crearla es lo único donde el alcance no se
    puede elegir a ojo, porque cuáles faltan no se sabe hasta preguntarlo.
    """
    elegidas = _elegir_alcance(inventario, inventario.objetivo, None,
                               inventario.solo_master)
    if elegidas is None or not solo_sin_lti:
        return elegidas

    print(Fore.WHITE + f"\n  Buscando cuáles de las {len(elegidas)} no tienen la LTI...")
    estados, _ = _revisar_en_paralelo(
        lambda aula: leer_estado_lti(client, aula, herramienta), elegidas,
        descripcion="  Revisando")
    faltan = [e.aula for e in estados if not e.existe and not e.aviso]
    print(Fore.CYAN + f"  {_n(len(faltan), 'aula')} sin la LTI.")
    return faltan


def cursos_por_id_como_aulas(client: CanvasClient) -> Optional[List[dict]]:
    """Cursos pegados por ID, en el mismo formato de fila que las aulas máster.

    Es la vía del punto 6: crear la LTI en CUALQUIER curso, no solo en los de
    los periodos 105/106. Se reutiliza `pedir_cursos_por_id` del toolkit, que
    ya tolera un ID mal pegado sin perder los demás, y `fila_de_curso` para
    que el resto del motor no note la diferencia.
    """
    seleccion = pedir_cursos_por_id(client)
    if not seleccion:
        return None
    return [fila_de_curso(curso, periodo.term_id, periodo.etiqueta)
            for periodo, cursos in seleccion for curso in cursos]


def pedir_url_lti(herramienta: HerramientaLTI) -> Optional[str]:
    """La URL de la LTI a crear. ENTER acepta la de la herramienta."""
    print(Fore.CYAN + f"\n  URL de la LTI. ENTER usa la de «{herramienta.nombre}»:")
    print(Fore.WHITE + f"  {herramienta.url}")
    escrita = input(Fore.YELLOW + "\nURL: " + Style.RESET_ALL).strip()
    if not escrita:
        return herramienta.url
    if not escrita.lower().startswith(("http://", "https://")):
        print(Fore.RED + "  Eso no parece una URL. Cancelado.")
        return None
    return escrita


def menu_lti(client: CanvasClient, sesion: "Sesion",
             herramienta: HerramientaLTI) -> None:
    """Las seis operaciones sobre la LTI de la página de Tareas."""

    def _con_alcance(accion, hacer, aviso="", solo_sin_lti=False):
        aulas = aulas_para_lti(sesion.datos(), solo_sin_lti, client, herramienta)
        if aulas is None:
            print(Fore.YELLOW + "Cancelado.")
            return
        ejecutar_accion_lti(client, aulas, herramienta, accion, hacer, aviso)

    def _crear_por_id():
        aulas = cursos_por_id_como_aulas(client)
        if not aulas:
            print(Fore.YELLOW + "Cancelado.")
            return
        url = pedir_url_lti(herramienta)
        if url is None:
            return
        ejecutar_accion_lti(
            client, aulas, herramienta, ACCION_CREAR,
            lambda aula, simular: accion_crear_lti(client, aula, herramienta,
                                                   simular, url),
            aviso=f"Se creará apuntando a: {url}")

    recorrer_menu(f"🧰 {herramienta.nombre}", [
        Opcion("📋 Informe: nombre, grupo, publicación y URL",
               lambda: _generar(lambda: generar_informe_lti(
                   client, sesion.datos(), herramienta))),
        Opcion(f"✏️  Renombrar la LTI a «{herramienta.nombre}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_NOMBRE,
                   lambda aula, sim: accion_renombrar_lti(client, aula, herramienta, sim)))),
        Opcion(f"✏️  Renombrar el grupo a «{herramienta.grupo}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_GRUPO,
                   lambda aula, sim: accion_renombrar_grupo(client, aula, herramienta, sim),
                   aviso="⚠️  El grupo se renombra ENTERO: arrastra a todas las "
                         "actividades que vivan dentro (ver 'otras_en_el_grupo' "
                         "en el informe)."))),
        Opcion("✏️  Publicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_PUBLICAR,
                   lambda aula, sim: accion_publicacion_lti(client, aula, herramienta,
                                                            True, sim)))),
        Opcion("✏️  Despublicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_DESPUBLICAR,
                   lambda aula, sim: accion_publicacion_lti(client, aula, herramienta,
                                                            False, sim)))),
        Opcion("✏️  Crear la LTI en las aulas que no la tengan  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_CREAR,
                   lambda aula, sim: accion_crear_lti(client, aula, herramienta, sim),
                   solo_sin_lti=True))),
        Opcion("✏️  Crear la LTI en cursos por ID (cualquier curso)  ESCRIBE",
               lambda: _generar(_crear_por_id)),
    ])


def menu_anuncios(client: CanvasClient, sesion: "Sesion") -> None:
    """Activar (preguntando cuántos) o desactivar los anuncios de la portada."""
    opcion = elegir_opcion("📢 Anuncios recientes en la página de inicio", [
        "Activar y fijar cuántos anuncios se muestran",
        "Desactivar (no se toca el número configurado)",
        "Volver",
    ])
    if opcion == "3":
        return
    if opcion == "2":
        _generar(lambda: ejecutar_ajuste(client, sesion.datos(), ajuste_anuncios(False)))
        return

    limite = pedir_limite_anuncios()
    if limite is None:
        print(Fore.YELLOW + "Cancelado.")
        return
    _generar(lambda: ejecutar_ajuste(client, sesion.datos(),
                                     ajuste_anuncios(True, limite)))


# ── Herramientas del profesor: la LTI de la página de Tareas ─────────────
#
# "Validación de módulo" no es una herramienta suelta: es una ACTIVIDAD con
# submission_types=["external_tool"], 0 puntos, que apunta a la URL de la
# encuesta. Lo que en la interfaz se ve como "el bloque donde está" es su
# GRUPO DE TAREAS (assignment_group). Por eso vive aquí y no en Contenidos:
# lo que se hace con ella —normalizar su nombre, su grupo y su publicación—
# es configuración del aula, no material de estudio.
#
# SE IDENTIFICA POR LA URL, NUNCA POR EL NOMBRE. El nombre es justamente lo
# que está mal y hay que corregir: en la muestra real hay aulas que la llaman
# "Validación del módulo". Buscarla por nombre dejaría fuera exactamente las
# que hay que arreglar.

@dataclass(frozen=True)
class HerramientaLTI:
    """Una LTI de la página de Tareas, con el nombre y el grupo que debe tener.

    Está parametrizado porque hay más de una con esta forma: junto a
    "Validación de módulo" convive "Creación de preguntas"
    (.../pregunta/lticanvas), en el mismo grupo y con el mismo patrón. Darle
    el mismo tratamiento es añadir una constante, no reescribir el motor.
    """
    nombre: str
    url: str
    grupo: str
    slug: str


VALIDACION_MODULO = HerramientaLTI(
    nombre="Validación de módulo",
    url="https://academico.poligran.edu.co/encuesta/lticanvas",
    grupo="Herramientas del profesor",
    slug="validacion_modulo")

# Cómo se crea una que falta: igual que las que ya existen (0 puntos y
# DESPUBLICADA). Crearla distinta dejaría el aula nueva fuera de línea con
# las demás justo en el proceso que existe para uniformarlas.
PUNTOS_LTI = 0
PUBLICADA_AL_CREAR = False

COLUMNAS_LTI = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "tiene_lti", "nombre_actual", "nombre_ok", "grupo_actual",
    "grupo_ok", "publicada", "url_ok", "url_actual", "otras_en_el_grupo",
    "actividad_id", "grupo_id", "aviso", "url",
]

COLUMNAS_ACCION_LTI = [
    "periodo_id", "curso_id", "sis_id", "nombre_curso", "accion",
    "valor_antes", "valor_despues", "resultado", "detalle", "url",
]


@dataclass
class EstadoLTI:
    """Lo que un curso tiene hoy de esa herramienta."""
    aula: dict
    actividad: Optional[dict] = None
    grupo: Optional[dict] = None
    hermanas: List[str] = field(default_factory=list)
    aviso: str = ""

    @property
    def existe(self) -> bool:
        return self.actividad is not None


def leer_estado_lti(client: CanvasClient, aula: dict,
                    herramienta: HerramientaLTI) -> EstadoLTI:
    """Busca la LTI en un curso y devuelve su estado. No lanza."""
    estado = EstadoLTI(aula=aula)
    course_id = aula["curso_id"]
    try:
        actividades = list(client.paginate(
            f"courses/{course_id}/assignments", params={"per_page": 100},
            operation=f"Actividades del curso {course_id}"))
        grupos = {g["id"]: g for g in client.paginate(
            f"courses/{course_id}/assignment_groups", params={"per_page": 100},
            operation=f"Grupos de tareas del curso {course_id}")}
    except Exception as e:  # noqa: BLE001
        estado.aviso = f"no se pudo leer: {type(e).__name__}"
        return estado

    for actividad in actividades:
        url = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "")
        if herramienta.url in url:
            estado.actividad = actividad
            break

    if estado.actividad is None:
        return estado

    grupo_id = estado.actividad.get("assignment_group_id")
    estado.grupo = grupos.get(grupo_id)
    # Qué más vive en ese grupo: renombrarlo los arrastra a todos, así que
    # quien decide hacerlo tiene que poder ver a quién se lleva por delante.
    estado.hermanas = [str(a.get("name") or "") for a in actividades
                       if a.get("assignment_group_id") == grupo_id
                       and a["id"] != estado.actividad["id"]]
    return estado


def _fila_lti(estado: EstadoLTI, herramienta: HerramientaLTI) -> dict:
    aula = estado.aula
    actividad = estado.actividad or {}
    grupo = estado.grupo or {}
    nombre = str(actividad.get("name") or "")
    grupo_nombre = str(grupo.get("name") or "")
    url_actual = str((actividad.get("external_tool_tag_attributes") or {}).get("url") or "")

    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "tiene_lti": "Sí" if estado.existe else "No",
        "nombre_actual": nombre,
        "nombre_ok": _booleano(nombre == herramienta.nombre) if estado.existe else "",
        "grupo_actual": grupo_nombre,
        "grupo_ok": _booleano(grupo_nombre == herramienta.grupo) if estado.existe else "",
        "publicada": _booleano(actividad.get("published")) if estado.existe else "",
        "url_ok": _booleano(herramienta.url in url_actual) if estado.existe else "",
        "url_actual": url_actual,
        "otras_en_el_grupo": "; ".join(estado.hermanas),
        "actividad_id": actividad.get("id", ""),
        "grupo_id": grupo.get("id", ""),
        "aviso": estado.aviso,
        "url": aula["url"],
    }


def generar_informe_lti(client: CanvasClient, inventario: Inventario,
                        herramienta: HerramientaLTI) -> Optional[Path]:
    """Informe 1: qué cursos tienen la LTI, cómo se llama y dónde está."""
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo(f"🧰 {herramienta.nombre} — inventario (solo lectura)")
    print(Fore.WHITE + f"Se busca por URL ({herramienta.url}),\nno por nombre: el nombre "
                       "es justo lo que puede estar mal.")

    estados, errores = _revisar_en_paralelo(
        lambda aula: leer_estado_lti(client, aula, herramienta), aulas)
    filas = [_fila_lti(e, herramienta) for e in estados]

    con = [f for f in filas if f["tiene_lti"] == "Sí"]
    path = OUTPUT_DIR / f"lti_{herramienta.slug}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_lti(filas, herramienta, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_LTI)
        _hoja(writer, "Sin_La_LTI",
              [f for f in filas if f["tiene_lti"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Nombre_Distinto",
              [f for f in con if f["nombre_ok"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Grupo_Distinto",
              [f for f in con if f["grupo_ok"] == "No"], COLUMNAS_LTI)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con), 'aula')} con la LTI de {len(filas)} · "
                       f"{sum(1 for f in con if f['nombre_ok'] == 'No')} con otro nombre · "
                       f"{sum(1 for f in con if f['grupo_ok'] == 'No')} con otro grupo")
    return path


def _resumen_lti(filas: Sequence[dict], herramienta: HerramientaLTI,
                 errores: int) -> List[dict]:
    con = [f for f in filas if f["tiene_lti"] == "Sí"]

    def _cuenta(campo, valor):
        return sum(1 for f in con if f[campo] == valor)

    return [
        {"indicador": "Herramienta", "valor": herramienta.nombre},
        {"indicador": "URL con la que se identifica", "valor": herramienta.url},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": "Con la LTI", "valor": len(con)},
        {"indicador": "SIN la LTI", "valor": len(filas) - len(con)},
        {"indicador": f"Se llaman «{herramienta.nombre}»", "valor": _cuenta("nombre_ok", "Sí")},
        {"indicador": "Se llaman de otra forma", "valor": _cuenta("nombre_ok", "No")},
        {"indicador": f"En el grupo «{herramienta.grupo}»", "valor": _cuenta("grupo_ok", "Sí")},
        {"indicador": "En un grupo con otro nombre", "valor": _cuenta("grupo_ok", "No")},
        {"indicador": "Publicadas", "valor": _cuenta("publicada", "Sí")},
        {"indicador": "Despublicadas", "valor": _cuenta("publicada", "No")},
        {"indicador": "Con avisos de lectura", "valor": sum(1 for f in filas if f["aviso"])},
        {"indicador": "No se pudieron revisar", "valor": errores},
    ]


# ── Acciones sobre la LTI ────────────────────────────────────────────────

ACCION_NOMBRE = "Renombrar la LTI"
ACCION_GRUPO = "Renombrar el grupo"
ACCION_PUBLICAR = "Publicar la LTI"
ACCION_DESPUBLICAR = "Despublicar la LTI"
ACCION_CREAR = "Crear la LTI"


def _fila_accion(aula: dict, accion: str, resultado: str, antes: Any = "",
                 despues: Any = "", detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"], "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"], "nombre_curso": aula["nombre_curso"],
        "accion": accion, "valor_antes": antes, "valor_despues": despues,
        "resultado": resultado, "detalle": detalle, "url": aula["url"],
    }


def _put(client: CanvasClient, endpoint: str, datos: dict) -> Tuple[bool, str]:
    respuesta = client.request("PUT", endpoint, data=datos)
    if 200 <= respuesta.status_code < 300:
        return True, ""
    return False, f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}"


def accion_renombrar_lti(client, aula, herramienta, simular) -> dict:
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = str(estado.actividad.get("name") or "")
    if actual == herramienta.nombre:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_SIN_CAMBIO, actual, actual)
    if simular:
        return _fila_accion(aula, ACCION_NOMBRE, RESULTADO_SIMULADA, actual, herramienta.nombre)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignments/{estado.actividad['id']}",
                       {"assignment[name]": herramienta.nombre})
    return _fila_accion(aula, ACCION_NOMBRE,
                        RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, herramienta.nombre if ok else actual, detalle)


def accion_renombrar_grupo(client, aula, herramienta, simular) -> dict:
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe or not estado.grupo:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = str(estado.grupo.get("name") or "")
    # Se arrastra a todo lo que viva en el grupo; queda anotado en el detalle
    # para que el informe diga a quién se llevó por delante.
    arrastra = f"arrastra: {'; '.join(estado.hermanas)}" if estado.hermanas else ""
    if actual == herramienta.grupo:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_SIN_CAMBIO, actual, actual, arrastra)
    if simular:
        return _fila_accion(aula, ACCION_GRUPO, RESULTADO_SIMULADA, actual,
                            herramienta.grupo, arrastra)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignment_groups/{estado.grupo['id']}",
                       {"name": herramienta.grupo})
    return _fila_accion(aula, ACCION_GRUPO,
                        RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, herramienta.grupo if ok else actual, detalle or arrastra)


def accion_publicacion_lti(client, aula, herramienta, publicar, simular) -> dict:
    accion = ACCION_PUBLICAR if publicar else ACCION_DESPUBLICAR
    estado = leer_estado_lti(client, aula, herramienta)
    if not estado.existe:
        return _fila_accion(aula, accion, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")
    actual = _booleano(estado.actividad.get("published"))
    objetivo = _booleano(publicar)
    if actual == objetivo:
        return _fila_accion(aula, accion, RESULTADO_SIN_CAMBIO, actual, actual)
    if simular:
        return _fila_accion(aula, accion, RESULTADO_SIMULADA, actual, objetivo)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignments/{estado.actividad['id']}",
                       {"assignment[published]": "true" if publicar else "false"})
    return _fila_accion(aula, accion, RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, objetivo if ok else actual, detalle)


def _grupo_destino(client: CanvasClient, course_id: Any, nombre: str,
                   simular: bool) -> Tuple[Optional[Any], str]:
    """El id del grupo donde crear la LTI, creándolo si no existe.

    Devuelve (id, detalle). En simulación no crea nada: si el grupo falta,
    devuelve None con la nota de que habría que crearlo.
    """
    grupos = list(client.paginate(f"courses/{course_id}/assignment_groups",
                                  params={"per_page": 100},
                                  operation=f"Grupos del curso {course_id}"))
    for grupo in grupos:
        if str(grupo.get("name") or "").strip() == nombre:
            return grupo["id"], ""
    if simular:
        return None, f"habría que crear el grupo «{nombre}»"

    respuesta = client.request("POST", f"courses/{course_id}/assignment_groups",
                               data={"name": nombre})
    if 200 <= respuesta.status_code < 300:
        return (respuesta.json() or {}).get("id"), f"grupo «{nombre}» creado"
    return None, (f"no se pudo crear el grupo: HTTP {respuesta.status_code}")


def accion_crear_lti(client, aula, herramienta, simular, url: Optional[str] = None) -> dict:
    """Crea la LTI en un curso que no la tiene, replicando el patrón existente."""
    url = url or herramienta.url
    estado = leer_estado_lti(client, aula, herramienta)
    if estado.aviso:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=estado.aviso)
    if estado.existe:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIN_CAMBIO,
                            str(estado.actividad.get("name") or ""), "",
                            "ya la tiene; no se crea otra")

    grupo_id, detalle = _grupo_destino(client, aula["curso_id"], herramienta.grupo, simular)
    if simular:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIMULADA, "",
                            herramienta.nombre, detalle)
    if grupo_id is None:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=detalle)

    datos = {
        "assignment[name]": herramienta.nombre,
        "assignment[submission_types][]": "external_tool",
        "assignment[external_tool_tag_attributes][url]": url,
        "assignment[external_tool_tag_attributes][new_tab]": "false",
        "assignment[points_possible]": str(PUNTOS_LTI),
        "assignment[published]": "true" if PUBLICADA_AL_CREAR else "false",
        "assignment[assignment_group_id]": str(grupo_id),
        "assignment[omit_from_final_grade]": "true",
    }
    respuesta = client.request("POST", f"courses/{aula['curso_id']}/assignments", data=datos)
    if 200 <= respuesta.status_code < 300:
        creada = respuesta.json() or {}
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_CAMBIADA, "",
                            herramienta.nombre,
                            f"{detalle} · actividad {creada.get('id')}".strip(" ·"))
    return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, "", "",
                        f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}")


class ConfigDeAccion(Protocol):
    """Lo que `ejecutar_accion_lti` necesita de una configuración.

    Es un Protocol y no una Union para que añadir la cuarta forma que se
    administre no obligue a tocar la firma del tronco: basta con que traiga
    `nombre` —el encabezado de la corrida— y `slug`. `prefijo_archivo` es
    opcional; sin él los informes salen como `lti_<slug>_...`.
    """
    nombre: str
    slug: str


def ejecutar_accion_lti(client: CanvasClient, aulas: Sequence[dict],
                        herramienta: "ConfigDeAccion", accion: str,
                        hacer: Callable[[dict, bool], dict],
                        aviso: str = "",
                        confirmacion_extra: str = "") -> Optional[Path]:
    """Tronco común de las acciones: confirmar, aplicar, informar.

    Sirve a las tres formas que se administran —la LTI de la página de
    Tareas, la que vive en un módulo y los grupos de esa página— porque de
    `herramienta` solo necesita `nombre` (para el encabezado) y cómo
    nombrar el archivo. De ahí `ConfigDeAccion`.
    """
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay cursos sobre los que actuar.")
        return None

    titulo(f"🧰 {accion} «{herramienta.nombre}» — ESCRIBE EN CANVAS")
    print(Fore.WHITE + f"  Cursos elegidos: {len(aulas)}")
    if aviso:
        print(Fore.YELLOW + f"  {aviso}")
    print(Fore.WHITE + "  Hay que leer el contenido de cada curso para saber cuáles\n"
                       "  hay que tocar, así que se visitan todos.")

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas «{accion}» sobre {_n(len(aulas), 'curso')}?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    # Segunda confirmación para lo que no se deshace. Las demás acciones se
    # corrigen volviendo a lanzarlas al revés; un borrado, no.
    if not simular and confirmacion_extra and not confirmar(confirmacion_extra):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(lambda aula: hacer(aula, simular), aulas,
                                          descripcion="  Aplicando")

    sufijo = "_simulado" if simular else ""
    nombre_archivo = accion.lower().replace(" ", "_").replace("la_", "")
    # Las LTI van a `lti_<slug>_...`; quien quiera otro prefijo lo declara.
    base = getattr(herramienta, "prefijo_archivo", None) or f"lti_{herramienta.slug}"
    path = OUTPUT_DIR / f"{base}_{nombre_archivo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen",
              _resumen_accion_lti(accion, herramienta, filas, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_ACCION_LTI)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR], COLUMNAS_ACCION_LTI)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    cambiadas = [f for f in filas
                 if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    sin_cambio = [f for f in filas if f["resultado"] == RESULTADO_SIN_CAMBIO]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    verbo = "cambiarían" if simular else "cambiadas"
    print(Fore.WHITE + f"   {_n(len(cambiadas), 'curso')} {verbo} · "
                       f"{_n(len(sin_cambio), 'curso')} sin cambio")
    if simular:
        print(Fore.CYAN + "   🧪 SIMULACIÓN: no se tocó nada en Canvas.")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'curso')} falló (hoja 'Fallidas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'curso')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_accion_lti(accion: str, herramienta: "ConfigDeAccion",
                        filas: Sequence[dict], simular: bool,
                        errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Acción", "valor": accion},
        {"indicador": "Herramienta", "valor": herramienta.nombre},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Cursos procesados", "valor": len(filas)},
        {"indicador": "Cambiados" if not simular else "Cambiarían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Sin cambio", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Fallidos", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── Gestión de LTI: las que viven dentro de un módulo ────────────────────
#
# OTRA FORMA DE MONTAR UNA LTI, Y POR ESO OTRO MOTOR
# -------------------------------------------------
# `Validación de módulo` (arriba) es una ACTIVIDAD con entrega por LTI, y su
# "bloque" es un grupo de tareas. `LTI_Asistencia_Encuentros` no: es un ÍTEM
# DE MÓDULO de tipo ExternalTool, y su bloque es un MÓDULO de Canvas. Son dos
# objetos distintos, con endpoints distintos y con un publicado/despublicado
# cada uno, así que comparten el tronco de ejecución (`ejecutar_accion_lti`,
# el alcance, la simulación y el informe) pero no la lectura ni la escritura.
#
# SE IDENTIFICA POR LA URL, NUNCA POR EL NOMBRE DEL MÓDULO. Comprobado sobre
# una muestra de 40 aulas de las 1.233: el título del ítem es siempre
# `LTI_Asistencia_Encuentros`, pero el módulo que lo contiene se llama
# `Asistencia` en unas y `Asistencia de encuentros sincrónicos` en otras.
# Buscar el módulo por nombre dejaría fuera un tercio de las aulas.
#
# Lo demás que se vio en esa muestra y que el código tiene que soportar:
#
#   - el módulo trae UN solo ítem (la LTI) en todas;
#   - hay aulas SIN la LTI;
#   - hay aulas con la LTI DOS VECES, en dos módulos distintos. Se actúa
#     sobre las dos y la fila lo dice: dejar una a medias es peor que las dos
#     iguales, y elegir cuál es "la buena" no es decisión de este script.
#
# EL MÓDULO SE TOCA SOLO: `module[skip_content_tags]`
# ---------------------------------------------------
# Publicar un módulo en Canvas arrastra por defecto a su contenido (es el
# "Publicar módulo y todos los elementos" de la interfaz). Aquí no interesa:
# son dos interruptores separados —la LTI y su bloque— y si publicar el
# bloque publicara además la LTI, la opción de publicarla aparte no serviría
# de nada. `skip_content_tags` es lo que la propia interfaz manda cuando se
# elige "Publicar solo el módulo".


@dataclass(frozen=True)
class LtiDeModulo:
    """Una LTI que vive como ítem de un módulo, con la URL que la identifica.

    Mismos campos que `HerramientaLTI`, pero `bloque` es el nombre que el
    módulo DEBE tener, no aquel con el que se le busca: al bloque se llega
    siguiendo al ítem, nunca por su nombre. `nombre` y `slug` son los que lee
    `ejecutar_accion_lti`, que es común a las dos formas.

    Los campos con valor por defecto son los que CAMBIAN entre una LTI y
    otra al crearla, y están aquí —y no como constantes del módulo— porque
    cada LTI administrada quiere lo suyo: la de asistencia nace despublicada
    dentro del bloque y en la misma pestaña; el simulador nace publicado y en
    una pestaña nueva. Tenerlos globales obligaría a cambiar el
    comportamiento de una para añadir la otra.

    `etiqueta` es solo cómo se lee en el menú y en los encabezados; `nombre`
    es el título que el ítem debe tener en Canvas, y hay LTI donde el título
    acordado ("PLEXIN") no dice por sí solo de qué se trata.

    `pista_bloque` es la palabra con la que se reconoce un bloque que YA
    sirve para esta LTI aunque se llame de otra forma, y se usa SOLO al
    crear, para reutilizarlo en vez de dejar dos bloques en la misma aula.
    Nunca para encontrar la LTI: a eso se llega siempre por la URL.
    """
    nombre: str
    url: str
    bloque: str
    slug: str
    etiqueta: str = ""
    etiqueta_crear: str = ""
    pista_bloque: str = ""
    nueva_pestana: bool = False
    bloque_publicado_al_crear: bool = True
    lti_publicada_al_crear: bool = False
    posicion_bloque: int = 1

    @property
    def rotulo(self) -> str:
        """Cómo se nombra en el menú y en los encabezados."""
        return self.etiqueta or self.nombre

    @property
    def dominio(self) -> str:
        """SOLO el host de la URL, que es con lo que de verdad se compara.

        La URL configurada y la guardada en Canvas pueden diferir en la barra
        final, en el esquema o en un parámetro pegado detrás; el host no.

        Y se corta la RUTA a propósito. La de asistencia no tiene
        —`https://ltiasesorias.poligran.edu.co` a secas—, pero la del
        simulador sí (`/ApiPlexin/Auth/AuthorizationCanvas`), y esa ruta
        cambia entre instalaciones: comparar con ella daría "no lo tiene" en
        aulas que sí lo tienen. Es el mismo criterio que `DOMINIO_PLEXIN` en
        el censo de contenidos y que `_herramienta_instalada`.
        """
        sin_esquema = self.url.split("//", 1)[-1].strip("/").lower()
        return sin_esquema.split("/")[0]


# Los nombres son los ACORDADOS, no los que hay hoy: en la muestra de 150
# aulas no los lleva ni una —el ítem se llama `LTI_Asistencia_Encuentros` en
# 146 y el bloque `Asistencia` en 105—, que es justo lo que viene a corregir
# la acción de renombrar. Que el corpus entero esté mal es precisamente la
# razón de identificar por URL: por nombre no se encontraría ninguna.
# Cómo queda un aula donde hay que crearla, copiado de cómo están las demás:
# el bloque publicado y la LTI despublicada dentro. Crearla distinta dejaría
# al aula nueva fuera de línea con las otras mil doscientas justo en el
# proceso que existe para uniformarlas. Y el bloque de primero, que es donde
# están 146 de los 147 medidos.
ASISTENCIA_ENCUENTROS = LtiDeModulo(
    nombre="LTI: Asistencia de encuentros sincrónicos",
    url="https://ltiasesorias.poligran.edu.co",
    bloque="Registro de asistencia",
    slug="asistencia_encuentros",
    etiqueta_crear="Crear la LTI donde falte",
    pista_bloque="asistencia",
    nueva_pestana=False,
    bloque_publicado_al_crear=True,
    lti_publicada_al_crear=False,
    posicion_bloque=1)

# EL SIMULADOR, QUE NO SE MONTA COMO LA DE ASISTENCIA
# ---------------------------------------------------
# Misma forma —ítem de módulo de tipo ExternalTool dentro de un bloque— pero
# tres decisiones distintas, y por eso son campos y no constantes:
#
#   - nace PUBLICADO, y su bloque también: el simulador no se prepara para
#     abrirlo después, se entrega funcionando;
#   - abre en PESTAÑA NUEVA. PLEXIN autentica contra su propio dominio y
#     dentro del iframe de Canvas eso da problemas de cookies de terceros;
#   - el bloque va en la posición 2, detrás de `Registro de asistencia`: los
#     dos se crean de primeros y sin esto se pelearían por el primer puesto
#     según el orden en que se corran las dos opciones del menú.
#
# El título acordado del ítem es `PLEXIN` a secas, que en un menú no dice de
# qué se trata: de ahí `etiqueta`.
SIMULADOR_PLEXIN = LtiDeModulo(
    nombre="PLEXIN",
    url="https://apiplexin.poligran.edu.co/ApiPlexin/Auth/AuthorizationCanvas",
    bloque="Simuladores",
    slug="simulador_plexin",
    etiqueta="Simuladores (PLEXIN)",
    etiqueta_crear="Crear LTI de Simulador donde falte",
    pista_bloque="simulador",
    nueva_pestana=True,
    bloque_publicado_al_crear=True,
    lti_publicada_al_crear=True,
    posicion_bloque=2)

COLUMNAS_LTI_MODULO = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "tiene_lti", "titulo_item", "titulo_ok", "lti_publicada",
    "modulo", "bloque_ok", "modulo_publicado", "items_en_el_modulo",
    "otros_en_el_modulo",
    "veces_en_el_aula", "item_id", "modulo_id", "url_lti", "aviso", "url",
]


@dataclass(frozen=True)
class Ubicacion:
    """Dónde está la LTI dentro de un curso: el ítem y el módulo que lo lleva."""
    modulo: dict
    item: dict
    hermanos: List[str] = field(default_factory=list)


@dataclass
class EstadoLtiModulo:
    """Lo que un curso tiene hoy de esa LTI. Puede no tenerla, o tenerla dos veces."""
    aula: dict
    ubicaciones: List[Ubicacion] = field(default_factory=list)
    aviso: str = ""

    @property
    def existe(self) -> bool:
        return bool(self.ubicaciones)

    @property
    def duplicada(self) -> bool:
        return len(self.ubicaciones) > 1


def leer_estado_lti_modulo(client: CanvasClient, aula: dict,
                           lti: LtiDeModulo) -> EstadoLtiModulo:
    """Busca la LTI en los módulos de un curso y devuelve su estado. No lanza.

    Recorre TODOS los módulos aunque ya haya encontrado uno: las aulas con la
    LTI duplicada existen, y quedarse con la primera es actuar sobre la mitad
    del aula sin que el informe lo diga.
    """
    estado = EstadoLtiModulo(aula=aula)
    course_id = aula["curso_id"]
    try:
        modulos = list(client.paginate(
            f"courses/{course_id}/modules",
            params={"include[]": ["items"], "per_page": 100},
            operation=f"Módulos del curso {course_id}"))
    except Exception as e:  # noqa: BLE001
        estado.aviso = f"no se pudo leer: {type(e).__name__}"
        return estado

    for modulo in modulos:
        # Canvas omite la clave 'items' cuando el módulo tiene demasiados; sin
        # este rescate se perderían justo los módulos más cargados.
        items = modulo.get("items")
        if items is None and modulo.get("items_count"):
            try:
                items = list(client.paginate(
                    f"courses/{course_id}/modules/{modulo['id']}/items",
                    params={"per_page": 100},
                    operation=f"Ítems del módulo {modulo['id']}"))
            except Exception as e:  # noqa: BLE001
                estado.aviso = f"módulo {modulo.get('id')} sin leer: {type(e).__name__}"
                continue
        items = items or []

        for item in items:
            url = str(item.get("external_url") or "").lower()
            if lti.dominio not in url:
                continue
            estado.ubicaciones.append(Ubicacion(
                modulo=modulo, item=item,
                # Qué más vive en el bloque: publicar o despublicar el módulo
                # no los toca (ver skip_content_tags), pero sí cambia si el
                # estudiante los ve, y eso hay que poder mirarlo antes.
                hermanos=[str(o.get("title") or "") for o in items
                          if o.get("id") != item.get("id")]))
    return estado


def _fila_lti_modulo(estado: EstadoLtiModulo, lti: LtiDeModulo,
                     ubicacion: Optional[Ubicacion]) -> dict:
    """Una fila por UBICACIÓN, no por aula: un aula duplicada ocupa dos."""
    aula = estado.aula
    modulo = ubicacion.modulo if ubicacion else {}
    item = ubicacion.item if ubicacion else {}
    titulo_item = str(item.get("title") or "")
    hermanos = ubicacion.hermanos if ubicacion else []

    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "tiene_lti": "Sí" if ubicacion else "No",
        "titulo_item": titulo_item,
        "titulo_ok": _booleano(titulo_item == lti.nombre) if ubicacion else "",
        "lti_publicada": _booleano(item.get("published")) if ubicacion else "",
        "modulo": str(modulo.get("name") or ""),
        "bloque_ok": _booleano(str(modulo.get("name") or "") == lti.bloque)
        if ubicacion else "",
        "modulo_publicado": _booleano(modulo.get("published")) if ubicacion else "",
        "items_en_el_modulo": len(hermanos) + 1 if ubicacion else "",
        "otros_en_el_modulo": "; ".join(hermanos),
        "veces_en_el_aula": len(estado.ubicaciones),
        "item_id": item.get("id", ""),
        "modulo_id": modulo.get("id", ""),
        "url_lti": str(item.get("external_url") or ""),
        "aviso": estado.aviso,
        "url": aula["url"],
    }


def filas_lti_modulo(estado: EstadoLtiModulo, lti: LtiDeModulo) -> List[dict]:
    """Las filas de un aula: una por ubicación, o una sola si no la tiene."""
    if not estado.existe:
        return [_fila_lti_modulo(estado, lti, None)]
    return [_fila_lti_modulo(estado, lti, u) for u in estado.ubicaciones]


def generar_informe_lti_modulo(client: CanvasClient, inventario: Inventario,
                               lti: LtiDeModulo) -> Optional[Path]:
    """Informe: qué aulas la tienen, en qué módulo, y qué está publicado."""
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo(f"🧰 {lti.rotulo} — la LTI del módulo (solo lectura)")
    print(Fore.WHITE + f"Se busca por la URL del ítem ({lti.url}), no por el\n"
                       "nombre del módulo: el módulo se llama distinto según el aula.")
    print(Fore.YELLOW + "Solo mira ÍTEMS DE MÓDULO. La misma herramienta puesta como\n"
                        "actividad, como pestaña de navegación o pegada en el HTML de\n"
                        "una página no sale aquí: para ese censo completo está el\n"
                        "informe de 📦 Contenidos.")

    estados, errores = _revisar_en_paralelo(
        lambda aula: leer_estado_lti_modulo(client, aula, lti), aulas)
    filas = [f for estado in estados for f in filas_lti_modulo(estado, lti)]
    con = [f for f in filas if f["tiene_lti"] == "Sí"]

    path = OUTPUT_DIR / f"lti_{lti.slug}_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_lti_modulo(filas, lti, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_LTI_MODULO)
        _hoja(writer, "Sin_La_LTI",
              [f for f in filas if f["tiene_lti"] == "No"], COLUMNAS_LTI_MODULO)
        _hoja(writer, "LTI_Despublicada",
              [f for f in con if f["lti_publicada"] == "No"], COLUMNAS_LTI_MODULO)
        _hoja(writer, "Modulo_Despublicado",
              [f for f in con if f["modulo_publicado"] == "No"], COLUMNAS_LTI_MODULO)
        _hoja(writer, "Nombre_Distinto",
              [f for f in con if f["titulo_ok"] == "No"], COLUMNAS_LTI_MODULO)
        _hoja(writer, "Bloque_Distinto",
              [f for f in con if f["bloque_ok"] == "No"], COLUMNAS_LTI_MODULO)
        _hoja(writer, "Duplicadas",
              [f for f in con if f["veces_en_el_aula"] > 1], COLUMNAS_LTI_MODULO)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE + f"   {_n(len(con), 'ubicación', 'ubicaciones')} de la LTI en "
                       f"{_n(len(aulas), 'aula')} · "
                       f"{sum(1 for f in con if f['lti_publicada'] == 'No')} con la LTI "
                       f"despublicada · "
                       f"{sum(1 for f in con if f['modulo_publicado'] == 'No')} con el "
                       f"módulo despublicado")
    return path


def _resumen_lti_modulo(filas: Sequence[dict], lti: LtiDeModulo,
                        errores: int) -> List[dict]:
    con = [f for f in filas if f["tiene_lti"] == "Sí"]

    def _cuenta(campo, valor):
        return sum(1 for f in con if f[campo] == valor)

    return [
        {"indicador": "Herramienta", "valor": lti.nombre},
        {"indicador": "URL con la que se identifica", "valor": lti.url},
        {"indicador": "Aulas revisadas", "valor": len({f["curso_id"] for f in filas})},
        {"indicador": "Aulas con la LTI", "valor": len({f["curso_id"] for f in con})},
        {"indicador": "Aulas SIN la LTI",
         "valor": sum(1 for f in filas if f["tiene_lti"] == "No")},
        {"indicador": "Aulas con la LTI más de una vez",
         "valor": len({f["curso_id"] for f in con if f["veces_en_el_aula"] > 1})},
        {"indicador": "LTI publicada", "valor": _cuenta("lti_publicada", "Sí")},
        {"indicador": "LTI despublicada", "valor": _cuenta("lti_publicada", "No")},
        {"indicador": "Módulo publicado", "valor": _cuenta("modulo_publicado", "Sí")},
        {"indicador": "Módulo despublicado", "valor": _cuenta("modulo_publicado", "No")},
        {"indicador": f"La LTI se llama «{lti.nombre}»",
         "valor": _cuenta("titulo_ok", "Sí")},
        {"indicador": "La LTI se llama de otra forma",
         "valor": _cuenta("titulo_ok", "No")},
        {"indicador": f"El bloque se llama «{lti.bloque}»",
         "valor": _cuenta("bloque_ok", "Sí")},
        {"indicador": "El bloque se llama de otra forma",
         "valor": _cuenta("bloque_ok", "No")},
        {"indicador": "Módulos con algo más dentro",
         "valor": sum(1 for f in con if f["otros_en_el_modulo"])},
        {"indicador": "Con avisos de lectura",
         "valor": sum(1 for f in filas if f["aviso"])},
        {"indicador": "No se pudieron revisar", "valor": errores},
    ]


# ── Acciones sobre la LTI de módulo ──────────────────────────────────────
#
# Todas menos crear operan sobre las UBICACIONES que devuelve la lectura, así
# que comparten `_accion_en_ubicaciones`: recorrerlas, quedarse con el peor
# resultado y resumirlo en una fila. Lo que cambia de una a otra cabe en
# `tratar(ubicacion)`, que decide qué mirar y qué escribir.

ACCION_RENOMBRAR_MODULO = "Renombrar el módulo"
ACCION_PUBLICAR_MODULO = "Publicar el módulo"
ACCION_DESPUBLICAR_MODULO = "Despublicar el módulo"
ACCION_ELIMINAR_LTI = "Eliminar la LTI"
ACCION_ELIMINAR_MODULO = "Eliminar el módulo"


@dataclass(frozen=True)
class Paso:
    """Lo que UNA ubicación aportó a la fila: cómo estaba y qué le pasó."""
    resultado: str
    antes: str = ""
    detalle: str = ""


def _accion_en_ubicaciones(client: CanvasClient, aula: dict, lti: LtiDeModulo,
                           accion: str, tratar: Callable[[Ubicacion], Paso],
                           despues: Any) -> dict:
    """Aplica `tratar` a cada ubicación de la LTI y devuelve UNA fila. No lanza.

    Actúa sobre TODAS las ubicaciones cuando el aula tiene la LTI repetida:
    dejar una a medias es peor que las dos iguales, y elegir cuál es "la
    buena" no es decisión de este script. La fila las resume — `valor_antes`
    las lista separadas por ';' y el resultado se queda con el PEOR (un error
    tapa a un cambio, y un cambio tapa a un "ya estaba así")—, que es lo que
    hay que ir a mirar.
    """
    estado = leer_estado_lti_modulo(client, aula, lti)
    if not estado.existe:
        return _fila_accion(aula, accion, RESULTADO_ERROR,
                            detalle=estado.aviso or "el curso no tiene esta LTI")

    pasos = [tratar(u) for u in estado.ubicaciones]
    resultado = next((r for r in (RESULTADO_ERROR, RESULTADO_CAMBIADA, RESULTADO_SIMULADA)
                      if any(p.resultado == r for p in pasos)), RESULTADO_SIN_CAMBIO)

    detalles = [p.detalle for p in pasos if p.detalle]
    if estado.duplicada:
        detalles.append(f"la LTI está {len(estado.ubicaciones)} veces en el aula; "
                        "se actuó sobre todas")

    antes = "; ".join(p.antes for p in pasos)
    valor_despues = despues if resultado in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA) else antes
    return _fila_accion(aula, accion, resultado, antes, valor_despues,
                        " · ".join(detalles))


def _borrar(client: CanvasClient, endpoint: str,
            params: Optional[dict] = None) -> Tuple[bool, str]:
    """DELETE que reporta el fallo en vez de lanzarlo, como `_put`.

    `params` existe por un solo caso: el borrado de un grupo de tareas manda
    `move_assignments_to` para que, si algo quedara dentro, Canvas lo mueva
    en vez de borrarlo (ver `accion_consolidar_grupos`).
    """
    respuesta = client.request("DELETE", endpoint, params=params or {})
    if 200 <= respuesta.status_code < 300:
        return True, ""
    return False, f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}"


def _endpoint_modulo(aula: dict, ubicacion: Ubicacion) -> str:
    return f"courses/{aula['curso_id']}/modules/{ubicacion.modulo['id']}"


def _endpoint_item(aula: dict, ubicacion: Ubicacion) -> str:
    return f"{_endpoint_modulo(aula, ubicacion)}/items/{ubicacion.item['id']}"


# ── Publicar y despublicar ───────────────────────────────────────────────

def _peticion_publicacion(aula: dict, ubicacion: Ubicacion, publicar: bool,
                          sobre_modulo: bool) -> Tuple[str, dict]:
    """(endpoint, datos) del PUT que cambia la publicación.

    El ítem y el módulo son dos objetos distintos de Canvas, con su propio
    estado y su propio endpoint: de ahí que sean dos opciones de menú y no
    una con un matiz.
    """
    valor = "true" if publicar else "false"
    if sobre_modulo:
        # skip_content_tags = "solo el módulo": sin él Canvas arrastraría
        # también a los ítems de dentro, y aquí los dos estados se manejan
        # por separado a propósito. Comprobado contra la instancia en el aula
        # 92284: despublicar el bloque dejó la LTI publicada.
        return _endpoint_modulo(aula, ubicacion), {
            "module[published]": valor, "module[skip_content_tags]": "true"}
    return _endpoint_item(aula, ubicacion), {"module_item[published]": valor}


def _accion_publicacion_en_modulo(client: CanvasClient, aula: dict, lti: LtiDeModulo,
                                  publicar: bool, simular: bool,
                                  sobre_modulo: bool) -> dict:
    """Publica o despublica la LTI —o su módulo— en UN curso."""
    if sobre_modulo:
        accion = ACCION_PUBLICAR_MODULO if publicar else ACCION_DESPUBLICAR_MODULO
    else:
        accion = ACCION_PUBLICAR if publicar else ACCION_DESPUBLICAR
    objetivo = _booleano(publicar)

    def tratar(u: Ubicacion) -> Paso:
        objeto = u.modulo if sobre_modulo else u.item
        actual = _booleano(objeto.get("published"))
        # Despublicar el bloque esconde lo que tenga dentro aunque siga
        # publicado, así que hay que poder ver a quién se lleva por delante.
        nota = ("en el módulo también hay: " + "; ".join(u.hermanos)
                if sobre_modulo and u.hermanos else "")
        if actual == objetivo:
            return Paso(RESULTADO_SIN_CAMBIO, actual, nota)
        if simular:
            return Paso(RESULTADO_SIMULADA, actual, nota)
        ok, fallo = _put(client, *_peticion_publicacion(aula, u, publicar, sobre_modulo))
        return Paso(RESULTADO_CAMBIADA if ok else RESULTADO_ERROR, actual, fallo or nota)

    return _accion_en_ubicaciones(client, aula, lti, accion, tratar, objetivo)


def accion_publicacion_lti_modulo(client, aula, lti, publicar, simular) -> dict:
    return _accion_publicacion_en_modulo(client, aula, lti, publicar, simular,
                                         sobre_modulo=False)


def accion_publicacion_modulo(client, aula, lti, publicar, simular) -> dict:
    return _accion_publicacion_en_modulo(client, aula, lti, publicar, simular,
                                         sobre_modulo=True)


# ── Renombrar ────────────────────────────────────────────────────────────
#
# Renombrar el ítem NO toca la herramienta instalada. La LTI de asistencia
# vive en la CUENTA (sale en courses/:id/external_tools solo con
# include_parents), y el ítem de módulo es un objeto aparte que la apunta por
# content_id. La prueba está en el propio corpus: el aula ECA-51263-000000
# tiene hoy el ítem titulado "Asistencia de encuentros sincrónicos" apuntando
# a la misma herramienta 2525, que se sigue llamando "LTI_Asistencia_Encuentros".
#
# Y renombrar no rompe nada de lo demás porque aquí NADA se busca por nombre:
# el ítem se encuentra por la URL y el bloque siguiendo al ítem. Después de
# renombrar, el informe y los interruptores la siguen encontrando igual.

def accion_renombrar_lti_modulo(client, aula, lti, simular) -> dict:
    """Deja el título del ítem en el nombre estándar."""

    def tratar(u: Ubicacion) -> Paso:
        actual = str(u.item.get("title") or "")
        if actual == lti.nombre:
            return Paso(RESULTADO_SIN_CAMBIO, actual)
        if simular:
            return Paso(RESULTADO_SIMULADA, actual)
        ok, fallo = _put(client, _endpoint_item(aula, u),
                         {"module_item[title]": lti.nombre})
        return Paso(RESULTADO_CAMBIADA if ok else RESULTADO_ERROR, actual, fallo)

    return _accion_en_ubicaciones(client, aula, lti, ACCION_NOMBRE, tratar, lti.nombre)


def accion_renombrar_modulo(client, aula, lti, simular) -> dict:
    """Deja el nombre del bloque en el estándar.

    A diferencia del grupo de tareas de `Validación de módulo`, aquí no
    arrastra a nadie: los 147 bloques medidos tienen dentro SOLO la LTI. Aun
    así, si alguno trae más cosas se anota en el detalle — el nombre del
    bloque también les cambia el contexto a ellas.
    """

    def tratar(u: Ubicacion) -> Paso:
        actual = str(u.modulo.get("name") or "")
        nota = ("el bloque también contiene: " + "; ".join(u.hermanos)
                if u.hermanos else "")
        if actual == lti.bloque:
            return Paso(RESULTADO_SIN_CAMBIO, actual, nota)
        if simular:
            return Paso(RESULTADO_SIMULADA, actual, nota)
        # Solo el nombre: mandar `module[published]` aquí cambiaría en
        # silencio lo que se ve, que es decisión de otra opción del menú.
        ok, fallo = _put(client, _endpoint_modulo(aula, u), {"module[name]": lti.bloque})
        return Paso(RESULTADO_CAMBIADA if ok else RESULTADO_ERROR, actual, fallo or nota)

    return _accion_en_ubicaciones(client, aula, lti, ACCION_RENOMBRAR_MODULO,
                                  tratar, lti.bloque)


# ── Eliminar ─────────────────────────────────────────────────────────────
#
# LO ÚNICO DE ESTE SCRIPT QUE NO SE DESHACE. Todo lo demás se corrige
# volviendo a lanzar la acción contraria; un borrado, no: hay que volver a
# crear la LTI y el aula pierde lo que el bloque tuviera dentro.
#
# Por eso van con tres cosas que las otras no tienen: una segunda
# confirmación antes de escribir, el informe con los ids de lo borrado (para
# poder reconstruirlo con «Crear»), y la NEGATIVA a borrar un bloque que
# contenga algo más que la LTI. Hoy eso no pasa en ninguna de las 147
# medidas, pero el día que pase el script no debe ser quien lo descubra
# borrándolo.
#
# Y el orden importa: borrar el bloque se lleva la LTI con él. Al revés es
# imposible — si se borra la LTI primero, el bloque queda vacío y ya no se le
# puede seguir la pista, porque a él se llega SIGUIENDO al ítem.

def accion_eliminar_lti_modulo(client, aula, lti, simular) -> dict:
    """Borra el ítem de módulo. El bloque queda, vacío."""

    def tratar(u: Ubicacion) -> Paso:
        actual = str(u.item.get("title") or "")
        rastro = (f"ítem {u.item.get('id')} del módulo "
                  f"«{u.modulo.get('name')}» ({u.modulo.get('id')})")
        if simular:
            return Paso(RESULTADO_SIMULADA, actual, rastro)
        ok, fallo = _borrar(client, _endpoint_item(aula, u))
        return Paso(RESULTADO_CAMBIADA if ok else RESULTADO_ERROR, actual,
                    fallo or rastro)

    return _accion_en_ubicaciones(client, aula, lti, ACCION_ELIMINAR_LTI,
                                  tratar, "eliminada")


def accion_eliminar_modulo(client, aula, lti, simular) -> dict:
    """Borra el bloque entero, con la LTI dentro.

    Se niega si hay algo más ahí: borrar el módulo se lo lleva todo, y lo que
    acompañe a la LTI no es asunto de esta acción.
    """

    def tratar(u: Ubicacion) -> Paso:
        actual = str(u.modulo.get("name") or "")
        if u.hermanos:
            return Paso(RESULTADO_ERROR, actual,
                        "no se borra: el bloque contiene además "
                        + "; ".join(u.hermanos))
        rastro = (f"módulo {u.modulo.get('id')} y su LTI "
                  f"«{u.item.get('title')}» ({u.item.get('id')})")
        if simular:
            return Paso(RESULTADO_SIMULADA, actual, rastro)
        ok, fallo = _borrar(client, _endpoint_modulo(aula, u))
        return Paso(RESULTADO_CAMBIADA if ok else RESULTADO_ERROR, actual,
                    fallo or rastro)

    return _accion_en_ubicaciones(client, aula, lti, ACCION_ELIMINAR_MODULO,
                                  tratar, "eliminado")


ACCION_ELIMINAR_DUPLICADOS = "Eliminar duplicados"


def ubicacion_que_se_queda(estado: EstadoLtiModulo, lti: LtiDeModulo) -> Ubicacion:
    """Cuál de las repetidas sobrevive. Regla determinista y explicable.

    1. La que ya esté en un bloque con el nombre estándar, si solo una lo
       está: si alguien ya arregló una de las dos, esa es la buena.
    2. Si no, la que esté MÁS ARRIBA en el curso (menor posición del módulo),
       y a igual posición la más antigua (menor id de módulo).

    Lo que NO se usa como criterio es la publicación: las dos copias suelen
    estar igual, y elegir por ahí haría que la misma aula se resolviera
    distinto según cuándo se corra.
    """
    estandar = [u for u in estado.ubicaciones
                if str(u.modulo.get("name") or "").strip() == lti.bloque]
    candidatas = estandar if len(estandar) == 1 else list(estado.ubicaciones)
    return min(candidatas, key=lambda u: (u.modulo.get("position") or 10 ** 6,
                                          u.modulo.get("id") or 0))


def accion_eliminar_duplicados(client, aula, lti, simular) -> dict:
    """Deja UNA sola copia de la LTI en el aula. No lanza.

    De cada copia que sobra se borra el ítem, y también su bloque SI queda
    vacío — que es el caso normal, porque el bloque de asistencia solo lleva
    la LTI dentro. Un bloque con más contenido se conserva: lo que sobra es
    la LTI repetida, no lo que la acompañe.

    No tener la LTI, o tener una sola, es el estado que esta acción persigue,
    así que se reporta «Ya estaba así» y no como error: pasarla sobre las
    1233 no debe producir mil errores para decir que casi todas están bien.
    """
    estado = leer_estado_lti_modulo(client, aula, lti)
    if estado.aviso and not estado.existe:
        return _fila_accion(aula, ACCION_ELIMINAR_DUPLICADOS, RESULTADO_ERROR,
                            detalle=estado.aviso)

    veces = len(estado.ubicaciones)
    if veces <= 1:
        return _fila_accion(aula, ACCION_ELIMINAR_DUPLICADOS, RESULTADO_SIN_CAMBIO,
                            veces, veces,
                            "no tiene la LTI" if veces == 0 else "no está duplicada")

    se_queda = ubicacion_que_se_queda(estado, lti)
    sobran = [u for u in estado.ubicaciones if u is not se_queda]
    detalles = [f"se conserva el ítem {se_queda.item.get('id')} del bloque "
                f"«{se_queda.modulo.get('name')}» ({se_queda.modulo.get('id')})"]

    borradas, fallos = 0, 0
    for u in sobran:
        # El bloque se va con el ítem solo si se queda vacío: lo que sobra es
        # la LTI repetida, no lo que la acompañe dentro.
        arrastra_bloque = not u.hermanos
        que = (f"ítem {u.item.get('id')} y su bloque «{u.modulo.get('name')}» "
               f"({u.modulo.get('id')})" if arrastra_bloque
               else f"ítem {u.item.get('id')}, el bloque «{u.modulo.get('name')}» "
                    f"se conserva con: {'; '.join(u.hermanos)}")
        if simular:
            detalles.append(f"se borraría el {que}")
            borradas += 1
            continue

        ok, fallo = _borrar(client, _endpoint_item(aula, u))
        if ok and arrastra_bloque:
            ok, fallo = _borrar(client, _endpoint_modulo(aula, u))
        if ok:
            borradas += 1
            detalles.append(f"borrado el {que}")
        else:
            fallos += 1
            detalles.append(f"no se pudo borrar el ítem {u.item.get('id')}: {fallo}")

    if fallos:
        resultado = RESULTADO_ERROR
    elif simular:
        resultado = RESULTADO_SIMULADA
    else:
        resultado = RESULTADO_CAMBIADA
    # Cuántas quedarían: una, salvo que algún borrado fallara.
    quedan = veces - borradas if fallos else 1
    return _fila_accion(aula, ACCION_ELIMINAR_DUPLICADOS, resultado, veces,
                        quedan, " · ".join(detalles))


# ── Crear ────────────────────────────────────────────────────────────────

def _herramienta_instalada(client: CanvasClient, course_id: Any, url: str,
                           nombre: str = "") -> Tuple[Optional[Any], str]:
    """(id de la herramienta LTI que atiende esa URL, aviso). None si no hay.

    Hace falta `include_parents`: la de asistencia está instalada en la
    CUENTA, no en cada curso, así que sin él la búsqueda devuelve cero en los
    1233. Se pasa como `content_id` al crear el ítem —es lo que hacen los que
    ya existen (content_id 2525)— para que Canvas lo ate a la herramienta
    buena en vez de dejar un enlace que no lanza.

    PUEDE HABER VARIAS PARA LA MISMA URL, y hay que elegir a conciencia. En
    el curso 101371 conviven tres instalaciones de PLEXIN: `PLEXIN` (2947),
    `PLEXIN2` (2976) con la MISMA url de producción, y `PLEXIN LOCAL` (2977)
    apuntando a localhost. Quedarse con la primera que devuelva Canvas es
    acertar por el orden, no por criterio: el día que el orden cambie, o que
    alguien borre la buena, el ítem quedaría atado a una copia sin avisar.

    Así que manda el NOMBRE cuando coincide con el acordado, y el orden solo
    decide entre las que no lo llevan. Mismo criterio que la navegación del
    curso, donde el nombre manda y el id es el respaldo. Cuando hay más de
    una candidata se devuelve un aviso para que quede en el informe: es señal
    de que en la cuenta hay instalaciones de sobra que alguien debería
    limpiar, y no algo que este script deba decidir en silencio.
    """
    dominio = url.split("//", 1)[-1].strip("/").lower().split("/")[0]
    try:
        candidatas = [
            h for h in client.paginate(
                f"courses/{course_id}/external_tools",
                params={"include_parents": "true", "per_page": 100},
                operation=f"Herramientas del curso {course_id}")
            if dominio in (str(h.get("url") or "") + " "
                           + str(h.get("domain") or "")).lower()]
    except Exception:  # noqa: BLE001
        return None, ""
    if not candidatas:
        return None, ""

    exactas = [h for h in candidatas
               if str(h.get("name") or "").strip() == nombre] if nombre else []
    elegida = (exactas or candidatas)[0]
    aviso = ""
    if len(candidatas) > 1:
        otras = "; ".join(f"{h.get('name')} ({h.get('id')})"
                          for h in candidatas if h is not elegida)
        aviso = (f"hay {len(candidatas)} herramientas instaladas para ese dominio: "
                 f"se usó «{elegida.get('name')}» ({elegida.get('id')}), "
                 f"las otras son {otras}")
    return elegida.get("id"), aviso


def _bloque_destino(client: CanvasClient, course_id: Any, lti: LtiDeModulo,
                    simular: bool) -> Tuple[Optional[Any], str]:
    """El módulo donde crear la LTI, creándolo si no hay ninguno que sirva.

    Devuelve (id, detalle). Reutiliza un bloque que ya sirva para esta LTI
    —aunque se llame de otra forma, que es lo normal— para no dejar dos en la
    misma aula; solo crea el del nombre estándar cuando no hay ninguno. Las
    4 aulas sin la LTI de asistencia que se midieron no tienen NINGÚN módulo,
    así que ahí siempre se crea.

    Un bloque se reconoce por `lti.pista_bloque`, que es la palabra que
    comparten las variantes de su nombre: "asistencia" pilla tanto
    `Asistencia` como `Asistencia de encuentros sincrónicos`, y "simulador"
    pilla `Simulador` y `Simuladores`. Sin pista no se reutiliza nada: se
    exige el nombre exacto y, si no está, se crea.

    En simulación no crea nada: si el bloque falta, devuelve None con la nota
    de que habría que crearlo.
    """
    modulos = list(client.paginate(f"courses/{course_id}/modules",
                                   params={"per_page": 100},
                                   operation=f"Módulos del curso {course_id}"))
    for modulo in modulos:
        if str(modulo.get("name") or "").strip() == lti.bloque:
            return modulo["id"], ""
    if lti.pista_bloque:
        # Se compara normalizado —sin tildes ni mayúsculas— porque la
        # variante exacta del nombre cambia entre aulas.
        pista = normalizar_titulo(lti.pista_bloque)
        for modulo in modulos:
            if pista in normalizar_titulo(modulo.get("name")):
                return modulo["id"], f"se reutiliza el bloque «{modulo.get('name')}»"
    if simular:
        return None, f"habría que crear el bloque «{lti.bloque}»"

    respuesta = client.request(
        "POST", f"courses/{course_id}/modules",
        data={"module[name]": lti.bloque,
              "module[position]": str(lti.posicion_bloque)})
    if not 200 <= respuesta.status_code < 300:
        return None, f"no se pudo crear el bloque: HTTP {respuesta.status_code}"
    nuevo = respuesta.json() or {}
    # Canvas crea los módulos DESPUBLICADOS y su endpoint de creación no
    # acepta `published`, así que el estado se pone después — con
    # skip_content_tags para no arrastrar al ítem que va a entrar.
    if lti.bloque_publicado_al_crear:
        _put(client, f"courses/{course_id}/modules/{nuevo.get('id')}",
             {"module[published]": "true", "module[skip_content_tags]": "true"})
    return nuevo.get("id"), f"bloque «{lti.bloque}» creado"


def accion_crear_lti_modulo(client, aula, lti, simular, url: Optional[str] = None) -> dict:
    """Crea la LTI en un aula que no la tiene, replicando el patrón existente."""
    url = url or lti.url
    estado = leer_estado_lti_modulo(client, aula, lti)
    if estado.aviso:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=estado.aviso)
    if estado.existe:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIN_CAMBIO,
                            str(estado.ubicaciones[0].item.get("title") or ""), "",
                            "ya la tiene; no se crea otra")

    course_id = aula["curso_id"]
    modulo_id, detalle = _bloque_destino(client, course_id, lti, simular)
    if simular:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_SIMULADA, "", lti.nombre,
                            detalle)
    if modulo_id is None:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, detalle=detalle)

    datos = {
        "module_item[title]": lti.nombre,
        "module_item[type]": "ExternalTool",
        "module_item[external_url]": url,
        "module_item[position]": "1",
        "module_item[indent]": "0",
        # "Cargar en una pestaña nueva". PLEXIN lo necesita: autentica contra
        # su propio dominio y dentro del iframe de Canvas eso choca con las
        # cookies de terceros. La de asistencia abre empotrada, como está hoy.
        "module_item[new_tab]": "true" if lti.nueva_pestana else "false",
    }
    herramienta_id, aviso = _herramienta_instalada(client, course_id, url, lti.nombre)
    if herramienta_id is not None:
        datos["module_item[content_id]"] = str(herramienta_id)
        if aviso:
            detalle = f"{detalle} · {aviso}".strip(" ·")
    else:
        detalle = f"{detalle} · ojo: no hay herramienta instalada para {url}".strip(" ·")

    respuesta = client.request("POST", f"courses/{course_id}/modules/{modulo_id}/items",
                               data=datos)
    if not 200 <= respuesta.status_code < 300:
        return _fila_accion(aula, ACCION_CREAR, RESULTADO_ERROR, "", "",
                            f"HTTP {respuesta.status_code}: {(respuesta.text or '')[:200]}")

    creado = respuesta.json() or {}
    # El endpoint de creación tampoco acepta `published`, y el estado con el
    # que nace depende de si el bloque ya estaba publicado. Se deja explícito
    # en vez de confiar en el valor por defecto.
    if bool(creado.get("published")) != lti.lti_publicada_al_crear:
        _put(client, f"courses/{course_id}/modules/{modulo_id}/items/{creado.get('id')}",
             {"module_item[published]":
              "true" if lti.lti_publicada_al_crear else "false"})
    return _fila_accion(aula, ACCION_CREAR, RESULTADO_CAMBIADA, "", lti.nombre,
                        f"{detalle} · ítem {creado.get('id')}".strip(" ·"))


# ── El menú ──────────────────────────────────────────────────────────────

def menu_lti_de_modulo(client: CanvasClient, sesion: "Sesion",
                       lti: LtiDeModulo) -> None:
    """Todo lo que se puede hacer con una LTI que vive dentro de un módulo."""

    def _con_alcance(accion, hacer, aviso="", confirmacion_extra=""):
        inventario = sesion.datos()
        # Con `client` el menú del alcance ofrece además "un solo curso,
        # pegando su URL": probar sobre uno y mirar el resultado en Canvas es
        # el paso previo obligado a soltar esto sobre las mil doscientas.
        aulas = _elegir_alcance(inventario, inventario.objetivo, client,
                                inventario.solo_master)
        if aulas is None:
            print(Fore.YELLOW + "Cancelado.")
            return
        ejecutar_accion_lti(client, aulas, lti, accion, hacer, aviso, confirmacion_extra)

    def _crear():
        url = pedir_url_lti(lti)
        if url is None:
            return
        # Se dice con qué estado nace, porque cambia entre LTI y no se ve en
        # el Excel hasta después: el simulador nace publicado y en pestaña
        # nueva; la de asistencia, despublicada y empotrada.
        pestana = ("en una pestaña nueva" if lti.nueva_pestana
                   else "empotrada en la página")
        _con_alcance(ACCION_CREAR,
                     lambda aula, sim: accion_crear_lti_modulo(client, aula, lti,
                                                               sim, url),
                     aviso=f"Se creará apuntando a: {url}\n"
                           f"     Quedará «{lti.nombre}» "
                           f"{_publicado_o_no(lti.lti_publicada_al_crear, True)}, "
                           f"abriendo {pestana},\n     dentro del bloque "
                           f"«{lti.bloque}» "
                           f"{_publicado_o_no(lti.bloque_publicado_al_crear)} en la "
                           f"posición {lti.posicion_bloque}.\n"
                           "     Las aulas que ya la tengan se reportan «Ya estaba "
                           "así» sin tocarlas.")

    aviso_modulo = ("⚠️  Cambia SOLO el módulo: la LTI de dentro conserva su estado. "
                    "Y un módulo\n     despublicado esconde su contenido aunque el "
                    "ítem siga publicado.")

    recorrer_menu(f"🧰 {lti.rotulo}", [
        Opcion("📋 Informe: en qué módulo está, cómo se llama y qué está publicado",
               lambda: _generar(lambda: generar_informe_lti_modulo(
                   client, sesion.datos(), lti))),
        Opcion("✏️  Publicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_PUBLICAR,
                   lambda aula, sim: accion_publicacion_lti_modulo(
                       client, aula, lti, True, sim)))),
        Opcion("✏️  Despublicar la LTI  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_DESPUBLICAR,
                   lambda aula, sim: accion_publicacion_lti_modulo(
                       client, aula, lti, False, sim)))),
        Opcion("✏️  Publicar el módulo donde está  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_PUBLICAR_MODULO,
                   lambda aula, sim: accion_publicacion_modulo(
                       client, aula, lti, True, sim),
                   aviso=aviso_modulo))),
        Opcion("✏️  Despublicar el módulo donde está  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_DESPUBLICAR_MODULO,
                   lambda aula, sim: accion_publicacion_modulo(
                       client, aula, lti, False, sim),
                   aviso=aviso_modulo))),
        Opcion(f"✏️  Renombrar la LTI a «{lti.nombre}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_NOMBRE,
                   lambda aula, sim: accion_renombrar_lti_modulo(client, aula, lti, sim)))),
        Opcion(f"✏️  Renombrar el módulo a «{lti.bloque}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_RENOMBRAR_MODULO,
                   lambda aula, sim: accion_renombrar_modulo(client, aula, lti, sim)))),
        Opcion(f"✏️  {lti.etiqueta_crear}  ESCRIBE",
               lambda: _generar(_crear)),
        Opcion("🗑️  Eliminar la LTI (el módulo queda vacío)  BORRA",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_ELIMINAR_LTI,
                   lambda aula, sim: accion_eliminar_lti_modulo(client, aula, lti, sim),
                   aviso="🗑️  BORRA el ítem. No se deshace: para recuperarlo hay que "
                         "volver a\n     crearlo con la opción de arriba.",
                   confirmacion_extra="🗑️  Esto NO se deshace. ¿Seguro?"))),
        Opcion("🗑️  Eliminar el módulo (se lleva la LTI dentro)  BORRA",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_ELIMINAR_MODULO,
                   lambda aula, sim: accion_eliminar_modulo(client, aula, lti, sim),
                   aviso="🗑️  BORRA el bloque Y la LTI que tiene dentro. No se deshace.\n"
                         "     Los bloques que contengan algo más NO se borran: salen "
                         "en el informe.",
                   confirmacion_extra="🗑️  Se borra el bloque con su contenido y NO se "
                                      "deshace. ¿Seguro?"))),
        Opcion("🧹 Eliminar duplicados (dejar una sola por aula)  BORRA",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_ELIMINAR_DUPLICADOS,
                   lambda aula, sim: accion_eliminar_duplicados(client, aula, lti, sim),
                   aviso=f"🧹 Deja UNA copia y borra las que sobran con su bloque. Se "
                         f"conserva la\n     que esté en «{lti.bloque}»; si no, la de "
                         f"más arriba del curso.\n     Las aulas con una sola no se "
                         f"tocan: míralas antes en la hoja 'Duplicadas'.",
                   confirmacion_extra="🗑️  Se borran las copias que sobran y NO se "
                                      "deshace. ¿Seguro?"))),
    ])


def menu_gestion_lti(client: CanvasClient, sesion: "Sesion") -> None:
    """Una entrada por LTI administrada.

    Es rama propia y no una opción suelta porque lo que viene es más LTI con
    esta misma forma: añadir la siguiente es declarar otra `LtiDeModulo` y
    colgarla aquí, que es exactamente lo que se hizo con el simulador.
    """
    recorrer_menu("🧰 Gestión de LTI", [
        Opcion(f"📡 {ASISTENCIA_ENCUENTROS.rotulo}",
               lambda: menu_lti_de_modulo(client, sesion, ASISTENCIA_ENCUENTROS)),
        Opcion(f"🎮 {SIMULADOR_PLEXIN.rotulo}",
               lambda: menu_lti_de_modulo(client, sesion, SIMULADOR_PLEXIN)),
    ])


# ── Actividades: los grupos de la página de Tareas ───────────────────────
#
# QUÉ SE NORMALIZA Y POR QUÉ NO ES LO MISMO QUE LA LTI DE ARRIBA
# -------------------------------------------------------------
# La página `/courses/:id/assignments` muestra las actividades agrupadas en
# ASSIGNMENT GROUPS. El acuerdo es que haya dos, en este orden:
#
#     1. Tareas                      las actividades calificables
#     2. Herramientas del profesor   las LTI de 0 puntos
#
# El segundo ya lo normaliza `menu_lti` (rama «Herramientas del profesor:
# Validación de módulo»), que llega a él SIGUIENDO a la LTI. Aquí se
# normaliza el PRIMERO, y hay que llegar por otro camino porque no hay
# ninguna LTI que seguir.
#
# «CON PONDERACIÓN» NO SIRVE PARA ENCONTRARLO
# -------------------------------------------
# Medido sobre 100 cursos de los dos universos: `group_weight` es 0.0 en
# TODOS los grupos y `apply_assignment_group_weights` es False en TODOS los
# cursos. La ponderación por grupos está desactivada en la instancia, así que
# buscar «el grupo con ponderación» no devolvería ninguno.
#
# Lo que sí distingue al grupo es su CONTENIDO: lleva actividades con
# `points_possible > 0`. Las LTI del profesor están a 0 puntos en las 66
# medidas, sin una sola excepción. Y el criterio es fiable: 99 de 100 cursos
# tienen EXACTAMENTE UN grupo con actividades calificables.
#
# EL CENTÉSIMO ES EL QUE MANDA EN EL DISEÑO
# -----------------------------------------
# El curso 100770 tiene dos: `Tareas` con 2 calificables e `Imported
# Assignments` con 3. Ahí es donde se decide qué hace este código, y hace lo
# que pidió el área: CONSOLIDAR — mover todo a un solo `Tareas` y borrar el
# grupo que queda vacío. Nótese que el atajo «quedarse con el que más
# calificables tenga» habría elegido el equivocado (3 > 2).
#
# CONSOLIDAR SE HACE MOVIENDO PRIMERO, NUNCA CON `move_assignments_to`
# --------------------------------------------------------------------
# `DELETE assignment_groups/:id` acepta `move_assignments_to`, que mueve y
# borra de una vez. No se usa, y el motivo es el modo de fallo: si ese
# parámetro va vacío o con un id equivocado, Canvas BORRA LAS ACTIVIDADES del
# grupo. Es la única llamada de todo el script capaz de destruir el trabajo
# de un aula entera.
#
# Así que se mueve actividad por actividad con `PUT assignments/:id`, se
# vuelve a leer para comprobar que el grupo quedó vacío, y solo entonces se
# borra. Cuesta N+1 llamadas en vez de 1, sobre ~2% de los cursos. A cambio:
#
#   - un corte a mitad deja actividades movidas y el grupo en pie, que es un
#     estado que se arregla volviendo a lanzar la acción;
#   - el DELETE solo llega a grupos ya vacíos, así que no puede perder nada.
#
# Y aun así el DELETE lleva `move_assignments_to` apuntando al destino: si
# algo se hubiera colado en el grupo entre la comprobación y el borrado, se
# mueve en vez de morir.
#
# MOVER NO CAMBIA NINGUNA NOTA
# ----------------------------
# Con la ponderación por grupos desactivada —los 100 cursos medidos— la nota
# es la suma de puntos, y cambiar una actividad de grupo no la altera. Si
# algún día se activara la ponderación, la estructura de grupos sí contaría;
# por eso el informe reporta `ponderacion_activa` y la acción se niega
# cuando la encuentra encendida.
#
# LO QUE NUNCA SE TOCA
# --------------------
# Las actividades, salvo el grupo al que pertenecen: el PUT lleva SOLO
# `assignment[assignment_group_id]`. Ni fechas, ni puntos, ni publicación.
# Y el grupo de `Herramientas del profesor` está protegido: no se borra ni se
# usa como origen, porque el acuerdo es que siga existiendo en la posición 2.

GRUPO_TAREAS = "Tareas"
POSICION_TAREAS = 1
GRUPO_HERRAMIENTAS = "Herramientas del profesor"
POSICION_HERRAMIENTAS = 2

# Las LTI que identifican al grupo protegido. Se comparan contra la URL de la
# actividad, no contra su nombre: el nombre es justo lo que suele estar mal
# (hay grupos llamados `Validación de módulo` porque tomaron el de su LTI).
URLS_HERRAMIENTAS_PROFESOR = (
    "academico.poligran.edu.co/encuesta/lticanvas",   # Validación de módulo
    "academico.poligran.edu.co/pregunta/lticanvas",   # Creación de preguntas
)

COLUMNAS_GRUPOS = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "grupos", "nombre_tareas", "nombre_ok", "posicion_tareas",
    "orden_ok", "calificables", "grupos_calificables", "hay_que_consolidar",
    "sobrantes", "actividades_a_mover", "protegido", "nombre_protegido",
    "posicion_protegido", "ponderacion_activa", "grupo_tareas_id", "aviso", "url",
]


@dataclass(frozen=True)
class NormaGrupos:
    """Los nombres y el orden acordados para los grupos de la página.

    Es un objeto y no un puñado de constantes sueltas porque
    `ejecutar_accion_lti` —el tronco que confirma, aplica e informa— espera
    algo con `nombre` y `slug`, y así esta rama lo reutiliza tal cual.
    """
    nombre: str = GRUPO_TAREAS
    slug: str = "grupos_de_tareas"
    # Sin esto los informes saldrían como `lti_grupos_de_tareas_...`, y estos
    # no son de una LTI.
    prefijo_archivo: str = "grupos_de_tareas"
    protegido: str = GRUPO_HERRAMIENTAS
    posicion: int = POSICION_TAREAS
    posicion_protegido: int = POSICION_HERRAMIENTAS


NORMA_GRUPOS = NormaGrupos()


@dataclass
class GrupoDeCurso:
    """Un assignment_group con las actividades que lleva dentro."""
    datos: dict
    actividades: List[dict] = field(default_factory=list)

    @property
    def id(self) -> Any:
        return self.datos.get("id")

    @property
    def nombre(self) -> str:
        return str(self.datos.get("name") or "")

    @property
    def posicion(self) -> Any:
        return self.datos.get("position")

    @property
    def calificables(self) -> List[dict]:
        """Las que suman nota. Es lo que hace de un grupo «el de tareas»."""
        return [a for a in self.actividades
                if (a.get("points_possible") or 0) > 0]

    @property
    def lti_de_profesor(self) -> List[dict]:
        urls = []
        for actividad in self.actividades:
            url = str((actividad.get("external_tool_tag_attributes")
                       or {}).get("url") or "").lower()
            if any(conocida in url for conocida in URLS_HERRAMIENTAS_PROFESOR):
                urls.append(actividad)
        return urls

    @property
    def es_protegido(self) -> bool:
        """El grupo de las herramientas del profesor: sobrevive siempre.

        Lleva LTI del profesor y NINGUNA calificable. Las dos condiciones
        hacen falta: en el aula 19742 el grupo `Tareas` lleva una LTI del
        profesor además de sus seis calificables, y ese no es el grupo
        protegido — es el destino.
        """
        return bool(self.lti_de_profesor) and not self.calificables


@dataclass
class EstadoGrupos:
    """Los grupos de un curso y qué habría que hacerles."""
    aula: dict
    grupos: List[GrupoDeCurso] = field(default_factory=list)
    ponderacion_activa: bool = False
    aviso: str = ""

    @property
    def con_calificables(self) -> List[GrupoDeCurso]:
        return [g for g in self.grupos if g.calificables]

    @property
    def protegido(self) -> Optional[GrupoDeCurso]:
        return next((g for g in self.grupos if g.es_protegido), None)

    @property
    def destino(self) -> Optional[GrupoDeCurso]:
        """El grupo que debe llamarse «Tareas». None si no se puede decidir.

        Entre los que llevan calificables manda el que YA se llama `Tareas`
        —si alguien ya lo dejó bien, ese es el bueno— y si ninguno lo lleva,
        el de más arriba. Nunca el que más calificables tenga: en el aula
        100770 eso elegiría `Imported Assignments` (3) por delante de
        `Tareas` (2).
        """
        candidatos = self.con_calificables
        if not candidatos:
            return None
        estandar = [g for g in candidatos
                    if normalizar_titulo(g.nombre) == normalizar_titulo(GRUPO_TAREAS)]
        if len(estandar) == 1:
            return estandar[0]
        return min(candidatos, key=lambda g: (g.posicion or 10 ** 6, g.id or 0))

    @property
    def sobrantes(self) -> List[GrupoDeCurso]:
        """Los grupos que se consolidan en el destino y luego se borran.

        Todos menos el destino y el protegido. Incluye los que no llevan
        calificables —un `Imported Assignments` vacío, por ejemplo—: lo que
        se persigue es que la página quede con dos grupos, no con dos más lo
        que haya sobrado por el camino.
        """
        destino = self.destino
        if destino is None:
            return []
        return [g for g in self.grupos
                if g.id != destino.id and not g.es_protegido]

    @property
    def hay_que_consolidar(self) -> bool:
        return bool(self.sobrantes)


def leer_estado_grupos(client: CanvasClient, aula: dict) -> EstadoGrupos:
    """Los grupos de tareas de un curso, con sus actividades dentro. No lanza.

    Una sola llamada con `include[]=assignments`: los grupos vienen con sus
    actividades anidadas, así que no hace falta pedir las actividades aparte
    ni cruzar por `assignment_group_id`.

    La segunda llamada es al curso, y es por `apply_assignment_group_weights`:
    mover actividades entre grupos solo es inocuo para las notas mientras la
    ponderación por grupos esté apagada, y eso no se puede suponer.
    """
    estado = EstadoGrupos(aula=aula)
    course_id = aula["curso_id"]
    try:
        crudos = list(client.paginate(
            f"courses/{course_id}/assignment_groups",
            params={"include[]": ["assignments"], "per_page": 100},
            operation=f"Grupos de tareas del curso {course_id}"))
    except Exception as e:  # noqa: BLE001
        estado.aviso = f"no se pudo leer: {type(e).__name__}"
        return estado

    estado.grupos = [GrupoDeCurso(datos=g, actividades=list(g.get("assignments") or []))
                     for g in crudos]
    estado.grupos.sort(key=lambda g: (g.posicion or 10 ** 6, g.id or 0))

    try:
        curso = client.request("GET", f"courses/{course_id}").json() or {}
        estado.ponderacion_activa = bool(curso.get("apply_assignment_group_weights"))
    except Exception as e:  # noqa: BLE001
        # No se sabe: se anota y las acciones que dependen de ello se niegan,
        # que es lo contrario de suponer que está apagada.
        estado.aviso = f"no se pudo leer la ponderación: {type(e).__name__}"
        estado.ponderacion_activa = True
    return estado


def _fila_grupos(estado: EstadoGrupos) -> dict:
    aula = estado.aula
    destino = estado.destino
    protegido = estado.protegido
    sobrantes = estado.sobrantes
    a_mover = sum(len(g.actividades) for g in sobrantes)

    return {
        "periodo_id": aula["periodo_id"], "periodo": aula["periodo"],
        "curso_id": aula["curso_id"], "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"], "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "grupos": "; ".join(f"{g.nombre} ({len(g.actividades)})"
                            for g in estado.grupos),
        "nombre_tareas": destino.nombre if destino else "",
        "nombre_ok": _booleano(destino.nombre == GRUPO_TAREAS) if destino else "",
        "posicion_tareas": destino.posicion if destino else "",
        "orden_ok": _booleano(_orden_correcto(estado)) if destino else "",
        "calificables": len(destino.calificables) if destino else 0,
        "grupos_calificables": len(estado.con_calificables),
        "hay_que_consolidar": _booleano(estado.hay_que_consolidar) if destino else "",
        "sobrantes": "; ".join(g.nombre for g in sobrantes),
        "actividades_a_mover": a_mover,
        "protegido": _booleano(protegido is not None),
        "nombre_protegido": protegido.nombre if protegido else "",
        "posicion_protegido": protegido.posicion if protegido else "",
        "ponderacion_activa": _booleano(estado.ponderacion_activa),
        "grupo_tareas_id": destino.id if destino else "",
        "aviso": estado.aviso,
        "url": aula["url"],
    }


def _orden_correcto(estado: EstadoGrupos) -> bool:
    """«Tareas» de primero y «Herramientas del profesor» de segundo.

    Se mira la posición RELATIVA y no el número: un curso puede tener los dos
    grupos bien ordenados en las posiciones 2 y 3 —pasa cuando se borró un
    grupo de delante— y eso en la interfaz se ve correcto.
    """
    destino, protegido = estado.destino, estado.protegido
    if destino is None:
        return False
    if protegido is None:
        return not estado.sobrantes
    return ((destino.posicion or 0) < (protegido.posicion or 0)
            and not estado.sobrantes)


def generar_informe_grupos(client: CanvasClient,
                           inventario: Inventario) -> Optional[Path]:
    """Informe: cómo se llaman los grupos, en qué orden y qué hay que consolidar."""
    aulas = inventario.objetivo
    if not aulas:
        print(Fore.YELLOW + f"\n⚠️  No hay {inventario.etiqueta_objetivo[1]}.")
        return None

    titulo("📝 Grupos de la página de Tareas — inventario (solo lectura)")
    print(Fore.WHITE + "El grupo de tareas se identifica por su CONTENIDO —lleva "
                       "actividades\ncalificables—, no por su nombre ni por su "
                       "ponderación: `group_weight`\nestá a 0 en toda la instancia.")
    print(Fore.WHITE + f"Lo acordado: «{GRUPO_TAREAS}» de primero y "
                       f"«{GRUPO_HERRAMIENTAS}» de segundo.")

    estados, errores = _revisar_en_paralelo(
        lambda aula: leer_estado_grupos(client, aula), aulas)
    filas = [_fila_grupos(e) for e in estados]

    path = OUTPUT_DIR / f"grupos_de_tareas_{generate_timestamp()}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen", _resumen_grupos(filas, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Aulas", filas, COLUMNAS_GRUPOS)
        _hoja(writer, "Nombre_Distinto",
              [f for f in filas if f["nombre_ok"] == "No"], COLUMNAS_GRUPOS)
        _hoja(writer, "Hay_Que_Consolidar",
              [f for f in filas if f["hay_que_consolidar"] == "Sí"], COLUMNAS_GRUPOS)
        _hoja(writer, "Orden_Distinto",
              [f for f in filas if f["orden_ok"] == "No"], COLUMNAS_GRUPOS)
        _hoja(writer, "Sin_Grupo_Calificable",
              [f for f in filas if f["nombre_tareas"] == ""], COLUMNAS_GRUPOS)
        _hoja(writer, "Sin_Grupo_Protegido",
              [f for f in filas if f["protegido"] == "No"], COLUMNAS_GRUPOS)
        _hoja(writer, "Ponderacion_Activa",
              [f for f in filas if f["ponderacion_activa"] == "Sí"], COLUMNAS_GRUPOS)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    print(Fore.WHITE
          + f"   {sum(1 for f in filas if f['nombre_ok'] == 'No')} con el grupo de "
            f"tareas mal nombrado · "
            f"{sum(1 for f in filas if f['hay_que_consolidar'] == 'Sí')} con grupos "
            f"de sobra · "
            f"{sum(1 for f in filas if f['orden_ok'] == 'No')} con el orden distinto")
    sin_grupo = sum(1 for f in filas if f["nombre_tareas"] == "")
    if sin_grupo:
        print(Fore.YELLOW + f"   ⚠️  {_n(sin_grupo, 'aula')} sin ningún grupo con "
                            "actividades calificables (hoja "
                            "'Sin_Grupo_Calificable'): ahí no hay nada que "
                            "renombrar.")
    return path


def _resumen_grupos(filas: Sequence[dict], errores: int) -> List[dict]:
    def _cuenta(campo, valor):
        return sum(1 for f in filas if f[campo] == valor)

    return [
        {"indicador": "Nombre estándar del grupo de tareas", "valor": GRUPO_TAREAS},
        {"indicador": "Nombre del grupo protegido", "valor": GRUPO_HERRAMIENTAS},
        {"indicador": "Aulas revisadas", "valor": len(filas)},
        {"indicador": f"El grupo de tareas se llama «{GRUPO_TAREAS}»",
         "valor": _cuenta("nombre_ok", "Sí")},
        {"indicador": "Se llama de otra forma", "valor": _cuenta("nombre_ok", "No")},
        {"indicador": "Sin ningún grupo con actividades calificables",
         "valor": sum(1 for f in filas if f["nombre_tareas"] == "")},
        {"indicador": "Con MÁS DE UN grupo con calificables",
         "valor": sum(1 for f in filas if f["grupos_calificables"] > 1)},
        {"indicador": "Con grupos de sobra (hay que consolidar)",
         "valor": _cuenta("hay_que_consolidar", "Sí")},
        {"indicador": "Actividades que habría que mover",
         "valor": sum(f["actividades_a_mover"] or 0 for f in filas)},
        {"indicador": "Orden correcto (Tareas antes de Herramientas)",
         "valor": _cuenta("orden_ok", "Sí")},
        {"indicador": "Orden distinto", "valor": _cuenta("orden_ok", "No")},
        {"indicador": f"Con el grupo «{GRUPO_HERRAMIENTAS}» reconocido",
         "valor": _cuenta("protegido", "Sí")},
        {"indicador": "Sin grupo de herramientas del profesor",
         "valor": _cuenta("protegido", "No")},
        {"indicador": "Con la ponderación por grupos ACTIVADA",
         "valor": _cuenta("ponderacion_activa", "Sí")},
        {"indicador": "Con avisos de lectura",
         "valor": sum(1 for f in filas if f["aviso"])},
        {"indicador": "No se pudieron revisar", "valor": errores},
    ]


# ── Acciones sobre los grupos ────────────────────────────────────────────

ACCION_RENOMBRAR_TAREAS = "Renombrar el grupo de tareas"
ACCION_CONSOLIDAR = "Consolidar en un solo grupo"
ACCION_REORDENAR_GRUPOS = "Reordenar los grupos"


def _sin_destino(aula: dict, accion: str, estado: EstadoGrupos) -> Optional[dict]:
    """La fila de error cuando no hay grupo de tareas sobre el que actuar."""
    if estado.aviso and not estado.grupos:
        return _fila_accion(aula, accion, RESULTADO_ERROR, detalle=estado.aviso)
    if estado.destino is None:
        return _fila_accion(
            aula, accion, RESULTADO_ERROR,
            detalle="ningún grupo lleva actividades calificables; no se sabe "
                    "cuál es el de tareas")
    return None


def accion_renombrar_grupo_tareas(client, aula, simular) -> dict:
    """Deja el grupo de las calificables con el nombre estándar.

    Manda SOLO el nombre. `group_weight` y `rules` viajan en el mismo PUT y
    mandarlos cambiaría en silencio cómo se calcula la nota.
    """
    estado = leer_estado_grupos(client, aula)
    fallo = _sin_destino(aula, ACCION_RENOMBRAR_TAREAS, estado)
    if fallo:
        return fallo

    destino = estado.destino
    actual = destino.nombre
    # Renombrar no mueve nada, pero el informe tiene que decir si además
    # quedan grupos de sobra: el nombre bueno con tres grupos detrás sigue
    # siendo un aula sin normalizar.
    nota = (f"quedan grupos de sobra: {'; '.join(g.nombre for g in estado.sobrantes)}"
            if estado.sobrantes else "")
    if actual == GRUPO_TAREAS:
        return _fila_accion(aula, ACCION_RENOMBRAR_TAREAS, RESULTADO_SIN_CAMBIO,
                            actual, actual, nota)
    if simular:
        return _fila_accion(aula, ACCION_RENOMBRAR_TAREAS, RESULTADO_SIMULADA,
                            actual, GRUPO_TAREAS, nota)

    ok, detalle = _put(client,
                       f"courses/{aula['curso_id']}/assignment_groups/{destino.id}",
                       {"name": GRUPO_TAREAS})
    return _fila_accion(aula, ACCION_RENOMBRAR_TAREAS,
                        RESULTADO_CAMBIADA if ok else RESULTADO_ERROR,
                        actual, GRUPO_TAREAS if ok else actual, detalle or nota)


def accion_reordenar_grupos(client, aula, simular) -> dict:
    """Deja «Tareas» de primero y «Herramientas del profesor» de segundo.

    Solo `position`. Canvas recoloca a los demás grupos alrededor del que se
    mueve, así que se manda el número acordado a cada uno de los dos y no una
    lista completa.
    """
    estado = leer_estado_grupos(client, aula)
    fallo = _sin_destino(aula, ACCION_REORDENAR_GRUPOS, estado)
    if fallo:
        return fallo

    destino, protegido = estado.destino, estado.protegido
    antes = "; ".join(f"{g.posicion}:{g.nombre}" for g in estado.grupos)
    if _orden_correcto(estado):
        return _fila_accion(aula, ACCION_REORDENAR_GRUPOS, RESULTADO_SIN_CAMBIO,
                            antes, antes)

    # Con grupos de sobra el orden no se puede dejar bien: consolidar primero
    # es lo que quita de en medio a los que estorban.
    if estado.sobrantes:
        return _fila_accion(
            aula, ACCION_REORDENAR_GRUPOS, RESULTADO_ERROR, antes, antes,
            "hay grupos de sobra; consolida antes: "
            + "; ".join(g.nombre for g in estado.sobrantes))

    movimientos = [(destino, POSICION_TAREAS)]
    if protegido is not None:
        movimientos.append((protegido, POSICION_HERRAMIENTAS))
    despues = "; ".join(f"{pos}:{g.nombre}" for g, pos in movimientos)

    if simular:
        return _fila_accion(aula, ACCION_REORDENAR_GRUPOS, RESULTADO_SIMULADA,
                            antes, despues)

    fallos = []
    for grupo, posicion in movimientos:
        if grupo.posicion == posicion:
            continue
        ok, detalle = _put(
            client, f"courses/{aula['curso_id']}/assignment_groups/{grupo.id}",
            {"position": str(posicion)})
        if not ok:
            fallos.append(f"{grupo.nombre}: {detalle}")
    if fallos:
        return _fila_accion(aula, ACCION_REORDENAR_GRUPOS, RESULTADO_ERROR,
                            antes, antes, " · ".join(fallos))
    return _fila_accion(aula, ACCION_REORDENAR_GRUPOS, RESULTADO_CAMBIADA,
                        antes, despues)


def _mover_actividad(client: CanvasClient, course_id: Any, actividad_id: Any,
                     grupo_id: Any) -> Tuple[bool, str]:
    """Cambia de grupo UNA actividad. Solo el grupo: nada más viaja en el PUT."""
    return _put(client, f"courses/{course_id}/assignments/{actividad_id}",
                {"assignment[assignment_group_id]": str(grupo_id)})


def _grupo_quedo_vacio(client: CanvasClient, course_id: Any,
                       grupo_id: Any) -> Tuple[bool, str]:
    """Relee el grupo y dice si ya no le queda ninguna actividad.

    Es el seguro antes del DELETE: el borrado solo debe llegar a un grupo
    vacío, porque un grupo con actividades dentro las pierde.
    """
    try:
        datos = client.request(
            "GET", f"courses/{course_id}/assignment_groups/{grupo_id}",
            params={"include[]": ["assignments"]}).json() or {}
    except Exception as e:  # noqa: BLE001
        return False, f"no se pudo comprobar si quedó vacío: {type(e).__name__}"
    quedan = datos.get("assignments")
    if quedan is None:
        return False, "Canvas no devolvió las actividades del grupo"
    if quedan:
        return False, f"aún le quedan {_n(len(quedan), 'actividad', 'actividades')}"
    return True, ""


def accion_consolidar_grupos(client, aula, simular) -> dict:
    """Deja UN solo grupo de tareas: mueve todo a «Tareas» y borra los demás.

    El grupo de `Herramientas del profesor` no entra: sobrevive siempre,
    porque el acuerdo es que siga en la posición 2.

    Se niega —y lo reporta— cuando la ponderación por grupos está activada:
    ahí mover una actividad de grupo SÍ cambia la nota, y eso no es una
    decisión que este script pueda tomar por nadie.
    """
    estado = leer_estado_grupos(client, aula)
    fallo = _sin_destino(aula, ACCION_CONSOLIDAR, estado)
    if fallo:
        return fallo

    destino = estado.destino
    sobrantes = estado.sobrantes
    antes = "; ".join(f"{g.nombre} ({len(g.actividades)})" for g in estado.grupos)

    if not sobrantes:
        return _fila_accion(aula, ACCION_CONSOLIDAR, RESULTADO_SIN_CAMBIO,
                            antes, antes, "ya tiene un solo grupo de tareas")

    if estado.ponderacion_activa:
        return _fila_accion(
            aula, ACCION_CONSOLIDAR, RESULTADO_ERROR, antes, antes,
            "no se consolida: el curso tiene la ponderación por grupos "
            "activada y mover actividades le cambiaría la nota"
            + (f" · {estado.aviso}" if estado.aviso else ""))

    a_mover = [(g, a) for g in sobrantes for a in g.actividades]
    plan = (f"se mueven {_n(len(a_mover), 'actividad', 'actividades')} a "
            f"«{destino.nombre}» ({destino.id}) y se "
            f"{'borra' if len(sobrantes) == 1 else 'borran'} "
            f"{_n(len(sobrantes), 'grupo')}: "
            + "; ".join(f"{g.nombre} ({g.id})" for g in sobrantes))

    if simular:
        quedaria = f"{destino.nombre} ({len(destino.actividades) + len(a_mover)})"
        return _fila_accion(aula, ACCION_CONSOLIDAR, RESULTADO_SIMULADA,
                            antes, quedaria, plan)

    course_id = aula["curso_id"]
    detalles, fallos = [], []
    movidas = 0
    for origen, actividad in a_mover:
        ok, detalle = _mover_actividad(client, course_id, actividad.get("id"),
                                       destino.id)
        if ok:
            movidas += 1
        else:
            fallos.append(f"no se pudo mover «{actividad.get('name')}» "
                          f"({actividad.get('id')}) de «{origen.nombre}»: {detalle}")

    for sobrante in sobrantes:
        vacio, motivo = _grupo_quedo_vacio(client, course_id, sobrante.id)
        if not vacio:
            fallos.append(f"no se borra «{sobrante.nombre}» ({sobrante.id}): {motivo}")
            continue
        # `move_assignments_to` aquí es un cinturón de más: el grupo se acaba
        # de comprobar vacío, pero si algo se hubiera colado entre la
        # comprobación y el borrado, se mueve en vez de morir.
        ok, detalle = _borrar(
            client, f"courses/{course_id}/assignment_groups/{sobrante.id}",
            params={"move_assignments_to": destino.id})
        if ok:
            detalles.append(f"borrado «{sobrante.nombre}» ({sobrante.id})")
        else:
            fallos.append(f"no se pudo borrar «{sobrante.nombre}» "
                          f"({sobrante.id}): {detalle}")

    detalles.insert(0, f"movidas {movidas} de "
                       f"{_n(len(a_mover), 'actividad', 'actividades')} a "
                       f"«{destino.nombre}» ({destino.id})")
    resultado = RESULTADO_ERROR if fallos else RESULTADO_CAMBIADA
    return _fila_accion(
        aula, ACCION_CONSOLIDAR, resultado, antes,
        f"{destino.nombre} ({len(destino.actividades) + movidas})",
        " · ".join(detalles + fallos))


# ── El menú ──────────────────────────────────────────────────────────────

def menu_grupos_de_tareas(client: CanvasClient, sesion: "Sesion") -> None:
    """Normalizar los grupos de la página de Tareas."""

    def _con_alcance(accion, hacer, aviso="", confirmacion_extra=""):
        inventario = sesion.datos()
        aulas = _elegir_alcance(inventario, inventario.objetivo, client,
                                inventario.solo_master)
        if aulas is None:
            print(Fore.YELLOW + "Cancelado.")
            return
        ejecutar_accion_lti(client, aulas, NORMA_GRUPOS, accion, hacer, aviso,
                            confirmacion_extra)

    recorrer_menu("📝 Grupos de la página de Tareas", [
        Opcion("📋 Informe: cómo se llaman los grupos, en qué orden y qué sobra",
               lambda: _generar(lambda: generar_informe_grupos(
                   client, sesion.datos()))),
        Opcion(f"✏️  Renombrar el grupo de tareas a «{GRUPO_TAREAS}»  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_RENOMBRAR_TAREAS,
                   lambda aula, sim: accion_renombrar_grupo_tareas(client, aula, sim),
                   aviso="Se renombra el grupo que lleva las actividades "
                         "CALIFICABLES.\n     No toca las actividades, ni la "
                         f"ponderación, ni «{GRUPO_HERRAMIENTAS}»."))),
        Opcion(f"✏️  Reordenar: «{GRUPO_TAREAS}» 1º y «{GRUPO_HERRAMIENTAS}» 2º  ESCRIBE",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_REORDENAR_GRUPOS,
                   lambda aula, sim: accion_reordenar_grupos(client, aula, sim),
                   aviso="Solo mueve la posición de los dos grupos. Las aulas con "
                         "grupos de\n     sobra se reportan sin tocar: hay que "
                         "consolidarlas antes."))),
        Opcion(f"🧹 Consolidar todo en «{GRUPO_TAREAS}» y borrar los grupos de sobra"
               "  BORRA",
               lambda: _generar(lambda: _con_alcance(
                   ACCION_CONSOLIDAR,
                   lambda aula, sim: accion_consolidar_grupos(client, aula, sim),
                   aviso="🧹 Mueve las actividades de los grupos de sobra a "
                         f"«{GRUPO_TAREAS}» y BORRA\n     esos grupos, ya vacíos. "
                         f"«{GRUPO_HERRAMIENTAS}» NO se toca.\n     Las actividades "
                         "se mueven una a una y el grupo se borra solo después\n"
                         "     de comprobarlo vacío. Míralas antes en la hoja "
                         "'Hay_Que_Consolidar'.",
                   confirmacion_extra="🗑️  Se borran los grupos que sobran y NO se "
                                      "deshace. ¿Seguro?"))),
    ])


# ── Movimiento de aulas: subcuenta y periodo ─────────────────────────────
#
# ESCRIBE EN CANVAS. Las dos operaciones son el mismo PUT a courses/:id
# —`course[account_id]` mueve de subcuenta, `course[term_id]` de periodo—,
# pero se ofrecen por separado porque responden a preguntas distintas y se
# equivocan de formas distintas.
#
# DE DÓNDE SALE EL DESTINO
# ------------------------
# No se elige a mano. La subcuenta destino se DEDUCE de dos datos:
#
#     nivel (del código SIS)  +  diseño instruccional (del archivo del área)
#                          ↓
#            Máster-Pregrados-Escenarios   (subcuenta 319)
#
# El nivel ya lo calcula `nivel_de()`. El diseño instruccional NO está en
# Canvas ni se puede deducir del curso: lo mantiene el área en
# data/03_aulas_master/diseno_instruccional_aulas_master.xlsx, que este
# script genera con los sis_id ya escritos para que solo haya que rellenar
# una columna.
#
# Que el destino se deduzca y no se escoja es lo que hace repetible el lote:
# dos corridas sobre el mismo archivo mandan las mismas aulas al mismo sitio,
# y un destino equivocado se corrige en el archivo, no en la cabeza de quien
# ejecuta.
#
# EL PERIODO, EN CAMBIO, NO NECESITA ARCHIVO
# ------------------------------------------
# Su regla es cerrada y ya vive en el script: el dígito del código dice el
# nivel, y cada nivel tiene su periodo (NIVEL_POR_PERIODO). Mover de periodo
# es, literalmente, reparar las aulas que `en_periodo_equivocado` ya reporta.
#
# POR QUÉ AVISA Y NO BLOQUEA
# --------------------------
# Un movimiento de subcuenta puede dejar un aula en el periodo que no le
# corresponde (o ya estarlo antes). Se avisa con el número delante y se anota
# en el informe, pero no se impide: son dos defectos independientes y quien
# ordena el lote puede estar arreglándolos en dos pasadas.

SUFIJO_SUBCUENTA = {"Pregrado": "Pregrados", "Posgrado": "Posgrados"}

# Los cuatro diseños instruccionales. Son los que nombran las subcuentas
# destino en Canvas (Máster-<nivel>-<diseño>), así que la lista y los
# nombres de subcuenta tienen que moverse juntos.
DISENOS = ("Tradicional", "Escenarios", "Unidades", "Secuencial")

ARCHIVO_DISENOS = "diseno_instruccional_aulas_master.xlsx"
HOJA_DISENOS = "Diseno"
COLUMNA_SIS = "sis_id"
COLUMNA_DISENO = "diseno_instruccional"

MOVIMIENTO_SUBCUENTA = "subcuenta"
MOVIMIENTO_PERIODO = "periodo"

RESULTADO_SIN_DESTINO = "Sin destino resoluble"

COLUMNAS_MOVIMIENTO = [
    "periodo_id", "periodo", "curso_id", "sis_id", "codigo_materia", "nivel",
    "nombre_curso", "movimiento", "origen_id", "origen", "destino_id",
    "destino", "resultado", "nivel_coherente_despues", "detalle", "url",
]

COLUMNAS_SIN_DESTINO = ["sis_id", "codigo_materia", "nivel", "nombre_curso",
                        "motivo", "url"]


def normalizar_diseno(valor: Any) -> str:
    """El diseño instruccional escrito por el área, en su forma canónica.

    Vacío si no se reconoce. Se comparan sin tildes ni mayúsculas porque el
    archivo lo diligencian personas, pero NO se adivinan sinónimos: un
    'Por Escenarios' o un 'Modelo 2022' se rechazan y salen en su hoja. Un
    destino adivinado manda el aula a una subcuenta equivocada, y eso no se
    nota hasta que alguien la busca donde ya no está.
    """
    normalizado = normalizar_titulo(valor)
    for diseno in DISENOS:
        if normalizar_titulo(diseno) == normalizado:
            return diseno
    return ""


def nombre_subcuenta_destino(nivel: str, diseno: str) -> str:
    """'Máster-Pregrados-Escenarios' a partir del nivel y el diseño.

    Vacío si falta cualquiera de los dos: sin nivel legible (hay aulas como
    MV-2324-000000) no hay destino que resolver.
    """
    sufijo = SUFIJO_SUBCUENTA.get(nivel)
    if not sufijo or not diseno:
        return ""
    return f"Máster-{sufijo}-{diseno}"


@dataclass(frozen=True)
class Subcuenta:
    """Una subcuenta de Canvas: su ID y su nombre."""
    id: Any
    nombre: str


def listar_subcuentas(client: CanvasClient) -> List[Subcuenta]:
    """El árbol completo de subcuentas bajo la cuenta raíz.

    Una sola llamada paginada con recursive=true. Hace falta para traducir
    el nombre de la subcuenta destino a su ID, que es lo único que acepta
    `course[account_id]`.
    """
    cuentas = client.paginate(
        f"accounts/{ACCOUNT_ID}/sub_accounts",
        params={"recursive": "true", "per_page": 100},
        operation="Listar subcuentas")
    return [Subcuenta(id=c.get("id"), nombre=str(c.get("name") or "").strip())
            for c in cuentas]


def indexar_subcuentas(subcuentas: Sequence[Subcuenta]) -> Dict[str, Subcuenta]:
    """Las subcuentas por nombre normalizado, para resolver destinos.

    Se indexa normalizado porque el nombre que arma el script
    ('Máster-Pregrados-Escenarios') tiene que emparejar con el que Canvas
    devuelve, y entre ellos difieren las tildes según cómo se creó la cuenta.
    """
    return {normalizar_titulo(s.nombre): s for s in subcuentas}


def leer_disenos(ruta: Path) -> Tuple[Dict[str, str], List[dict]]:
    """El archivo del área: {sis_id -> diseño canónico}, y lo que se rechazó.

    Las filas sin diligenciar NO son un error: el archivo trae las 1231 aulas
    y el área lo llena por tandas. Solo se rechaza lo que tiene algo escrito
    que no se reconoce.
    """
    df = pd.read_excel(ruta, sheet_name=HOJA_DISENOS)
    faltantes = {COLUMNA_SIS, COLUMNA_DISENO} - set(df.columns)
    if faltantes:
        raise ValueError(
            f"La hoja '{HOJA_DISENOS}' no tiene la columna "
            f"{', '.join(sorted(faltantes))}. ¿Se renombró?")

    disenos: Dict[str, str] = {}
    rechazadas: List[dict] = []
    for _, fila in df.iterrows():
        sis = str(fila[COLUMNA_SIS] or "").strip()
        crudo = str(fila[COLUMNA_DISENO] or "").strip()
        if not sis or not crudo or crudo.lower() == "nan":
            continue
        diseno = normalizar_diseno(crudo)
        if diseno:
            disenos[sis] = diseno
        else:
            rechazadas.append({"sis_id": sis, "valor_escrito": crudo})
    return disenos, rechazadas


def ruta_disenos() -> Path:
    return OUTPUT_DIR / ARCHIVO_DISENOS


def _fila_movimiento(aula: dict, movimiento: str, origen_id: Any, origen: str,
                     destino_id: Any, destino: str, resultado: str,
                     coherente_despues: str = "", detalle: str = "") -> dict:
    return {
        "periodo_id": aula["periodo_id"],
        "periodo": aula["periodo"],
        "curso_id": aula["curso_id"],
        "sis_id": aula["sis_id"],
        "codigo_materia": aula["codigo_materia"],
        "nivel": aula["nivel"],
        "nombre_curso": aula["nombre_curso"],
        "movimiento": movimiento,
        "origen_id": origen_id,
        "origen": origen,
        "destino_id": destino_id,
        "destino": destino,
        "resultado": resultado,
        "nivel_coherente_despues": coherente_despues,
        "detalle": detalle,
        "url": aula["url"],
    }


@dataclass(frozen=True)
class Movimiento:
    """Un aula con su destino ya resuelto, lista para moverse."""
    aula: dict
    tipo: str
    destino_id: Any
    destino: str

    @property
    def origen_id(self) -> Any:
        return (self.aula["subcuenta_id"] if self.tipo == MOVIMIENTO_SUBCUENTA
                else self.aula["periodo_id"])

    @property
    def origen(self) -> str:
        return (self.aula["subcuenta"] if self.tipo == MOVIMIENTO_SUBCUENTA
                else self.aula["periodo"])

    @property
    def ya_esta(self) -> bool:
        return str(self.origen_id) == str(self.destino_id)

    @property
    def campo(self) -> str:
        return ("course[account_id]" if self.tipo == MOVIMIENTO_SUBCUENTA
                else "course[term_id]")

    def coherencia_despues(self) -> str:
        """Si tras el movimiento el nivel concuerda con el periodo.

        Mover de subcuenta no cambia el periodo, así que se evalúa contra el
        que ya tiene; mover de periodo se evalúa contra el destino.
        """
        term = (self.destino_id if self.tipo == MOVIMIENTO_PERIODO
                else self.aula["periodo_id"])
        return coherencia_nivel(self.aula["nivel"], str(term))


def resolver_destino_subcuenta(aula: dict, disenos: Dict[str, str],
                               por_nombre: Dict[str, Subcuenta]
                               ) -> Tuple[Optional[Movimiento], str]:
    """El movimiento de subcuenta de un aula, o el motivo de que no lo haya."""
    diseno = disenos.get(aula["sis_id"], "")
    if not diseno:
        return None, f"sin diseño instruccional en {ARCHIVO_DISENOS}"

    nombre = nombre_subcuenta_destino(aula["nivel"], diseno)
    if not nombre:
        return None, (f"diseño '{diseno}' pero el código no dice el nivel "
                      "(ni Pregrado ni Posgrado)")

    subcuenta = por_nombre.get(normalizar_titulo(nombre))
    if subcuenta is None:
        return None, f"la subcuenta '{nombre}' no existe en Canvas"

    return Movimiento(aula, MOVIMIENTO_SUBCUENTA, subcuenta.id, subcuenta.nombre), ""


def resolver_destino_periodo(aula: dict, periodos: Dict[str, str]
                             ) -> Tuple[Optional[Movimiento], str]:
    """El movimiento de periodo de un aula según su nivel.

    La regla es la del script: el dígito del código dice el nivel y cada
    nivel tiene su periodo. No hace falta archivo.
    """
    nivel = aula["nivel"]
    if not nivel:
        return None, "el código no dice el nivel (ni Pregrado ni Posgrado)"

    destino_id = next((term for term, esperado in NIVEL_POR_PERIODO.items()
                       if esperado == nivel), None)
    if destino_id is None:
        return None, f"no hay periodo configurado para el nivel {nivel}"

    nombre = periodos.get(str(destino_id), f"term-{destino_id}")
    return Movimiento(aula, MOVIMIENTO_PERIODO, destino_id, nombre), ""


def mover_aula(client: CanvasClient, movimiento: Movimiento,
               simular: bool) -> dict:
    """Mueve UN aula. Devuelve la fila de su resultado.

    No lanza: el rechazo de Canvas sobre un aula es un resultado que se
    reporta, no un motivo para tumbar el lote.
    """
    def fila(resultado, detalle=""):
        return _fila_movimiento(
            movimiento.aula, movimiento.tipo, movimiento.origen_id,
            movimiento.origen, movimiento.destino_id, movimiento.destino,
            resultado, movimiento.coherencia_despues(), detalle)

    if movimiento.ya_esta:
        return fila(RESULTADO_SIN_CAMBIO)
    if simular:
        return fila(RESULTADO_SIMULADA)

    ok, detalle = _put(client, f"courses/{movimiento.aula['curso_id']}",
                       {movimiento.campo: movimiento.destino_id})
    if ok:
        return fila(RESULTADO_CAMBIADA)
    return fila(RESULTADO_ERROR, detalle)


def _resolver_movimientos(aulas: Sequence[dict], tipo: str,
                          disenos: Dict[str, str],
                          por_nombre: Dict[str, Subcuenta],
                          periodos: Dict[str, str]
                          ) -> Tuple[List[Movimiento], List[dict]]:
    """Los movimientos resolubles y las aulas que se quedaron sin destino."""
    movimientos: List[Movimiento] = []
    sin_destino: List[dict] = []
    for aula in aulas:
        if tipo == MOVIMIENTO_SUBCUENTA:
            movimiento, motivo = resolver_destino_subcuenta(aula, disenos, por_nombre)
        else:
            movimiento, motivo = resolver_destino_periodo(aula, periodos)
        if movimiento is None:
            sin_destino.append({
                "sis_id": aula["sis_id"], "codigo_materia": aula["codigo_materia"],
                "nivel": aula["nivel"], "nombre_curso": aula["nombre_curso"],
                "motivo": motivo, "url": aula["url"]})
        else:
            movimientos.append(movimiento)
    return movimientos, sin_destino


def _avisar_incoherencias(por_mover: Sequence[Movimiento]) -> None:
    """Las aulas que quedarán en el periodo que no les toca.

    Avisa, no bloquea: la incoherencia de nivel y el movimiento de subcuenta
    son defectos independientes, y puede estar arreglándose en dos pasadas.
    """
    incoherentes = [m for m in por_mover if m.coherencia_despues() == "No"]
    if not incoherentes:
        return
    print(Fore.YELLOW + f"\n⚠️  {_n(len(incoherentes), 'aula quedará', 'aulas quedarán')} "
                        "en el periodo que NO corresponde a su nivel.")
    print(Fore.WHITE + "   No impide el movimiento, pero queda anotado en el informe "
                       "(columna\n   'nivel_coherente_despues'). Se repara con "
                       "«Movimiento de Periodo».")


def ejecutar_movimiento(client: CanvasClient, inventario: Inventario,
                        tipo: str) -> Optional[Path]:
    """Mueve en bloque las Aulas Máster elegidas, de subcuenta o de periodo."""
    es_subcuenta = tipo == MOVIMIENTO_SUBCUENTA
    etiqueta = "Subcuenta" if es_subcuenta else "Periodo"

    # La ÚNICA acción que sigue siendo exclusiva de las aulas máster, y no por
    # descuido: los dos destinos se deducen de reglas que solo existen para las
    # semillas —subcuenta = nivel del código + diseño instruccional del archivo
    # del área; periodo = NIVEL_POR_PERIODO (105/106)—. Sobre un curso con NRC
    # no hay destino que resolver, y mover un curso con estudiantes de periodo
    # o de subcuenta es una operación distinta que nadie ha pedido aquí.
    if not inventario.solo_master:
        print(Fore.YELLOW + "\n⚠️  El movimiento de aulas solo aplica a las Aulas Máster.")
        print(Fore.WHITE + "   Sus destinos se deducen del código SIS y del diseño "
                           "instruccional,\n   que solo existen para las semillas. "
                           "Cambia el origen a Aulas Máster.")
        return None

    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas.")
        return None

    titulo(f"🚚 Movimiento de {etiqueta} — ESCRIBE EN CANVAS")

    disenos: Dict[str, str] = {}
    rechazadas: List[dict] = []
    por_nombre: Dict[str, Subcuenta] = {}

    if es_subcuenta:
        ruta = ruta_disenos()
        if not ruta.exists():
            print(Fore.RED + f"\n❌ No existe {ruta}.")
            print(Fore.WHITE + "   Genéralo con «Plantilla de diseño instruccional» "
                               "y pásaselo al área para\n   que diligencie la columna "
                               f"'{COLUMNA_DISENO}'.")
            return None
        disenos, rechazadas = leer_disenos(ruta)
        print(Fore.WHITE + f"\n  Archivo: {ruta.name}")
        print(Fore.WHITE + f"  Aulas con diseño diligenciado: {len(disenos)}")
        if rechazadas:
            print(Fore.YELLOW + f"  ⚠️  {_n(len(rechazadas), 'fila')} con un valor no "
                                f"reconocido (válidos: {', '.join(DISENOS)})")
        if not disenos:
            print(Fore.YELLOW + "\n⚠️  Nada que mover: el archivo no tiene ni un "
                                "diseño válido diligenciado.")
            return None
        print(Fore.WHITE + "  Consultando las subcuentas de Canvas…")
        por_nombre = indexar_subcuentas(listar_subcuentas(client))

    elegidas = _elegir_alcance(inventario, aulas)
    if elegidas is None:
        print(Fore.YELLOW + "Cancelado.")
        return None

    movimientos, sin_destino = _resolver_movimientos(
        elegidas, tipo, disenos, por_nombre, inventario.periodos)

    por_mover = [m for m in movimientos if not m.ya_esta]
    ya_estaban = [m for m in movimientos if m.ya_esta]

    print(Fore.WHITE + f"\n  Aulas elegidas:       {len(elegidas)}")
    print(Fore.WHITE + f"  Ya están en destino:  {len(ya_estaban)} (no se tocan)")
    print(Fore.WHITE + f"  Sin destino:          {len(sin_destino)}")
    print(Fore.CYAN + Style.BRIGHT + f"  Se van a mover:       {len(por_mover)}")

    if por_mover:
        destinos = sorted({f"{m.destino} ({m.destino_id})" for m in por_mover})
        print(Fore.WHITE + f"\n  Destinos: {', '.join(destinos)}")
        _avisar_incoherencias(por_mover)

    if not por_mover:
        print(Fore.GREEN + "\n✅ No hay nada que mover.")
        return None

    simular = preguntar_modo()
    if not simular and not confirmar(
            f"\n¿Confirmas MOVER {_n(len(por_mover), 'aula')} de {etiqueta.lower()} "
            "en Canvas?"):
        print(Fore.YELLOW + "Cancelado.")
        return None

    filas, errores = _revisar_en_paralelo(
        lambda m: mover_aula(client, m, simular), por_mover,
        descripcion="  Moviendo")
    filas += [_fila_movimiento(m.aula, m.tipo, m.origen_id, m.origen,
                               m.destino_id, m.destino, RESULTADO_SIN_CAMBIO,
                               m.coherencia_despues())
              for m in ya_estaban]

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"movimiento_{tipo}_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen",
              _resumen_movimiento(etiqueta, filas, simular, len(sin_destino),
                                  len(rechazadas), len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", filas, COLUMNAS_MOVIMIENTO)
        _hoja(writer, "Fallidas",
              [f for f in filas if f["resultado"] == RESULTADO_ERROR],
              COLUMNAS_MOVIMIENTO)
        _hoja(writer, "Sin_Destino", sin_destino, COLUMNAS_SIN_DESTINO)
        _hoja(writer, "Valor_No_Reconocido", rechazadas,
              ["sis_id", "valor_escrito"])
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    movidas = [f for f in filas
               if f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA)]
    fallidas = [f for f in filas if f["resultado"] == RESULTADO_ERROR]

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: se habrían movido {_n(len(movidas), 'aula')}. "
                          "No se tocó nada en Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(len(movidas), 'aula movida', 'aulas movidas')} · "
                           f"{_n(len(ya_estaban), 'aula')} ya estaba en destino")
    if fallidas:
        print(Fore.RED + f"   ⚠️  {_n(len(fallidas), 'aula')} falló y quedó como estaba "
                         "(hoja 'Fallidas').")
    if sin_destino:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(sin_destino), 'aula')} sin destino "
                            "(hoja 'Sin_Destino').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'aula')} no se pudo procesar "
                         "(hoja 'Errores').")
    if not simular and movidas:
        print(Fore.WHITE + "   ℹ️  El inventario en memoria quedó desactualizado; "
                           "se vuelve a descargar.")
    return path


def _resumen_movimiento(etiqueta: str, filas: Sequence[dict], simular: bool,
                        sin_destino: int, rechazadas: int,
                        errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Movimiento", "valor": f"Cambio de {etiqueta.lower()}"},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Aulas consideradas", "valor": len(filas)},
        {"indicador": "Movidas" if not simular else "Se moverían",
         "valor": _cuenta(RESULTADO_SIMULADA if simular else RESULTADO_CAMBIADA)},
        {"indicador": "Ya estaban en destino", "valor": _cuenta(RESULTADO_SIN_CAMBIO)},
        {"indicador": "Rechazadas por Canvas", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "Sin destino resoluble", "valor": sin_destino},
        {"indicador": "Valor de diseño no reconocido", "valor": rechazadas},
        {"indicador": "Quedan en periodo incoherente",
         "valor": sum(1 for f in filas
                      if f["nivel_coherente_despues"] == "No"
                      and f["resultado"] in (RESULTADO_CAMBIADA, RESULTADO_SIMULADA))},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── La plantilla de diseño instruccional ─────────────────────────────────
#
# Solo lee. Genera el archivo que el área diligencia, con los sis_id ya
# escritos: teclearlos a mano sobre 1231 aulas garantiza erratas, y una
# errata en el sis_id es un aula que nunca se mueve y que nadie busca.

COLUMNAS_PLANTILLA = [
    COLUMNA_SIS, COLUMNA_DISENO, "nombre_curso", "nivel", "periodo_id_actual",
    "periodo_actual", "subcuenta_id_actual", "subcuenta_actual", "curso_id",
    "url", "observacion",
]


def _fila_plantilla(aula: dict, diseno: str = "") -> dict:
    return {
        COLUMNA_SIS: aula["sis_id"],
        COLUMNA_DISENO: diseno,
        "nombre_curso": aula["nombre_curso"],
        "nivel": aula["nivel"],
        "periodo_id_actual": aula["periodo_id"],
        "periodo_actual": aula["periodo"],
        "subcuenta_id_actual": aula["subcuenta_id"],
        "subcuenta_actual": aula["subcuenta"],
        "curso_id": aula["curso_id"],
        "url": aula["url"],
        "observacion": "",
    }


def _validacion_diseno(path: Path, filas: int) -> None:
    """Deja la columna del diseño como desplegable en el Excel.

    Que los cuatro valores se elijan y no se escriban es lo que evita el
    'Por Escenarios' que después hay que rechazar fila por fila.
    """
    from openpyxl import load_workbook
    from openpyxl.worksheet.datavalidation import DataValidation

    libro = load_workbook(path)
    hoja = libro[HOJA_DISENOS]
    validacion = DataValidation(type="list", formula1='"' + ",".join(DISENOS) + '"',
                                allow_blank=True)
    validacion.errorTitle = "Diseño instruccional no válido"
    validacion.error = "Solo: " + ", ".join(DISENOS)
    hoja.add_data_validation(validacion)
    validacion.add(f"B2:B{filas + 1}")
    hoja.freeze_panes = "C2"
    for columna, ancho in zip("ABCDEFGHIJK", (22, 24, 46, 12, 18, 16, 20, 30, 12, 46, 28)):
        hoja.column_dimensions[columna].width = ancho
    libro.save(path)


def generar_plantilla_disenos(inventario: Inventario) -> Optional[Path]:
    """La plantilla que el área diligencia, conservando lo ya diligenciado.

    Regenerarla NO puede perder el trabajo hecho: si ya existe, se releen los
    diseños y se vuelcan en el archivo nuevo. Así la plantilla se puede
    refrescar cuando entran aulas nuevas sin pedirle al área que empiece de
    cero.
    """
    aulas = inventario.activas
    if not aulas:
        print(Fore.YELLOW + "\n⚠️  No hay aulas máster activas.")
        return None

    titulo("📝 Plantilla de diseño instruccional")

    path = ruta_disenos()
    previos: Dict[str, str] = {}
    if path.exists():
        previos, _ = leer_disenos(path)
        print(Fore.WHITE + f"\n  Ya existe: se conservan {_n(len(previos), 'diseño ya diligenciado', 'diseños ya diligenciados')}.")
        respaldo = backup_file(path)
        if respaldo:
            print(Fore.WHITE + f"  Respaldo: {respaldo.name}")

    filas = [_fila_plantilla(a, previos.get(a["sis_id"], ""))
             for a in sorted(aulas, key=lambda a: (a["nivel"], a["sis_id"]))]

    ubicacion: Dict[Tuple[Any, str, str], int] = {}
    for fila in filas:
        clave = (fila["subcuenta_id_actual"], fila["subcuenta_actual"],
                 fila["periodo_actual"])
        ubicacion[clave] = ubicacion.get(clave, 0) + 1
    resumen_ubicacion = [
        {"subcuenta_id": cuenta, "subcuenta": nombre, "periodo": periodo, "aulas": total}
        for (cuenta, nombre, periodo), total in
        sorted(ubicacion.items(), key=lambda kv: -kv[1])]

    instrucciones = [
        {"indicador": "Generado", "valor": generate_timestamp()},
        {"indicador": "Aulas máster activas", "valor": len(filas)},
        {"indicador": "Ya diligenciadas", "valor": sum(1 for f in filas if f[COLUMNA_DISENO])},
        {"indicador": "QUÉ DILIGENCIAR",
         "valor": f"Solo la columna '{COLUMNA_DISENO}' de la hoja '{HOJA_DISENOS}'"},
        {"indicador": "Valores válidos", "valor": ", ".join(DISENOS)},
        {"indicador": "No modificar",
         "valor": f"{COLUMNA_SIS} (es la clave que empareja con Canvas)"},
        {"indicador": "Destino que produce",
         "valor": "Máster-<Pregrados|Posgrados>-<diseño>, según el nivel del código"},
    ]

    with _excel(path) as writer:
        _hoja(writer, "Instrucciones", instrucciones, ["indicador", "valor"])
        _hoja(writer, HOJA_DISENOS, filas, COLUMNAS_PLANTILLA)
        _hoja(writer, "Ubicacion_Actual", resumen_ubicacion,
              ["subcuenta_id", "subcuenta", "periodo", "aulas"])
    _validacion_diseno(path, len(filas))

    print(Fore.GREEN + f"\n✅ Plantilla generada: {path}")
    print(Fore.WHITE + f"   {_n(len(filas), 'aula')} · diligencia la columna "
                       f"'{COLUMNA_DISENO}' (desplegable) y vuelve a «Movimiento "
                       "de Subcuentas».")
    return path


def menu_movimiento(client: CanvasClient, sesion: "Sesion") -> None:
    """Las tres opciones del movimiento de aulas.

    Tras un movimiento real el inventario en memoria miente (las aulas ya no
    están donde dice), así que se descarta para que el siguiente informe las
    vuelva a pedir.
    """
    def _mover(tipo):
        _generar(lambda: ejecutar_movimiento(client, sesion.datos(), tipo))
        sesion.refrescar()

    recorrer_menu("🚚 Movimiento de Aulas Máster", [
        Opcion("📝 Plantilla de diseño instruccional (genera el archivo)",
               lambda: _generar(lambda: generar_plantilla_disenos(sesion.datos()))),
        Opcion("🏫 Movimiento de Subcuentas  ✏️ ESCRIBE EN CANVAS",
               lambda: _mover(MOVIMIENTO_SUBCUENTA)),
        Opcion("📅 Movimiento de Periodo  ✏️ ESCRIBE EN CANVAS",
               lambda: _mover(MOVIMIENTO_PERIODO)),
    ])


# ── Duplicar Aulas Máster con un código nuevo ────────────────────────────
#
# Crea un aula NUEVA con el sis_id que pide el área y le copia el contenido
# completo de un aula máster activa. Lo que se duplica lo dice un archivo,
# duplicar_master.xlsx, que vive junto a este script (no en data/: lo
# diligencia el área, no lo genera el script).
#
# El origen se busca por CÓDIGO DE MATERIA entre las activas, no por su
# sis_id literal: el archivo trae los orígenes escritos con cinco ceros
# (TIC-49048-00000) y las aulas tienen seis. Es seguro porque la regla del
# catálogo es "un código, una sola aula"; si justo ese código está repetido
# la fila se rechaza en vez de elegir una de las dos al azar.
#
# El aula nueva nace en la subcuenta del origen (la subcuenta es el diseño
# instruccional, y la copia lo hereda) y en el periodo que le toca al nivel de
# su código NUEVO, que no tiene por qué ser el del origen.
#
# Nada se crea sin validar antes TODAS las filas: origen inexistente, código
# nuevo mal formado, repetido en el archivo o que ya existe en Canvas se
# rechazan y salen en el informe, y el resto sigue.

ARCHIVO_DUPLICAR = "duplicar_master.xlsx"

# Los encabezados se comparan normalizados (sin tildes ni mayúsculas): el
# archivo lo escribe una persona y 'ID Master origen' debe valer igual.
COLUMNA_DUP_ORIGEN = "ID Máster origen"
COLUMNA_DUP_NUEVO = "ID Máster nuevo"
COLUMNA_DUP_NOMBRE = "Nombre nuevo"

# El origen tal como llega en el archivo: el código y, opcionalmente, un
# sufijo de ceros de cualquier largo.
PATRON_ORIGEN_DUPLICAR = re.compile(r"^(?P<codigo>[A-Za-z]+-\d+)(?:-0+)?$")

# La copia de un aula grande tarda; sin tope, una migración atascada deja el
# hilo colgado para siempre.
ESPERA_MAXIMA_COPIA = 60 * 60
INTERVALO_SONDEO_COPIA = 15

RESULTADO_DUPLICADA = "Duplicada"
RESULTADO_DUP_SIMULADA = "Se duplicaría (simulación)"
RESULTADO_RECHAZADA = "Rechazada"
RESULTADO_COPIA_FALLIDA = "Creada, pero la copia falló"

COLUMNAS_DUPLICAR = [
    "fila_archivo", "origen_archivo", "origen_sis_id", "origen_curso_id",
    "origen_nombre", "nuevo_sis_id", "nuevo_nombre", "nivel_nuevo",
    "subcuenta_id", "subcuenta", "periodo_id", "periodo", "resultado",
    "detalle", "nuevo_curso_id", "migracion_id", "url_origen", "url_nuevo",
]


def ruta_duplicar() -> Path:
    return carpeta_script(__file__) / ARCHIVO_DUPLICAR


@dataclass
class Duplicacion:
    """Una fila del archivo, y lo que se resolvió de ella."""
    fila_archivo: int
    origen_archivo: str
    nuevo_sis_id: str
    nombre: str
    origen: Optional[dict] = None
    periodo_id: str = ""
    periodo: str = ""
    motivo: str = ""          # por qué se rechaza; vacío si es válida

    @property
    def valida(self) -> bool:
        return not self.motivo

    def fila(self, resultado: str, detalle: str = "", nuevo_curso_id: Any = "",
             migracion_id: Any = "") -> dict:
        o = self.origen or {}
        return {
            "fila_archivo": self.fila_archivo,
            "origen_archivo": self.origen_archivo,
            "origen_sis_id": o.get("sis_id", ""),
            "origen_curso_id": o.get("curso_id", ""),
            "origen_nombre": o.get("nombre_curso", ""),
            "nuevo_sis_id": self.nuevo_sis_id,
            "nuevo_nombre": self.nombre,
            "nivel_nuevo": nivel_de(_codigo_de(self.nuevo_sis_id)),
            "subcuenta_id": o.get("subcuenta_id", ""),
            "subcuenta": o.get("subcuenta", ""),
            "periodo_id": self.periodo_id,
            "periodo": self.periodo,
            "resultado": resultado,
            "detalle": detalle or self.motivo,
            "nuevo_curso_id": nuevo_curso_id,
            "migracion_id": migracion_id,
            "url_origen": o.get("url", ""),
            "url_nuevo": (f"{_host_canvas()}/courses/{nuevo_curso_id}"
                          if nuevo_curso_id else ""),
        }


def _codigo_de(sis_id: str) -> str:
    coincidencia = PATRON_AULA_MASTER.match(sis_id or "")
    return coincidencia.group("codigo") if coincidencia else ""


def _texto_celda(valor: Any) -> str:
    texto = str(valor if valor is not None else "").strip()
    return "" if texto.lower() == "nan" else texto


def leer_duplicaciones(ruta: Path) -> List[Duplicacion]:
    """Las filas del archivo, sin validar todavía contra Canvas.

    Las filas enteramente vacías se ignoran (un Excel arrastra filas en
    blanco al final); una a medio llenar sí se lee, para rechazarla con su
    motivo y que no desaparezca sin que nadie lo note.
    """
    df = pd.read_excel(ruta, dtype=str)
    por_normalizado = {normalizar_titulo(c): c for c in df.columns}
    columnas = {}
    faltantes = []
    for esperada in (COLUMNA_DUP_ORIGEN, COLUMNA_DUP_NUEVO, COLUMNA_DUP_NOMBRE):
        real = por_normalizado.get(normalizar_titulo(esperada))
        if real is None:
            faltantes.append(esperada)
        columnas[esperada] = real
    if faltantes:
        raise ValueError(f"{ruta.name} no tiene la columna "
                         f"{', '.join(repr(f) for f in faltantes)}. ¿Se renombró?")

    filas: List[Duplicacion] = []
    for posicion, (_, fila) in enumerate(df.iterrows(), start=2):
        origen = _texto_celda(fila[columnas[COLUMNA_DUP_ORIGEN]])
        nuevo = _texto_celda(fila[columnas[COLUMNA_DUP_NUEVO]])
        nombre = _texto_celda(fila[columnas[COLUMNA_DUP_NOMBRE]])
        if not (origen or nuevo or nombre):
            continue
        filas.append(Duplicacion(posicion, origen, nuevo.upper(), nombre))
    return filas


def _existe_en_canvas(client: CanvasClient, sis_id: str) -> Optional[bool]:
    """Si ya hay un curso con ese sis_id en TODA la instancia.

    Se pregunta a Canvas y no al inventario porque los sis_id son únicos en
    toda la cuenta: un curso con ese ID en cualquier otro periodo hace que la
    creación falle igual. None si Canvas no contesta con claridad.
    """
    respuesta = client.request(
        "GET", f"courses/sis_course_id:{quote(sis_id, safe='')}")
    if respuesta.status_code == 200:
        return True
    if respuesta.status_code == 404:
        return False
    return None


def validar_duplicaciones(client: CanvasClient, filas: Sequence[Duplicacion],
                          inventario: Inventario) -> None:
    """Resuelve el origen y el destino de cada fila, o anota por qué no.

    Deja `motivo` escrito en las que no se pueden hacer. El orden de las
    comprobaciones va de lo barato a lo caro: la consulta a Canvas solo se
    gasta en las filas que pasaron todo lo demás.
    """
    por_codigo: Dict[str, List[dict]] = {}
    for aula in inventario.activas:
        por_codigo.setdefault(aula["codigo_materia"].upper(), []).append(aula)

    vistos: Dict[str, int] = {}
    for dup in filas:
        if not dup.origen_archivo:
            dup.motivo = "falta el ID del aula de origen"
            continue
        if not dup.nuevo_sis_id:
            dup.motivo = "falta el ID nuevo"
            continue

        coincidencia = PATRON_ORIGEN_DUPLICAR.match(dup.origen_archivo)
        if not coincidencia:
            dup.motivo = (f"el ID de origen '{dup.origen_archivo}' no tiene la forma "
                          "<CÓDIGO>-000000")
            continue
        candidatas = por_codigo.get(coincidencia.group("codigo").upper(), [])
        if not candidatas:
            dup.motivo = ("el aula de origen no existe entre las Aulas Máster activas "
                          f"(código {coincidencia.group('codigo')})")
            continue
        if len(candidatas) > 1:
            dup.motivo = ("hay varias aulas activas con ese código ("
                          + ", ".join(a["sis_id"] for a in candidatas)
                          + "); no se elige una al azar")
            continue
        dup.origen = candidatas[0]
        if not str(dup.origen.get("subcuenta_id") or "").strip():
            dup.motivo = "Canvas no devolvió la subcuenta del aula de origen"
            continue

        codigo_nuevo = _codigo_de(dup.nuevo_sis_id)
        if not codigo_nuevo:
            dup.motivo = (f"el ID nuevo '{dup.nuevo_sis_id}' no tiene la forma "
                          "<CÓDIGO>-000000 (seis ceros)")
            continue
        if dup.nuevo_sis_id == dup.origen["sis_id"]:
            dup.motivo = "el ID nuevo es el mismo del origen"
            continue
        if dup.nuevo_sis_id in vistos:
            dup.motivo = (f"el ID nuevo ya aparece en la fila {vistos[dup.nuevo_sis_id]} "
                          "del archivo")
            continue
        vistos[dup.nuevo_sis_id] = dup.fila_archivo
        if codigo_nuevo.upper() in por_codigo:
            dup.motivo = ("ya hay un aula máster activa con el código "
                          f"{codigo_nuevo} ({por_codigo[codigo_nuevo.upper()][0]['sis_id']})")
            continue

        if not dup.nombre:
            dup.motivo = "falta el nombre del aula nueva"
            continue

        # El periodo lo decide el nivel del código NUEVO (regla del script).
        # Sin nivel legible se queda en el del origen, y se dice.
        nivel = nivel_de(codigo_nuevo)
        destino = next((t for t, n in NIVEL_POR_PERIODO.items() if n == nivel), None)
        dup.periodo_id = str(destino or dup.origen["periodo_id"])
        dup.periodo = inventario.periodos.get(dup.periodo_id, f"term-{dup.periodo_id}")

    pendientes = [d for d in filas if d.valida]
    if not pendientes:
        return
    print(Fore.WHITE + f"  Comprobando en Canvas que los {len(pendientes)} ID nuevos "
                       "no existan…")
    for dup in pendientes:
        existe = _existe_en_canvas(client, dup.nuevo_sis_id)
        if existe:
            dup.motivo = "ya existe un curso en Canvas con ese ID SIS"
        elif existe is None:
            dup.motivo = "Canvas no respondió al comprobar si el ID nuevo ya existe"


def _esperar_copia(client: CanvasClient, course_id: Any,
                   migracion_id: Any) -> Tuple[str, str]:
    """Sondea la copia hasta que termine. (estado, detalle)."""
    limite = time.time() + ESPERA_MAXIMA_COPIA
    estado = "unknown"
    while time.time() < limite:
        migracion = client.get(f"courses/{course_id}/content_migrations/{migracion_id}",
                               operation=f"Estado de la copia {migracion_id}")
        estado = str((migracion or {}).get("workflow_state") or "unknown")
        if estado in ("completed", "failed"):
            break
        time.sleep(INTERVALO_SONDEO_COPIA)
    else:
        return "timeout", (f"la copia no terminó en {ESPERA_MAXIMA_COPIA // 60} min; "
                           "puede seguir corriendo en Canvas")

    if estado == "failed":
        return estado, "Canvas marcó la copia como fallida"
    incidencias = list(client.paginate(
        f"courses/{course_id}/content_migrations/{migracion_id}/migration_issues",
        params={"per_page": 100}, operation="Incidencias de la copia", strict=False))
    if incidencias:
        return estado, f"copiada con {_n(len(incidencias), 'incidencia')} (ver Canvas)"
    return estado, ""


def duplicar_aula(client: CanvasClient, dup: Duplicacion, simular: bool) -> dict:
    """Crea el aula nueva y le copia el contenido del origen. Devuelve su fila.

    No lanza por un rechazo de Canvas: es un resultado del informe. Si el
    curso se crea pero la copia falla, el curso YA EXISTE y el informe lo
    dice con su ID — volver a correr el archivo lo rechazaría por repetido.
    """
    if simular:
        return dup.fila(RESULTADO_DUP_SIMULADA)

    origen = dup.origen
    respuesta = client.request("POST", f"accounts/{origen['subcuenta_id']}/courses", data={
        "course[name]": dup.nombre,
        "course[course_code]": dup.nombre,
        "course[sis_course_id]": dup.nuevo_sis_id,
        "course[term_id]": dup.periodo_id,
    })
    if not 200 <= respuesta.status_code < 300:
        return dup.fila(RESULTADO_ERROR, f"no se creó el curso: HTTP {respuesta.status_code}: "
                                         f"{(respuesta.text or '')[:200]}")
    nuevo_id = respuesta.json().get("id")

    respuesta = client.request("POST", f"courses/{nuevo_id}/content_migrations", json={
        "migration_type": "course_copy_importer",
        "settings": {"source_course_id": origen["curso_id"]},
    })
    if not 200 <= respuesta.status_code < 300:
        return dup.fila(RESULTADO_COPIA_FALLIDA,
                        f"no se lanzó la copia: HTTP {respuesta.status_code}: "
                        f"{(respuesta.text or '')[:200]}", nuevo_curso_id=nuevo_id)
    migracion_id = respuesta.json().get("id")

    estado, detalle = _esperar_copia(client, nuevo_id, migracion_id)
    resultado = RESULTADO_DUPLICADA if estado == "completed" else RESULTADO_COPIA_FALLIDA
    return dup.fila(resultado, detalle, nuevo_curso_id=nuevo_id, migracion_id=migracion_id)


def ejecutar_duplicacion(client: CanvasClient, inventario: Inventario) -> Optional[Path]:
    """Duplica las aulas que pide duplicar_master.xlsx con su código nuevo."""
    if not inventario.solo_master:
        print(Fore.YELLOW + "\n⚠️  La duplicación solo aplica a las Aulas Máster.")
        print(Fore.WHITE + "   El origen se busca entre las activas. Cambia el origen "
                           "a Aulas Máster.")
        return None

    titulo("🧬 Duplicar Aulas Máster — ESCRIBE EN CANVAS")

    ruta = ruta_duplicar()
    if not ruta.exists():
        print(Fore.RED + f"\n❌ No existe {ruta}.")
        print(Fore.WHITE + f"   Debe tener las columnas '{COLUMNA_DUP_ORIGEN}', "
                           f"'{COLUMNA_DUP_NUEVO}' y '{COLUMNA_DUP_NOMBRE}'.")
        return None

    filas = leer_duplicaciones(ruta)
    print(Fore.WHITE + f"\n  Archivo: {ruta.name} — {_n(len(filas), 'fila')}")
    if not filas:
        print(Fore.YELLOW + "\n⚠️  El archivo no tiene filas diligenciadas.")
        return None

    validar_duplicaciones(client, filas, inventario)
    validas = [d for d in filas if d.valida]
    rechazadas = [d for d in filas if not d.valida]

    print(Fore.WHITE + f"\n  Filas en el archivo:  {len(filas)}")
    print(Fore.WHITE + f"  Rechazadas:           {len(rechazadas)}")
    print(Fore.CYAN + Style.BRIGHT + f"  Se van a duplicar:    {len(validas)}")
    for dup in rechazadas:
        print(Fore.YELLOW + f"   ✗ fila {dup.fila_archivo}: {dup.origen_archivo} → "
                            f"{dup.nuevo_sis_id}: {dup.motivo}")

    if validas:
        simular = preguntar_modo()
        if not simular and not confirmar(
                f"\n¿Confirmas CREAR {_n(len(validas), 'aula nueva', 'aulas nuevas')} "
                "y copiarles el contenido?"):
            print(Fore.YELLOW + "Cancelado.")
            return None
        if not simular:
            print(Fore.WHITE + "   Cada copia tarda varios minutos; se lanzan en paralelo.")
    else:
        print(Fore.YELLOW + "\n⚠️  Ninguna fila se puede duplicar. Se genera el informe "
                            "con los motivos.")
        simular = True

    # _revisar_en_paralelo reporta los fallos con las claves de un aula.
    como_aula = [{"sis_id": d.nuevo_sis_id, "curso_id": d.origen["curso_id"],
                  "nombre_curso": d.nombre, "dup": d} for d in validas]
    resultados, errores = _revisar_en_paralelo(
        lambda a: duplicar_aula(client, a["dup"], simular), como_aula,
        descripcion="  Duplicando")
    resultados += [d.fila(RESULTADO_RECHAZADA) for d in rechazadas]
    resultados.sort(key=lambda f: f["fila_archivo"])

    sufijo = "_simulado" if simular else ""
    path = OUTPUT_DIR / f"duplicar_master_{generate_timestamp()}{sufijo}.xlsx"
    with _excel(path) as writer:
        _hoja(writer, "Resumen",
              _resumen_duplicacion(resultados, simular, len(errores)),
              ["indicador", "valor"])
        _hoja(writer, "Resultado", resultados, COLUMNAS_DUPLICAR)
        _hoja(writer, "Rechazadas",
              [f for f in resultados if f["resultado"] == RESULTADO_RECHAZADA],
              COLUMNAS_DUPLICAR)
        _hoja(writer, "Fallidas",
              [f for f in resultados
               if f["resultado"] in (RESULTADO_ERROR, RESULTADO_COPIA_FALLIDA)],
              COLUMNAS_DUPLICAR)
        _hoja(writer, "Errores", errores, COLUMNAS_ERRORES)

    def _cuenta(resultado) -> int:
        return sum(1 for f in resultados if f["resultado"] == resultado)

    print(Fore.GREEN + f"\n✅ Informe generado: {path}")
    if simular:
        print(Fore.CYAN + f"   🧪 SIMULACIÓN: se habrían duplicado "
                          f"{_n(_cuenta(RESULTADO_DUP_SIMULADA), 'aula')}. No se tocó Canvas.")
    else:
        print(Fore.WHITE + f"   {_n(_cuenta(RESULTADO_DUPLICADA), 'aula duplicada', 'aulas duplicadas')}")
    if _cuenta(RESULTADO_COPIA_FALLIDA):
        print(Fore.RED + f"   ⚠️  {_n(_cuenta(RESULTADO_COPIA_FALLIDA), 'aula')} se creó pero "
                         "la copia falló (hoja 'Fallidas', con el ID del curso nuevo).")
    if _cuenta(RESULTADO_ERROR):
        print(Fore.RED + f"   ⚠️  {_n(_cuenta(RESULTADO_ERROR), 'aula')} no se pudo crear "
                         "(hoja 'Fallidas').")
    if rechazadas:
        print(Fore.YELLOW + f"   ⚠️  {_n(len(rechazadas), 'fila rechazada', 'filas rechazadas')} "
                            "(hoja 'Rechazadas').")
    if errores:
        print(Fore.RED + f"   ⚠️  {_n(len(errores), 'fila')} no se pudo procesar "
                         "(hoja 'Errores').")
    return path


def _resumen_duplicacion(filas: Sequence[dict], simular: bool,
                         errores: int) -> List[dict]:
    def _cuenta(resultado) -> int:
        return sum(1 for f in filas if f["resultado"] == resultado)

    return [
        {"indicador": "Archivo", "valor": ARCHIVO_DUPLICAR},
        {"indicador": "Modo", "valor": "Simulación (no se tocó Canvas)" if simular
         else "Ejecución real"},
        {"indicador": "Filas del archivo", "valor": len(filas) + errores},
        {"indicador": "Duplicadas" if not simular else "Se duplicarían",
         "valor": _cuenta(RESULTADO_DUP_SIMULADA if simular else RESULTADO_DUPLICADA)},
        {"indicador": "Creadas, pero la copia falló", "valor": _cuenta(RESULTADO_COPIA_FALLIDA)},
        {"indicador": "No se pudieron crear", "valor": _cuenta(RESULTADO_ERROR)},
        {"indicador": "Rechazadas por validación", "valor": _cuenta(RESULTADO_RECHAZADA)},
        {"indicador": "No se pudieron procesar", "valor": errores},
    ]


# ── El universo de cursos: aulas máster o periodos académicos ────────────
#
# El kit nació sobre los periodos 105/106, pero NINGUNA de las acciones que
# escriben pregunta si el curso es un aula máster: todas reciben una fila de
# `fila_de_curso` y solo usan curso_id, estado y las columnas del informe. La
# prueba ya estaba en el script — `cursos_por_id_como_aulas` fabrica esas
# mismas filas para cursos cualesquiera pegados por URL, y `_elegir_curso_suelto`
# los deja pasar con un aviso, no con un bloqueo.
#
# Así que lo único atado a las aulas máster era de dónde salía la LISTA. Eso es
# lo que `Origen` desata: qué términos se inventarían y cómo se lee lo que hay
# dentro. Con `solo_master` se conserva el comportamiento de siempre (actuar
# sobre `inventario.activas`); sin él, el universo son todos los cursos del
# periodo y la clasificación pasa a ser un filtro que se ofrece, no una regla.
#
# Los periodos académicos NO se listan a mano: los resuelve
# `canvas_toolkit.cli.seleccionar_periodos`, el mismo menú (nivel de estudio →
# lote vigente / INGRESO / term_id crudo) que usa 01_fechas_actividades.py.
# Reusarlo es lo que hace que un periodo se elija igual en todo el repositorio.


@dataclass(frozen=True)
class Origen:
    """De dónde salen los cursos de una corrida, y cómo leerlos.

    `solo_master` no es cosmético: decide si las acciones actúan sobre
    `inventario.activas` (las aulas bien codificadas) o sobre todos los cursos
    del término. En un periodo académico no hay ninguna aula activa —sus
    cursos llevan NRC—, así que mantener el filtro dejaría el kit sin nada
    sobre lo que actuar.
    """
    term_ids: Tuple[str, ...]
    etiqueta: str
    solo_master: bool = True

    @classmethod
    def aulas_master(cls) -> "Origen":
        ids = tuple(terms_configurados())
        return cls(term_ids=ids, etiqueta=f"Aulas Máster (periodos {', '.join(ids)})",
                   solo_master=True)

    @classmethod
    def periodos(cls, seleccionados: Sequence[Any]) -> "Origen":
        """Desde los PeriodoSeleccionado que devuelve el toolkit."""
        ids = tuple(str(p.term_id) for p in seleccionados)
        etiquetas = [p.etiqueta for p in seleccionados]
        # La etiqueta se recorta: un lote de doce periodos no cabe en el
        # encabezado del menú, y lo que importa ahí es reconocer el origen.
        visibles = ", ".join(etiquetas[:3])
        if len(etiquetas) > 3:
            visibles += f" (+{len(etiquetas) - 3} más)"
        return cls(term_ids=ids, etiqueta=f"Periodos académicos: {visibles}",
                   solo_master=False)


def elegir_origen() -> Optional[Origen]:
    """Menú del universo de cursos. None si el usuario se echa atrás.

    Los periodos académicos se eligen con el selector del toolkit, que ya
    cubre las cuatro vías (lote vigente, INGRESO, term_id crudo) y valida el
    INGRESO contra el CSV antes de gastar una sola llamada a la API. Por eso
    no recibe cliente: aquí no se habla con Canvas — la descarga la hace
    después `Sesion.datos()` con los términos que salgan de aquí.
    """
    opcion = elegir_opcion("🌐 ¿Sobre qué cursos vas a trabajar?", [
        f"Aulas Máster — los periodos {', '.join(terms_configurados())}",
        "Cursos de periodos académicos — se eligen por nivel e INGRESO",
        "Cancelar",
    ])
    if opcion == "3":
        return None
    if opcion == "1":
        return Origen.aulas_master()

    try:
        df_terms = cargar_terms()
    except (TermsFileNoEncontrado, ValueError) as e:
        print(Fore.RED + f"\n❌ No se pudieron leer los periodos: {e}")
        return None

    seleccionados = seleccionar_periodos(df_terms)
    if not seleccionados:
        return None

    print(Fore.YELLOW + "\n  ⚠️  Vas a trabajar sobre CURSOS CON ESTUDIANTES, no sobre "
                        "aulas semilla.")
    print(Fore.WHITE + "     Las acciones que escriben afectan lo que ven los "
                       "estudiantes matriculados.")
    if not confirmar("\n¿Continuar con estos periodos?"):
        return None
    return Origen.periodos(seleccionados)


# ── Sesión y menú ────────────────────────────────────────────────────────

class Sesion:
    """Mantiene el inventario descargado para no volver a pedirlo por informe.

    Los dos informes salen de los mismos datos: bajarlos una vez y generarlos
    seguidos cuesta la mitad de cuota de API que hacerlo por separado.

    El `origen` viaja con la sesión porque decide dos cosas a la vez: qué
    términos se descargan y si las acciones actúan sobre las aulas activas o
    sobre todos los cursos. Cambiarlo invalida el inventario en memoria — son
    otros cursos.
    """

    def __init__(self, client: CanvasClient, origen: Origen):
        self.client = client
        self.origen = origen
        self._inventario: Optional[Inventario] = None

    @property
    def term_ids(self) -> List[str]:
        return list(self.origen.term_ids)

    @property
    def descargado(self) -> bool:
        return self._inventario is not None

    def datos(self) -> Inventario:
        if self._inventario is None:
            self._inventario = descargar(self.client, self.origen.term_ids,
                                         solo_master=self.origen.solo_master)
        return self._inventario

    def objetivo(self) -> List[dict]:
        """Los cursos sobre los que actúan las acciones, según el origen."""
        return self.datos().objetivo

    def cambiar_origen(self, origen: Origen) -> None:
        self.origen = origen
        self.refrescar()

    def refrescar(self) -> None:
        self._inventario = None

    def refrescar_y_avisar(self) -> None:
        self.refrescar()
        print(Fore.GREEN + "\n✅ Cursos descartados: el próximo informe "
                           "los vuelve a descargar de Canvas.")

    def elegir_origen_y_avisar(self) -> None:
        nuevo = elegir_origen()
        if nuevo is None:
            print(Fore.YELLOW + "Sin cambios: se sigue en "
                  + self.origen.etiqueta + ".")
            return
        self.cambiar_origen(nuevo)
        print(Fore.GREEN + f"\n✅ Ahora se trabaja sobre: {nuevo.etiqueta}")
        print(Fore.WHITE + "   Los cursos se descargan en el próximo informe o acción.")


MARCA_PENDIENTE = "· (pendiente)"


@dataclass(frozen=True)
class Opcion:
    """Una entrada de menú: lo que se lee y lo que hace al elegirla.

    Sin `accion` es una función todavía por construir. Se muestra igual, y
    marcada: el menú es también el mapa de lo que este script va a cubrir, y
    esconder lo que falta deja al usuario sin saber qué está previsto ni
    dónde va a aparecer.
    """
    etiqueta: str
    accion: Optional[Callable[[], Any]] = None

    @property
    def pendiente(self) -> bool:
        return self.accion is None

    @property
    def texto(self) -> str:
        return f"{self.etiqueta}  {MARCA_PENDIENTE}" if self.pendiente else self.etiqueta


@dataclass(frozen=True)
class Grupo:
    """Una rama del menú principal y lo que cuelga de ella."""
    etiqueta: str
    titulo: str
    opciones: List[Opcion]

    @property
    def texto(self) -> str:
        """La etiqueta con la cuenta de lo hecho, p. ej. '(1 de 3)'.

        Se ve desde el menú principal cuánto queda por construir en cada
        rama, sin tener que entrar en ella."""
        listas = sum(1 for o in self.opciones if not o.pendiente)
        if listas == len(self.opciones):
            return self.etiqueta
        return f"{self.etiqueta}  ({listas} de {len(self.opciones)})"


def menu_principal(grupos: Sequence[Grupo],
                   extras: Sequence[Opcion] = ()) -> List[Opcion]:
    """Una opción por rama del árbol, más los extras.

    Se muestran TODAS las ramas, también las que aún no tienen ninguna
    función construida. El árbol declarado es el acuerdo de dónde va a entrar
    cada cosa (ver EL ÁRBOL DEL MENÚ arriba), y sirve de poco si el único
    sitio donde se puede consultar es el código.
    """
    ramas = [
        # `g=g` no es adorno: sin el argumento por defecto, las lambdas
        # comparten la variable del bucle y todas acabarían abriendo el
        # último grupo.
        Opcion(grupo.texto, lambda g=grupo: recorrer_menu(g.titulo, g.opciones))
        for grupo in grupos
    ]
    return ramas + list(extras)


def recorrer_menu(encabezado: Union[str, Callable[[], str]],
                  opciones: Sequence[Opcion],
                  etiqueta_salida: str = "⬅️  Volver") -> None:
    """Muestra un menú y ejecuta lo elegido, hasta que se pida salir.

    El script crece por acumulación de funciones sobre las mismas aulas, así
    que los menús se declaran como datos (listas de Opcion) y se anidan
    pasando `recorrer_menu` como acción de una opción. Agregar una función es
    añadir una línea a la lista que le corresponde, no otro `elif` a una
    cadena que ya no cabe en pantalla.

    La salida se añade sola y siempre de última: ningún menú tiene que
    acordarse de ponerla y su número es predecible en todos. El encabezado
    puede ser un callable para que refleje el estado del momento (si los
    cursos ya están descargados, por ejemplo).
    """
    while True:
        texto = encabezado() if callable(encabezado) else encabezado
        etiquetas = [o.texto for o in opciones] + [etiqueta_salida]
        indice = int(elegir_opcion(texto, etiquetas)) - 1
        if indice == len(opciones):
            return

        elegida = opciones[indice]
        if elegida.pendiente:
            print(Fore.YELLOW + f"\n🚧 '{elegida.etiqueta}' todavía no está construida. "
                                "Aparece en el menú porque ya tiene sitio asignado.")
            continue
        elegida.accion()


def _generar(accion) -> None:
    """Ejecuta un informe sin que un fallo se lleve por delante la sesión.

    Un Ctrl+C durante una descarga larga, o un Excel abierto en otra ventana,
    son situaciones normales: vuelven al menú en vez de terminar el script y
    obligar a bajarlo todo otra vez. KeyboardInterrupt se nombra aparte
    porque 'except Exception' no lo ve.
    """
    try:
        accion()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n⏹️  Cancelado. No se generó el informe; vuelves al menú.")
    except CanvasAPIError as e:
        print(Fore.RED + f"\n❌ La API de Canvas falló y el informe no se generó: {e}")
    except PermissionError as e:
        print(Fore.RED + f"\n❌ No se pudo escribir el Excel: {e}")
        print(Fore.WHITE + "   ¿Tienes el archivo abierto? Ciérralo y vuelve a intentar.")
    except Exception as e:
        print(Fore.RED + f"\n❌ Error inesperado generando el informe: "
                         f"{type(e).__name__}: {e}")


def main() -> None:
    if not config.validate():
        sys.exit(1)

    titulo("🌱 Canvas LMS — Aulas Máster y cursos de periodo")

    print(Fore.WHITE + "Arranca sobre las Aulas Máster. Con «Cambiar el origen» se pasa a "
                       "los cursos\nde cualquier periodo académico, y el mismo kit de "
                       "acciones aplica sobre ellos.")
    print(Fore.WHITE + "Un aula máster activa es la que tiene ID SIS "
                       "'<CÓDIGO>-000000' (p. ej. TIC-52650-000000).")

    client = CanvasClient(timeout=TIMEOUT_HTTP)
    sesion = Sesion(client, Origen.aulas_master())

    def _duplicar():
        # Las aulas creadas son activas nuevas: el inventario en memoria ya no
        # las cuenta, y una segunda pasada del archivo no las vería repetidas.
        _generar(lambda: ejecutar_duplicacion(client, sesion.datos()))
        sesion.refrescar()

    # El árbol completo. Las opciones sin acción son las que faltan por
    # construir: se muestran marcadas para que el menú sea también el mapa de
    # lo previsto y de dónde va a entrar cada cosa.
    grupos = [
        Grupo("📚 Catálogo de aulas — qué aulas hay y cuáles cumplen",
              "📚 Catálogo de aulas", [
                  Opcion("📋 Inventario completo de los periodos (todos los cursos)",
                         lambda: _generar(lambda: generar_inventario_completo(sesion.datos()))),
                  Opcion("🌱 Solo las Aulas Máster activas (ID SIS -000000)",
                         lambda: _generar(lambda: generar_informe_activas(sesion.datos()))),
                  Opcion("🏷️  Nombres del aula"),
                  Opcion("🧬 Duplicar Aulas Máster con un código nuevo  ✏️ ESCRIBE EN CANVAS",
                         lambda: _duplicar()),
              ]),
        Grupo("⚙️  Configuración del aula — cómo está montada",
              "⚙️  Configuración del aula", [
                  Opcion("🔧 Configuraciones del curso",
                         lambda: recorrer_menu("🔧 Configuraciones del curso", [
                             Opcion("📋 Informe de configuraciones"),
                             Opcion("🚦 Publicar aulas  ✏️ ESCRIBE EN CANVAS",
                                    lambda: _generar(lambda: ejecutar_publicacion(
                                        client, sesion.datos(), EVENTO_PUBLICAR))),
                             Opcion("🚦 Despublicar aulas  ✏️ ESCRIBE EN CANVAS",
                                    lambda: _generar(lambda: ejecutar_publicacion(
                                        client, sesion.datos(), EVENTO_DESPUBLICAR))),
                             Opcion("🎯 SpeedGrader: activar filtro por grupo  ✏️ ESCRIBE",
                                    lambda: _generar(lambda: ejecutar_ajuste(
                                        client, sesion.datos(), ajuste_speedgrader(True)))),
                             Opcion("🎯 SpeedGrader: desactivar filtro por grupo  ✏️ ESCRIBE",
                                    lambda: _generar(lambda: ejecutar_ajuste(
                                        client, sesion.datos(), ajuste_speedgrader(False)))),
                             Opcion("📢 Anuncios recientes en la portada  ✏️ ESCRIBE",
                                    lambda: menu_anuncios(client, sesion)),
                         ])),
                  Opcion("🧭 Navegación del curso  ✏️ ESCRIBE EN CANVAS",
                         lambda: menu_navegacion(client, sesion)),
                  Opcion("🧰 Herramientas del profesor: Validación de módulo",
                         lambda: menu_lti(client, sesion, VALIDACION_MODULO)),
                  Opcion("🧰 Gestión de LTI  ✏️ ESCRIBE EN CANVAS",
                         lambda: menu_gestion_lti(client, sesion)),
                  Opcion("🚚 Movimiento de Aulas Máster",
                         lambda: menu_movimiento(client, sesion)),
                  Opcion("🔐 Permisos"),
              ]),
        Grupo("📦 Contenidos — qué recursos tiene cada aula",
              "📦 Contenidos de las aulas", [
                  Opcion("🎮 Simuladores: dónde aparecen PLEXIN y PEIBOX (censo completo)",
                         lambda: _generar(lambda: generar_informe_simuladores(
                             client, sesion.datos()))),
                  Opcion("📚 E-Books",
                         lambda: _generar(lambda: generar_informe_ebooks(
                             client, sesion.datos()))),
                  Opcion("📝 Actividades: grupos de la página de Tareas  ✏️ ESCRIBE",
                         lambda: menu_grupos_de_tareas(client, sesion)),
                  Opcion("📥 Importación de contenidos"),
              ]),
        Grupo("👥 Usuarios — quién está dentro del aula",
              "👥 Usuarios", [
                  Opcion("👤 Usuarios matriculados"),
              ]),
        Grupo("📣 Comunicación — anuncios y foros",
              "📣 Comunicación", [
                  Opcion("📢 Anuncios"),
                  Opcion("💬 Foros"),
              ]),
    ]

    extras = [
        Opcion("🌐 Cambiar el origen (Aulas Máster / periodos académicos)",
               sesion.elegir_origen_y_avisar),
        Opcion("🔄 Refrescar los cursos desde Canvas", sesion.refrescar_y_avisar),
    ]

    def encabezado() -> str:
        estado = "en memoria" if sesion.descargado else "sin descargar"
        return f"🧭 Menú principal — {sesion.origen.etiqueta} · cursos {estado}"

    recorrer_menu(encabezado, menu_principal(grupos, extras), etiqueta_salida="🚪 Salir")
    print(Fore.YELLOW + "\n👋 Hasta pronto.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

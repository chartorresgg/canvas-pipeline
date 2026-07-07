#!/usr/bin/env python3
"""
Auditoría de actividades de Canvas LMS por período.

Genera cuatro tipos de informe Excel:
  1. Ponderaciones  — total actividades y points_possible por curso,
                      top-10, cursos sin actividades.
  2. Fechas         — unlock_at / due_at / lock_at por actividad;
                      hojas "próximas 30 días" y "sin fechas asignadas".
  3. Multi-período  — comparativa consolidada entre períodos cargados.
  4. Bancos         — bancos de preguntas por curso: cantidad, preguntas
                      totales, promedio por banco, cursos sin bancos, top-20.

Consolida la reportería de: actividades_fechasv3.py, fechas_v4.py y las
métricas de bancos de auditoria_bancos.py.
Fuente de datos: API Canvas paginada vía canvas_toolkit.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from colorama import Fore, Style, init
from tqdm import tqdm

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient, config
from canvas_toolkit.io_utils import generate_timestamp

init(autoreset=True)

ACCOUNT_ID = config.CANVAS_ACCOUNT_ID
BAR = "─" * 60
OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "04_activities" / "informes"


def titulo(texto: str) -> None:
    print(Fore.CYAN + "\n" + BAR)
    print(Fore.CYAN + Style.BRIGHT + texto)
    print(Fore.CYAN + BAR)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _formatear_fecha(fecha_str: str | None) -> str:
    if not fecha_str:
        return "No definida"
    try:
        return (
            datetime.fromisoformat(fecha_str.replace("Z", "+00:00"))
            .strftime("%Y-%m-%d %H:%M:%S")
        )
    except Exception:
        return fecha_str


def _listar_cursos(client: CanvasClient, term_id: str) -> list[dict]:
    return list(client.paginate(
        f"accounts/{ACCOUNT_ID}/courses",
        params={"enrollment_term_id": term_id, "per_page": 100},
        operation=f"Listar cursos del período {term_id}",
    ))


def _listar_actividades(client: CanvasClient, course_id: int) -> list[dict]:
    return list(client.paginate(
        f"courses/{course_id}/assignments",
        params={"per_page": 100},
        operation=f"Listar actividades del curso {course_id}",
    ))


# ── Informe 1: Ponderaciones ──────────────────────────────────────────────────

def generar_informe_ponderaciones(client: CanvasClient,
                                   cursos_por_periodo: dict[str, list[dict]]) -> Path:
    """
    Por cada curso: total de actividades y suma de points_possible.
    Hojas: Detalle_Cursos, Resumen, Top_10_Actividades,
           Top_10_Ponderacion, Cursos_Sin_Actividades.
    """
    titulo("📊 Generando informe de ponderaciones y actividades...")
    filas: list[dict] = []

    for term_id, cursos in cursos_por_periodo.items():
        barra = tqdm(cursos, desc=f"  Período {term_id}", unit="curso",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")
        for curso in barra:
            actividades = _listar_actividades(client, curso["id"])
            puntos_total = 0
            tipos: dict[str, int] = {}
            for act in actividades:
                pts = act.get("points_possible") or 0
                puntos_total += pts
                for t in act.get("submission_types", ["unknown"]):
                    tipos[t] = tipos.get(t, 0) + 1

            filas.append({
                "Periodo_ID":         term_id,
                "Curso_ID":           curso["id"],
                "Curso_Nombre":       curso.get("name", ""),
                "Curso_Codigo":       curso.get("course_code", ""),
                "Total_Actividades":  len(actividades),
                "Ponderacion_Total":  puntos_total,
                "Estado_Curso":       curso.get("workflow_state", ""),
                "Tipos_Actividades":  ", ".join(f"{k}:{v}" for k, v in tipos.items()),
            })
        barra.close()

    df = pd.DataFrame(filas)
    periodos_str = "_".join(cursos_por_periodo.keys())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"informe_ponderaciones_{periodos_str}_{generate_timestamp()}.xlsx"

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Detalle_Cursos", index=False)

        pd.DataFrame({
            "Métrica": [
                "Períodos", "Total Cursos", "Total Actividades",
                "Ponderación Global", "Promedio Act/Curso",
                "Promedio Pond/Curso", "Cursos sin Actividades",
            ],
            "Valor": [
                periodos_str,
                len(df),
                int(df["Total_Actividades"].sum()),
                int(df["Ponderacion_Total"].sum()),
                round(df["Total_Actividades"].mean(), 2),
                round(df["Ponderacion_Total"].mean(), 2),
                int((df["Total_Actividades"] == 0).sum()),
            ],
        }).to_excel(writer, sheet_name="Resumen", index=False)

        df.nlargest(10, "Total_Actividades")[
            ["Periodo_ID", "Curso_Nombre", "Total_Actividades", "Ponderacion_Total"]
        ].to_excel(writer, sheet_name="Top_10_Actividades", index=False)

        df.nlargest(10, "Ponderacion_Total")[
            ["Periodo_ID", "Curso_Nombre", "Total_Actividades", "Ponderacion_Total"]
        ].to_excel(writer, sheet_name="Top_10_Ponderacion", index=False)

        df[df["Total_Actividades"] == 0][
            ["Periodo_ID", "Curso_Nombre", "Curso_Codigo", "Estado_Curso"]
        ].to_excel(writer, sheet_name="Cursos_Sin_Actividades", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    _imprimir_resumen_ponderaciones(df)
    return path


def _imprimir_resumen_ponderaciones(df: pd.DataFrame) -> None:
    print(Fore.WHITE + f"   Cursos procesados:      {len(df)}")
    print(Fore.WHITE + f"   Total actividades:      {int(df['Total_Actividades'].sum())}")
    print(Fore.WHITE + f"   Ponderación global:     {int(df['Ponderacion_Total'].sum())}")
    sin = int((df["Total_Actividades"] == 0).sum())
    if sin:
        print(Fore.YELLOW + f"   ⚠️  Cursos sin actividades: {sin}")


# ── Informe 2: Fechas detalladas ──────────────────────────────────────────────

def generar_informe_fechas(client: CanvasClient,
                            cursos_por_periodo: dict[str, list[dict]]) -> Path:
    """
    Por cada actividad: unlock_at, due_at, lock_at, ponderación y estado.
    Hojas: Actividades_Detalladas, Resumen_Por_Cursos, Estadisticas,
           Proximas_30_Dias (si las hay), Sin_Fechas (si las hay).
    """
    titulo("📅 Generando informe detallado de fechas...")
    actividades_filas: list[dict] = []
    resumen_cursos: list[dict] = []
    ahora = datetime.now(tz=timezone.utc)
    limite_30d = ahora + timedelta(days=30)

    for term_id, cursos in cursos_por_periodo.items():
        barra = tqdm(cursos, desc=f"  Período {term_id}", unit="curso",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")
        for curso in barra:
            actividades = _listar_actividades(client, curso["id"])
            ponderacion_total = 0

            for act in actividades:
                pts = act.get("points_possible") or 0
                ponderacion_total += pts
                actividades_filas.append({
                    "Periodo_ID":        term_id,
                    "Curso_ID":          curso["id"],
                    "Curso_Nombre":      curso.get("name", ""),
                    "Curso_Codigo":      curso.get("course_code", ""),
                    "Actividad_ID":      act.get("id"),
                    "Actividad_Nombre":  act.get("name", ""),
                    "Ponderacion":       pts,
                    "Fecha_Inicio":      _formatear_fecha(act.get("unlock_at")),
                    "Fecha_Vencimiento": _formatear_fecha(act.get("due_at")),
                    "Fecha_Bloqueo":     _formatear_fecha(act.get("lock_at")),
                    "Tipo_Submission":   ", ".join(act.get("submission_types", [])),
                    "Publicada":         "Sí" if act.get("published") else "No",
                })

            resumen_cursos.append({
                "Periodo_ID":        term_id,
                "Curso_ID":          curso["id"],
                "Curso_Nombre":      curso.get("name", ""),
                "Curso_Codigo":      curso.get("course_code", ""),
                "Total_Actividades": len(actividades),
                "Ponderacion_Total": ponderacion_total,
                "Estado_Curso":      curso.get("workflow_state", ""),
            })
        barra.close()

    # Actividades próximas a vencer
    proximas: list[dict] = []
    for row in actividades_filas:
        fv = row["Fecha_Vencimiento"]
        if fv == "No definida":
            continue
        try:
            dt = datetime.strptime(fv, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if ahora <= dt <= limite_30d:
                proximas.append({**row, "Dias_Restantes": (dt - ahora).days})
        except Exception:
            pass

    # Actividades sin ninguna fecha
    sin_fechas = [
        r for r in actividades_filas
        if r["Fecha_Inicio"] == "No definida"
        and r["Fecha_Vencimiento"] == "No definida"
        and r["Fecha_Bloqueo"] == "No definida"
    ]

    df_act = pd.DataFrame(actividades_filas)
    df_res = pd.DataFrame(resumen_cursos)
    periodos_str = "_".join(cursos_por_periodo.keys())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"informe_fechas_{periodos_str}_{generate_timestamp()}.xlsx"

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df_act.to_excel(writer, sheet_name="Actividades_Detalladas", index=False)
        df_res.to_excel(writer, sheet_name="Resumen_Por_Cursos", index=False)

        total_cursos = len(resumen_cursos)
        total_act = len(actividades_filas)
        pd.DataFrame({
            "Métrica": [
                "Períodos", "Total Cursos", "Total Actividades",
                "Ponderación Global", "Con Fecha Vencimiento",
                "Sin Ninguna Fecha", "Próximas 30 Días",
            ],
            "Valor": [
                periodos_str, total_cursos, total_act,
                int(df_res["Ponderacion_Total"].sum()),
                sum(1 for r in actividades_filas if r["Fecha_Vencimiento"] != "No definida"),
                len(sin_fechas),
                len(proximas),
            ],
        }).to_excel(writer, sheet_name="Estadisticas", index=False)

        if proximas:
            pd.DataFrame(sorted(proximas, key=lambda x: x["Dias_Restantes"])).to_excel(
                writer, sheet_name="Proximas_30_Dias", index=False
            )
        if sin_fechas:
            pd.DataFrame(sin_fechas).to_excel(writer, sheet_name="Sin_Fechas", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    print(Fore.WHITE + f"   Total actividades:         {total_act}")
    if proximas:
        print(Fore.YELLOW + f"   ⏰ Próximas a vencer (30d): {len(proximas)}")
    if sin_fechas:
        print(Fore.YELLOW + f"   ⚠️  Sin ninguna fecha:        {len(sin_fechas)}")
    return path


# ── Informe 3: Comparativa multi-período ─────────────────────────────────────

def generar_informe_multiperiodo(client: CanvasClient,
                                  cursos_por_periodo: dict[str, list[dict]]) -> Path:
    """
    Comparativa de actividades y ponderaciones entre períodos.
    Hojas: Detalle_Global, Comparativa_Periodos,
           P_{term_id} por cada período, Top_20_Actividades, Top_20_Ponderacion.
    """
    titulo("🌐 Generando informe comparativo multi-período...")
    filas: list[dict] = []
    resumen_periodos: list[dict] = []

    for term_id, cursos in cursos_por_periodo.items():
        total_act = 0
        total_pond = 0
        barra = tqdm(cursos, desc=f"  Período {term_id}", unit="curso",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")
        for curso in barra:
            actividades = _listar_actividades(client, curso["id"])
            pts = sum(a.get("points_possible") or 0 for a in actividades)
            total_act += len(actividades)
            total_pond += pts
            filas.append({
                "Periodo_ID":        term_id,
                "Curso_ID":          curso["id"],
                "Curso_Nombre":      curso.get("name", ""),
                "Curso_Codigo":      curso.get("course_code", ""),
                "Total_Actividades": len(actividades),
                "Ponderacion_Total": pts,
                "Estado_Curso":      curso.get("workflow_state", ""),
            })
        barra.close()
        n = len(cursos)
        resumen_periodos.append({
            "Periodo_ID":          term_id,
            "Total_Cursos":        n,
            "Total_Actividades":   total_act,
            "Total_Ponderacion":   total_pond,
            "Promedio_Act_Curso":  round(total_act / n, 2) if n else 0,
            "Promedio_Pond_Curso": round(total_pond / n, 2) if n else 0,
        })

    df_all = pd.DataFrame(filas)
    df_res = pd.DataFrame(resumen_periodos)
    periodos_str = "_".join(cursos_por_periodo.keys())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"informe_multiperiodo_{periodos_str}_{generate_timestamp()}.xlsx"

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df_all.to_excel(writer, sheet_name="Detalle_Global", index=False)
        df_res.to_excel(writer, sheet_name="Comparativa_Periodos", index=False)

        for term_id in cursos_por_periodo:
            df_p = df_all[df_all["Periodo_ID"] == term_id]
            if not df_p.empty:
                df_p.to_excel(writer, sheet_name=f"P_{term_id}"[:31], index=False)

        df_all.nlargest(20, "Total_Actividades")[
            ["Periodo_ID", "Curso_Nombre", "Total_Actividades", "Ponderacion_Total"]
        ].to_excel(writer, sheet_name="Top_20_Actividades", index=False)

        df_all.nlargest(20, "Ponderacion_Total")[
            ["Periodo_ID", "Curso_Nombre", "Total_Actividades", "Ponderacion_Total"]
        ].to_excel(writer, sheet_name="Top_20_Ponderacion", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    for r in resumen_periodos:
        print(Fore.WHITE + f"   Período {r['Periodo_ID']}: "
              f"{r['Total_Cursos']} cursos · {r['Total_Actividades']} actividades · "
              f"ponderación {r['Total_Ponderacion']}")
    return path


# ── Informe 4: Bancos de preguntas ───────────────────────────────────────────

def _metricas_bancos_curso(client: CanvasClient, course_id: int) -> dict:
    """Bancos del curso con conteo de preguntas por banco (paginado)."""
    bancos = list(client.paginate(
        f"courses/{course_id}/question_banks",
        params={"per_page": 100},
        operation=f"Bancos de preguntas del curso {course_id}",
    ))
    detalle = []
    total_preguntas = 0
    for banco in bancos:
        cantidad = sum(1 for _ in client.paginate(
            f"courses/{course_id}/question_banks/{banco['id']}/questions",
            params={"per_page": 100},
            operation=f"Preguntas del banco {banco['id']} (curso {course_id})",
        ))
        total_preguntas += cantidad
        detalle.append(f"{banco.get('title', 'Sin nombre')} ({cantidad} preg.)")
    return {
        "total_bancos": len(bancos),
        "total_preguntas": total_preguntas,
        "promedio_por_banco": round(total_preguntas / len(bancos), 2) if bancos else 0.0,
        "detalle": " | ".join(detalle) if detalle else "Sin bancos",
    }


def generar_informe_bancos(client: CanvasClient,
                            cursos_por_periodo: dict[str, list[dict]]) -> Path:
    """
    Por cada curso: cantidad de bancos, preguntas totales y promedio por banco.
    Hojas: Detalle_Cursos, Resumen, Top_20_Bancos, Cursos_Sin_Bancos, Errores.
    Nota: cuenta las preguntas banco por banco — es el informe más lento.
    """
    titulo("🗂️  Generando informe de bancos de preguntas...")
    filas: list[dict] = []
    errores: list[dict] = []

    for term_id, cursos in cursos_por_periodo.items():
        barra = tqdm(cursos, desc=f"  Período {term_id}", unit="curso",
                     bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}", colour="cyan")
        for curso in barra:
            try:
                metricas = _metricas_bancos_curso(client, curso["id"])
            except Exception as e:
                errores.append({
                    "Periodo_ID": term_id, "Curso_ID": curso["id"],
                    "Curso_Nombre": curso.get("name", ""), "Error": str(e),
                })
                continue
            filas.append({
                "Periodo_ID":              term_id,
                "Curso_ID":                curso["id"],
                "Curso_Nombre":            curso.get("name", ""),
                "Curso_Codigo":            curso.get("course_code", ""),
                "SIS_Course_ID":           curso.get("sis_course_id", ""),
                "Total_Bancos":            metricas["total_bancos"],
                "Total_Preguntas":         metricas["total_preguntas"],
                "Promedio_Preguntas_Banco": metricas["promedio_por_banco"],
                "Detalle_Bancos":          metricas["detalle"],
                "Estado_Curso":            curso.get("workflow_state", ""),
            })
        barra.close()

    df = pd.DataFrame(filas)
    periodos_str = "_".join(cursos_por_periodo.keys())
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"informe_bancos_{periodos_str}_{generate_timestamp()}.xlsx"

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Detalle_Cursos", index=False)

        total_bancos = int(df["Total_Bancos"].sum()) if not df.empty else 0
        total_preguntas = int(df["Total_Preguntas"].sum()) if not df.empty else 0
        pd.DataFrame({
            "Métrica": [
                "Períodos", "Total Cursos", "Total Bancos", "Total Preguntas",
                "Promedio Bancos por Curso", "Promedio Preguntas por Curso",
                "Promedio Preguntas por Banco", "Cursos sin Bancos",
                "Cursos con Error",
            ],
            "Valor": [
                periodos_str,
                len(df),
                total_bancos,
                total_preguntas,
                round(df["Total_Bancos"].mean(), 2) if not df.empty else 0,
                round(df["Total_Preguntas"].mean(), 2) if not df.empty else 0,
                round(total_preguntas / total_bancos, 2) if total_bancos else 0,
                int((df["Total_Bancos"] == 0).sum()) if not df.empty else 0,
                len(errores),
            ],
        }).to_excel(writer, sheet_name="Resumen", index=False)

        if not df.empty:
            df.nlargest(20, "Total_Bancos")[
                ["Periodo_ID", "Curso_Nombre", "Curso_Codigo", "Total_Bancos",
                 "Total_Preguntas", "Promedio_Preguntas_Banco", "Detalle_Bancos"]
            ].to_excel(writer, sheet_name="Top_20_Bancos", index=False)

            sin_bancos = df[df["Total_Bancos"] == 0][
                ["Periodo_ID", "Curso_Nombre", "Curso_Codigo", "SIS_Course_ID", "Estado_Curso"]
            ]
            if not sin_bancos.empty:
                sin_bancos.to_excel(writer, sheet_name="Cursos_Sin_Bancos", index=False)

        if errores:
            pd.DataFrame(errores).to_excel(writer, sheet_name="Errores", index=False)

    print(Fore.GREEN + f"\n✅ Reporte: {path}")
    print(Fore.WHITE + f"   Cursos procesados: {len(df)}  ·  Bancos: {int(df['Total_Bancos'].sum()) if not df.empty else 0}"
                       f"  ·  Preguntas: {int(df['Total_Preguntas'].sum()) if not df.empty else 0}")
    if errores:
        print(Fore.YELLOW + f"   ⚠️  Cursos con error: {len(errores)} (ver hoja Errores)")
    return path


# ── Menú interactivo ──────────────────────────────────────────────────────────

def _pedir_periodos() -> list[str]:
    print(Fore.WHITE + "\nIngrese uno o más IDs de período separados por coma.")
    print(Fore.WHITE + "Ejemplo:  1163   o   1163,1164,1165")
    while True:
        raw = input(Fore.YELLOW + "Período(s): " + Style.RESET_ALL).strip()
        ids = [p.strip() for p in raw.split(",") if p.strip().isdigit()]
        if ids:
            return ids
        print(Fore.RED + "❌ Ingrese al menos un ID numérico válido.")


def _cargar_periodos(client: CanvasClient, periodos_list: list[str]) -> dict[str, list[dict]]:
    resultado: dict[str, list[dict]] = {}
    for term_id in periodos_list:
        cursos = _listar_cursos(client, term_id)
        resultado[term_id] = cursos
        icono = "✅" if cursos else "⚠️ "
        print(Fore.WHITE + f"  {icono} Período {term_id}: {len(cursos)} cursos")
    return resultado


def main():
    if not config.validate():
        sys.exit(1)

    titulo("🎓 Canvas LMS — Auditoría de actividades por período")
    client = CanvasClient()

    periodos_list = _pedir_periodos()
    cursos_por_periodo = _cargar_periodos(client, periodos_list)

    total_cursos = sum(len(c) for c in cursos_por_periodo.values())
    if total_cursos == 0:
        print(Fore.RED + "❌ No se encontraron cursos en los períodos indicados.")
        sys.exit(1)

    while True:
        n_p = len(cursos_por_periodo)
        titulo(f"🧭 Menú — {n_p} período(s) · {total_cursos} cursos")
        print(Fore.WHITE + "  1) 📊 Informe de ponderaciones y actividades")
        print(Fore.WHITE + "  2) 📅 Informe detallado de fechas")
        print(Fore.WHITE + "  3) 🌐 Informe comparativo multi-período")
        print(Fore.WHITE + "  4) 🗂️  Informe de bancos de preguntas (lento: cuenta pregunta por banco)")
        print(Fore.WHITE + "  5) 🔄 Cambiar períodos")
        print(Fore.WHITE + "  6) 🚪 Salir")

        opcion = input(Fore.YELLOW + "\nElige una opción [1-6]: " + Style.RESET_ALL).strip()

        if opcion == "1":
            generar_informe_ponderaciones(client, cursos_por_periodo)
        elif opcion == "2":
            generar_informe_fechas(client, cursos_por_periodo)
        elif opcion == "3":
            generar_informe_multiperiodo(client, cursos_por_periodo)
        elif opcion == "4":
            generar_informe_bancos(client, cursos_por_periodo)
        elif opcion == "5":
            periodos_list = _pedir_periodos()
            cursos_por_periodo = _cargar_periodos(client, periodos_list)
            total_cursos = sum(len(c) for c in cursos_por_periodo.values())
        elif opcion == "6":
            print(Fore.YELLOW + "\n👋 Hasta pronto.")
            break
        else:
            print(Fore.RED + "❌ Opción inválida, elige entre 1 y 6.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(Fore.YELLOW + "\n\n👋 Interrumpido por el usuario")

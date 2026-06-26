import sys
from pathlib import Path
from colorama import Fore, init

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from canvas_toolkit import CanvasClient

init(autoreset=True)
client = CanvasClient()


def publicar_curso(course_id):
    result = client.put(f"courses/{course_id}", data={"offer": "true"})
    if result is not None:
        print(Fore.GREEN + "✅ Curso publicado exitosamente.")
    else:
        print(Fore.RED + "❌ Error al publicar el curso.")


def mover_curso_a_subcuenta(course_id, term_id, account_id):
    result = client.put(f"courses/{course_id}", data={
        "course[enrollment_term_id]": term_id,
        "course[account_id]": account_id,
    })
    if result is not None:
        print(Fore.GREEN + f"✅ Término actualizado a ID {term_id} y subcuenta movida a ID {account_id}.")
        publicar_curso(course_id)
    else:
        print(Fore.RED + "❌ No se pudo actualizar el término o subcuenta.")


def diagnostico_y_ajuste(course_id):
    data = client.get(f"courses/{course_id}?include[]=term&include[]=permissions")
    if data is None:
        print(Fore.RED + "❌ No se pudo obtener el curso.")
        return

    estado = data.get("workflow_state")
    start = data.get("start_at")
    term = data.get("term", {})
    term_start = term.get("start_at")
    term_id = data.get("enrollment_term_id")

    if estado != "unpublished":
        print(Fore.GREEN + "✅ El curso ya está publicado.")
        return

    print(Fore.YELLOW + f"\n📌 El curso está sin publicar y con term_id = {term_id}.")
    if not start and not term_start:
        print(Fore.RED + "⛔ El curso NO tiene fechas (ni propias ni en el término).")
        tipo = input("¿Este curso es de Pregrado o Posgrado? (pre/pos): ").strip().lower()
        if tipo == "pre":
            mover_curso_a_subcuenta(course_id, term_id=105, account_id=10)
        elif tipo == "pos":
            mover_curso_a_subcuenta(course_id, term_id=106, account_id=15)
        else:
            print(Fore.RED + "❌ Respuesta inválida.")
    else:
        publicar = input(Fore.YELLOW + "¿Deseas publicar el curso ahora? (s/n): ").strip().lower()
        if publicar == "s":
            publicar_curso(course_id)
        else:
            print(Fore.BLUE + "ℹ️ Publicación cancelada.")


if __name__ == "__main__":
    course_id = input("🆔 Ingrese el ID del curso: ").strip()
    diagnostico_y_ajuste(course_id)

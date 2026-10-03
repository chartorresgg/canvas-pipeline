"""Los enlaces entre documentos deben apuntar a archivos que existen.

La documentación vive en el repo (docs-as-code), así que se valida igual que
el código. Al reorganizar docs/ en carpetas se rompieron enlaces que nadie
habría visto hasta hacer clic; y ya había otros rotos de antes, como los que
apuntaban a arquitectura_v3.md después de renombrarlo.

Solo se revisan enlaces relativos a archivos del repo. Los externos (http) y
las anclas dentro del mismo documento (#seccion) quedan fuera.
"""

import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# [texto](destino) — el destino sin espacios y sin la parte #ancla.
ENLACE = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


def documentos():
    yield RAIZ / "README.md"
    yield from sorted((RAIZ / "docs").rglob("*.md"))
    yield from sorted((RAIZ / "scripts").rglob("README.md"))


def enlaces_rotos():
    rotos = []
    for doc in documentos():
        texto = doc.read_text(encoding="utf-8")
        # Los bloques de código muestran ejemplos, no enlaces reales.
        texto = re.sub(r"```.*?```", "", texto, flags=re.S)
        for destino in ENLACE.findall(texto):
            if re.match(r"[a-z]+:", destino):  # http:, https:, mailto:
                continue
            if not (doc.parent / destino).resolve().exists():
                rotos.append(f"{doc.relative_to(RAIZ).as_posix()} -> {destino}")
    return rotos


class TestEnlacesDocs(unittest.TestCase):
    def test_todo_enlace_relativo_existe(self):
        rotos = enlaces_rotos()
        self.assertEqual(rotos, [], "enlaces rotos en la documentación:\n  "
                         + "\n  ".join(rotos))


if __name__ == "__main__":
    unittest.main()

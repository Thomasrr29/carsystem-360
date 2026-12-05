"""Linux distingue mayúsculas y minúsculas; Windows no. Esto evita que algo funcione en el portátil y falle en Railway."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
REFERENCIADOS = ["datos/INV-01.csv", "web/index.html", "app/main.py", "requirements.txt", ".python-version"]


def test_las_rutas_coinciden_exactamente():
    for ruta in REFERENCIADOS:
        actual = RAIZ
        for parte in Path(ruta).parts:
            nombres = {hijo.name for hijo in actual.iterdir()}
            assert parte in nombres, f"{ruta}: '{parte}' no existe con esas mayúsculas en {actual}"
            actual = actual / parte

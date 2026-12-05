"""Respaldo y restauración de la base SQLite.

    python -m app.respaldo respaldar
    python -m app.respaldo restaurar [archivo.db] [--si]

Usa la API de respaldo de SQLite: copia una foto consistente aunque la app esté
encendida, con lo que aún esté en el archivo -wal. Antes de restaurar guarda un
respaldo de seguridad del estado actual, así que restaurar también se puede deshacer.
"""

import sqlite3
import sys
from pathlib import Path

from . import config

CARPETA = config.RAIZ / "respaldos"


def _copiar(origen: Path, destino: Path) -> None:
    fuente = sqlite3.connect(origen)
    copia = sqlite3.connect(destino)
    try:
        fuente.backup(copia)
    finally:
        copia.close()
        fuente.close()


def _nombre_libre(prefijo: str) -> Path:
    """Nunca reutiliza un nombre: dos respaldos en el mismo segundo no se pisan."""
    marca = f"{config.ahora():%Y%m%d-%H%M%S}"
    destino = CARPETA / f"{prefijo}-{marca}.db"
    numero = 2
    while destino.exists():
        destino = CARPETA / f"{prefijo}-{marca}-{numero}.db"
        numero += 1
    return destino


def respaldar(destino: Path | None = None) -> Path:
    base = config.ruta_base()
    if not base.exists():
        raise SystemExit(f"No hay base en {base}: arranca la aplicación una vez para crearla.")
    CARPETA.mkdir(parents=True, exist_ok=True)
    destino = destino or _nombre_libre("carsystem")
    _copiar(base, destino)
    return destino


def ultimo() -> Path | None:
    respaldos = list(CARPETA.glob("carsystem-*.db"))
    return max(respaldos, key=lambda r: r.stat().st_mtime) if respaldos else None


def _validar(archivo: Path) -> None:
    if not archivo.is_file():
        raise SystemExit(f"No existe el respaldo {archivo}.")
    try:
        con = sqlite3.connect(f"file:{archivo.as_posix()}?mode=ro", uri=True)
        try:
            integridad = con.execute("PRAGMA integrity_check").fetchone()[0]
            tablas = {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        finally:
            con.close()
    except sqlite3.DatabaseError as error:
        raise SystemExit(f"{archivo.name} no es una base SQLite válida ({error}).") from None
    if integridad != "ok" or not {"solicitudes", "referencias"} <= tablas:
        raise SystemExit(f"{archivo.name} no es un respaldo de Carsystem 360 o está dañado.")


def restaurar(archivo: Path) -> Path | None:
    """Reemplaza la base por el respaldo. Devuelve el respaldo de seguridad del estado anterior."""
    _validar(archivo)
    base = config.ruta_base()
    seguridad = None
    if base.exists():
        CARPETA.mkdir(parents=True, exist_ok=True)
        seguridad = respaldar(_nombre_libre("antes-de-restaurar"))
    base.parent.mkdir(parents=True, exist_ok=True)
    _copiar(archivo, base)
    return seguridad


def main(argumentos: list[str]) -> None:
    comando = argumentos[0] if argumentos else ""
    if comando == "respaldar":
        print(f"Respaldo listo: {respaldar()}")
        return
    if comando == "restaurar":
        rutas = [a for a in argumentos[1:] if a != "--si"]
        archivo = Path(rutas[0]) if rutas else ultimo()
        if archivo is None:
            raise SystemExit(f"No hay respaldos en {CARPETA}.")
        if "--si" not in argumentos:
            respuesta = input(f"Esto reemplaza la base actual por {archivo.name}. Escribe SI para seguir: ")
            if respuesta.strip().upper() != "SI":
                print("No se cambió nada.")
                return
        seguridad = restaurar(archivo)
        print(f"Base restaurada desde {archivo.name}.")
        if seguridad:
            print(f"El estado anterior quedó en {seguridad.name}, por si hay que deshacerlo.")
        return
    raise SystemExit("Uso: python -m app.respaldo respaldar | restaurar [archivo.db] [--si]")


if __name__ == "__main__":
    main(sys.argv[1:])

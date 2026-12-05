"""Configuración leída del entorno.

Las claves viven en `.env` (en local) o en las variables del servicio en Railway;
nunca en el repositorio. Se leen en cada uso para que las pruebas puedan cambiarlas.
"""

import logging
import os
import secrets
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
CARPETA_DATOS = RAIZ / "datos"
CARPETA_WEB = RAIZ / "web"
ZONA = ZoneInfo("America/Bogota")

log = logging.getLogger("carsystem")


def _cargar_env_local() -> None:
    """Carga `.env` de la raíz sin pisar variables que ya existan."""
    archivo = RAIZ / ".env"
    if not archivo.exists():
        return
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


_cargar_env_local()


def valor(nombre: str, defecto: str = "") -> str:
    return os.environ.get(nombre, defecto).strip()


def en_railway() -> bool:
    return bool(valor("RAILWAY_ENVIRONMENT"))


def ruta_base() -> Path:
    """La base vive en el volumen de Railway; en local, en `var/`."""
    explicita = valor("DB_PATH")
    if explicita:
        return Path(explicita)
    volumen = valor("RAILWAY_VOLUME_MOUNT_PATH")
    if volumen:
        return Path(volumen) / "carsystem.db"
    return RAIZ / "var" / "carsystem.db"


_secreto_temporal = secrets.token_hex(32)


def secreto_sesion() -> bytes:
    secreto = valor("SESSION_SECRET")
    if not secreto:
        log.warning("Falta SESSION_SECRET: las sesiones se cierran al reiniciar el servicio.")
        secreto = _secreto_temporal
    return secreto.encode()


def ahora() -> datetime:
    return datetime.now(ZONA).replace(microsecond=0)


# Tablero comercial (Google Apps Script publicado como aplicación web). Es público a propósito:
# el CRM lo muestra dentro de la sección Tablero. Se cambia con la variable TABLERO_URL.
TABLERO_URL_DEFECTO = (
    "https://script.google.com/macros/s/"
    "AKfycbx_gKNNlMKPVYNQHb4_zB9KhXiOdtvjaJ62gjC1eLx4QTvOTOfnf0MrBRQgl2Z8Ncrf-Q/exec"
)


def tablero_url() -> str:
    url = valor("TABLERO_URL", TABLERO_URL_DEFECTO)
    return url if url.startswith("https://") else ""

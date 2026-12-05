"""Claves con hash y sal (PBKDF2-SHA256) y sesiones firmadas con HMAC."""

import hashlib
import hmac
import os
import secrets
import time

from . import config

ALGORITMO = "pbkdf2_sha256"
DURACION_SESION_S = 8 * 3600
COOKIE_SESION = "cs_sesion"


def _iteraciones() -> int:
    # Las pruebas bajan las iteraciones para correr rápido; el valor queda guardado en cada hash.
    return int(os.environ.get("HASH_ITERACIONES", "600000"))


def hashear(clave: str) -> str:
    iteraciones = _iteraciones()
    sal = secrets.token_bytes(16)
    resumen = hashlib.pbkdf2_hmac("sha256", clave.encode(), sal, iteraciones)
    return f"{ALGORITMO}${iteraciones}${sal.hex()}${resumen.hex()}"


def verificar(clave: str, guardado: str) -> bool:
    try:
        algoritmo, iteraciones, sal, resumen = guardado.split("$")
        calculado = hashlib.pbkdf2_hmac("sha256", clave.encode(), bytes.fromhex(sal), int(iteraciones))
    except (ValueError, TypeError):
        return False
    return algoritmo == ALGORITMO and hmac.compare_digest(calculado.hex(), resumen)


def _firma(carga: str) -> str:
    return hmac.new(config.secreto_sesion(), carga.encode(), hashlib.sha256).hexdigest()


def crear_sesion(usuario_id: int) -> str:
    carga = f"{usuario_id}.{int(time.time()) + DURACION_SESION_S}"
    return f"{carga}.{_firma(carga)}"


def leer_sesion(token: str | None) -> int | None:
    if not token:
        return None
    try:
        usuario_id, vence, firma = token.split(".")
        if not hmac.compare_digest(firma, _firma(f"{usuario_id}.{vence}")):
            return None
        if int(vence) < time.time():
            return None
        return int(usuario_id)
    except ValueError:
        return None

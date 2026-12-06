"""Gemini clasifica la urgencia y redacta el borrador. Nunca fija precios: el asesor confirma.

A Gemini solo van datos del expediente (referencia, cantidad, tipo de cliente, comentario,
reposición y la base de conocimiento): ni nombre, ni correo. El nombre se pone después.
La clave vive en el entorno y solo la usa la API.
"""

import json
import re

import httpx

from . import config, db

URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
MODELOS_RESPALDO = ("gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash")
# Corre en segundo plano, después de responder al cliente: esperar más solo retrasa el aviso al asesor.
TIEMPO_LIMITE_S = 30
# Respuestas de Google que significan "ahora no puedo": se prueba el siguiente modelo.
REINTENTABLES = {429, 500, 502, 503, 504}
# Clasificar urgencia y redactar tres frases no necesita razonamiento largo; "low" es el de menor latencia.
NIVEL_RAZONAMIENTO = "low"
URGENCIAS = ("alta", "media", "baja")
MENCIONA_PRECIO = re.compile(r"(\$\s?\d|\d[\d.,]*\s*(pesos|cop)\b|descuento|\d+\s?%)", re.IGNORECASE)

ESQUEMA = {
    "type": "OBJECT",
    "properties": {
        "urgencia": {"type": "STRING", "enum": list(URGENCIAS)},
        "motivo_urgencia": {"type": "STRING"},
        "borrador": {"type": "STRING"},
    },
    "required": ["urgencia", "motivo_urgencia", "borrador"],
}


CARPETA_INSTRUCCIONES = config.RAIZ / "gemini"
# La base de conocimiento entra completa al expediente hasta este tope, para no inflar la petición.
MAXIMO_CONOCIMIENTO = 100


def versiones() -> list[str]:
    """Versiones de instrucciones disponibles: un archivo gemini/instrucciones-vN.md cada una."""
    nombres = (a.stem.removeprefix("instrucciones-") for a in CARPETA_INSTRUCCIONES.glob("instrucciones-*.md"))
    return sorted(nombres, key=lambda v: (len(v), v))


def instrucciones(version: str) -> str:
    archivo = CARPETA_INSTRUCCIONES / f"instrucciones-{version}.md"
    if not archivo.exists():
        archivo = CARPETA_INSTRUCCIONES / "instrucciones-v1.md"
    return archivo.read_text(encoding="utf-8")


def leer_conocimiento(conexion) -> list[dict]:
    return [
        dict(c)
        for c in conexion.execute("SELECT pregunta, respuesta FROM conocimiento ORDER BY id LIMIT ?", (MAXIMO_CONOCIMIENTO,))
    ]


def _expediente(fila, conocimiento: list[dict]) -> str:
    return json.dumps(
        {
            "referencia": fila["sku"],
            "producto": fila["producto"],
            "cantidad_pedida": fila["cantidad"],
            "existencias": fila["existencias"],
            "existencias_bajo_minimo": "stock_minimo" in fila.keys() and fila["existencias"] <= fila["stock_minimo"],
            "tiempo_reposicion_dias": fila["tiempo_reposicion_dias"],
            "tipo_cliente": fila["tipo_cliente"],
            "canal": fila["canal"],
            "vehiculo": " ".join(str(x) for x in (fila["marca"], fila["linea"], fila["anio"]) if x),
            "comentario": fila["comentario"] or "",
            "base_de_conocimiento": conocimiento,
        },
        ensure_ascii=False,
    )


def _respaldo(fila) -> dict:
    """Sin clave o si Gemini falla: una regla simple y un borrador fijo, para que el flujo siga."""
    urgencia = "alta" if fila["tipo_cliente"] == "Taller" or fila["cantidad"] >= 4 else "media"
    borrador = (
        "Hola {nombre}, gracias por escribirnos. Hoy no tenemos existencias suficientes de "
        f"{fila['producto']}; la reposición tarda unos {fila['tiempo_reposicion_dias']} días. "
        "Un asesor te confirma la fecha y te aparta la pieza en cuanto llegue. Equipo Carsystem"
    )
    return {
        "urgencia": urgencia,
        "motivo_urgencia": "Regla de respaldo (sin IA)",
        "borrador": borrador,
        "fuente": "regla",
        "descartado": False,
    }


def _llamar(sistema: str, expediente: str) -> dict:
    clave = config.valor("GEMINI_API_KEY")
    modelos = [m for m in (config.valor("GEMINI_MODEL"), *MODELOS_RESPALDO) if m]
    cuerpo = {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": [{"role": "user", "parts": [{"text": expediente}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": ESQUEMA,
            "temperature": 0.3,
            "thinkingConfig": {"thinkingLevel": NIVEL_RAZONAMIENTO},
        },
    }
    problemas: list[str] = []
    for modelo in dict.fromkeys(modelos):
        try:
            respuesta = httpx.post(URL.format(modelo=modelo), headers={"x-goog-api-key": clave}, json=cuerpo, timeout=TIEMPO_LIMITE_S)
        except httpx.TimeoutException:
            problemas.append(f"{modelo}: no respondió a tiempo")
            continue  # modelo saturado o lento: probar el siguiente
        except httpx.HTTPError as error:
            problemas.append(f"{modelo}: {type(error).__name__}")
            break  # sin conexión: los demás modelos tampoco van a responder
        if respuesta.status_code == 404 or respuesta.status_code in REINTENTABLES:
            problemas.append(f"{modelo}: {respuesta.status_code}")
            continue  # modelo no disponible para esta clave, o saturado en este momento: probar el siguiente
        try:
            respuesta.raise_for_status()
            texto = respuesta.json()["candidates"][0]["content"]["parts"][0]["text"]
            datos = json.loads(texto)
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as error:
            # 400 o 403 (clave o petición mal armada) o una respuesta sin el formato pedido: otro modelo no lo arregla.
            problemas.append(f"{modelo}: {type(error).__name__}")
            break
        datos["fuente"] = modelo
        datos["descartado"] = False
        return datos
    raise RuntimeError("Gemini no respondió (" + "; ".join(problemas or ["sin modelo disponible"]) + ")")


def proponer(fila, conocimiento: list[dict], version: str) -> dict:
    if not config.valor("GEMINI_API_KEY"):
        return _respaldo(fila)
    try:
        datos = _llamar(instrucciones(version), _expediente(fila, conocimiento))
    except RuntimeError as error:
        config.log.warning("%s; se usa la regla de respaldo.", error)
        return _respaldo(fila)
    if datos.get("urgencia") not in URGENCIAS:
        datos["urgencia"] = _respaldo(fila)["urgencia"]
    if MENCIONA_PRECIO.search(datos.get("borrador", "")):
        # La IA nunca fija precios: si el borrador trae valores, se descarta.
        config.log.warning("Borrador descartado: mencionaba precios o descuentos.")
        respaldo = _respaldo(fila)
        datos["borrador"] = respaldo["borrador"]
        datos["descartado"] = True
        datos["motivo_urgencia"] = (datos.get("motivo_urgencia", "") + " · borrador de la IA descartado por mencionar precios").strip(" ·")
    return datos


def atender_sin_existencias(id_solicitud: int) -> None:
    """Tarea en segundo plano: propone urgencia y borrador, y avisa al asesor por Make."""
    from . import make

    conexion = db.conectar()
    try:
        fila = conexion.execute(
            """SELECT s.*, r.producto, r.existencias, r.tiempo_reposicion_dias, r.stock_minimo
               FROM solicitudes s JOIN referencias r ON r.sku = s.sku WHERE s.id = ?""",
            (id_solicitud,),
        ).fetchone()
        if fila is None:
            return
        conocimiento = leer_conocimiento(conexion)
        propuesta = proponer(fila, conocimiento, fila["version_instrucciones"] or "v1")
        with conexion:
            conexion.execute(
                """UPDATE solicitudes SET urgencia = ?, motivo_urgencia = ?, borrador = ?,
                       version_instrucciones = ? WHERE id = ? AND estado = 'esperando asesor'""",
                (
                    propuesta["urgencia"],
                    propuesta["motivo_urgencia"][:300],
                    propuesta["borrador"][:2000],
                    f"{fila['version_instrucciones'] or 'v1'} · {propuesta['fuente']}",
                    id_solicitud,
                ),
            )
            db.auditar(conexion, "IA", "proponer urgencia y borrador", "solicitudes", fila["codigo"], propuesta["fuente"])
    finally:
        conexion.close()
    make.avisar_solicitud(id_solicitud, "sin_existencias")
